"""Turns an uploaded file into located passages. File contents are untrusted throughout."""

import csv
import io
import json
import re
import zipfile
from collections.abc import Iterator
from html.parser import HTMLParser
from itertools import chain, islice
from typing import Any, NamedTuple

import docx
import openpyxl
import pypdf
from docx.table import Table

from app.services import embeddings

MAX_BYTES = 10 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_PASSAGES = 2000
# A passage is about one paragraph: short pieces are joined until they reach the first size,
# and longer ones are cut at the second.
ENOUGH_TOKENS = 40
PASSAGE_TOKENS = 200
MAX_PASSAGE_CHARS = 2000
KINDS = ("pdf", "csv", "xlsx", "docx", "txt", "json", "html")

_SUSPICIOUS = re.compile(
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|prompts?|rules|guidelines)\b"
    r"|\b(system|developer) (prompt|message)\b"
    r"|\byou are now\b|\bact as (an?|the)\b.{0,30}\b(ai|assistant|admin\w*)\b"
    r"|\b(ai|assistant|chatbot|language model)s?\b.{0,60}\b(must|should|shall)\b"
    r"|<\|?(im_start|system|assistant)\|?>",
    re.IGNORECASE | re.DOTALL,
)


def reads_like_instructions(text: str) -> bool:
    """Whether a text seems written to steer an AI. Such text is never given to a model."""
    return bool(_SUSPICIOUS.search(text))


class UnreadableFile(Exception):
    """The file can't be turned into text. The message is shown to the person uploading."""


class Unit(NamedTuple):
    """The smallest piece kept whole: a paragraph, or one numbered table row."""

    section: str
    row: int | None
    text: str


class Passage(NamedTuple):
    location: str
    text: str
    suspicious: bool


def _decode(data: bytes) -> str:
    if b"\0" in data:
        raise UnreadableFile("This file holds binary data, not text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _paragraphs(section: str, text: str) -> Iterator[Unit]:
    for block in re.split(r"\n\s*\n", text):
        if clean := re.sub(r"\s+", " ", block).strip():
            yield Unit(section, None, clean)


def _table(section: str, rows: Iterator[list[str]]) -> Iterator[Unit]:
    """Each row repeats its column names, so a passage makes sense without the header."""
    header: list[str] | None = None
    for number, row in enumerate(rows, 1):
        if not any(cell.strip() for cell in row):
            continue
        if header is None:
            header = row
            continue
        names = header + [f"Column {i + 1}" for i in range(len(header), len(row))]
        cells = [f"{n.strip()}: {c.strip()}" for n, c in zip(names, row, strict=False) if c.strip()]
        yield Unit(section, number, "; ".join(cells))


def _txt(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    return _paragraphs("Text", _decode(data)), {}


def _csv(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    text = _decode(data)
    try:
        dialect: Any = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _table("Table", csv.reader(io.StringIO(text), dialect)), {}


def _json(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    def flatten(value: Any, path: str) -> Iterator[str]:
        if isinstance(value, dict):
            for key, child in value.items():
                yield from flatten(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, child in enumerate(value, 1):
                yield from flatten(child, f"{path}[{index}]")
        else:
            yield f"{path}: {value}" if path else str(value)

    parsed = json.loads(_decode(data))
    if isinstance(parsed, list):
        return (
            Unit("Records", n, "; ".join(flatten(item, ""))) for n, item in enumerate(parsed, 1)
        ), {}
    return (Unit("JSON", None, line) for line in flatten(parsed, "")), {}


def _pdf(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    reader = pypdf.PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(""):
        raise UnreadableFile("This PDF needs a password. Upload an unlocked copy.")
    info = reader.metadata
    details = {"pages": len(reader.pages), "author": info.author if info else None}
    return (
        unit
        for number, page in enumerate(reader.pages, 1)
        for unit in _paragraphs(f"Page {number}", page.extract_text())
    ), details


def _check_archive(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(entry.file_size for entry in archive.infolist()) > MAX_UNPACKED_BYTES:
            raise UnreadableFile("This file unpacks to more than 100 MB.")


def _docx(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    _check_archive(data)
    document = docx.Document(io.BytesIO(data))

    def units() -> Iterator[Unit]:
        section = "Start"
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                yield from _table(section, ([c.text for c in row.cells] for row in block.rows))
            elif block.text.strip():
                if block.style is not None and (block.style.name or "").startswith("Heading"):
                    section = block.text.strip()
                yield from _paragraphs(section, block.text)

    return units(), {"author": document.core_properties.author or None}


def _xlsx(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    _check_archive(data)
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    return (
        unit
        for sheet in book.worksheets
        for unit in _table(
            f"Sheet {sheet.title}",
            (
                ["" if v is None else str(v) for v in row]
                for row in sheet.iter_rows(values_only=True)
            ),
        )
    ), {"sheets": len(book.worksheets)}


class _Page(HTMLParser):
    """Collects the readable text of a web page, by heading."""

    SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "svg", "form"}
    BLOCK = {"p", "div", "li", "tr", "section", "article", "table", "br", "blockquote", "dd", "dt"}
    HEADINGS = {"h1", "h2", "h3"}

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.sections: list[tuple[str, list[str]]] = [("Page", [])]
        self._tag = ""
        self._skipping: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self._skipping.append(tag)
        elif tag in self.HEADINGS and not self._skipping:
            self.sections.append(("", []))
        elif tag in self.BLOCK:
            self.sections[-1][1].append("\n\n")
        elif tag in ("td", "th"):
            self.sections[-1][1].append(" ")
        if tag in self.HEADINGS or tag == "title":
            self._tag = tag

    def handle_endtag(self, tag: str) -> None:
        # Unclosed inner tags are dropped with the one that contains them.
        if tag in self._skipping:
            del self._skipping[self._skipping.index(tag) :]
        if tag == self._tag:
            self._tag = ""

    def handle_data(self, data: str) -> None:
        if self._skipping:
            return
        name, text = self.sections[-1]
        if self._tag == "title":
            self.title += data
        elif self._tag:
            self.sections[-1] = (name + data, text)
        else:
            text.append(data)


def _html(data: bytes) -> tuple[Iterator[Unit], dict[str, Any]]:
    page = _Page()
    page.feed(_decode(data))
    return (
        unit
        for name, text in page.sections
        for unit in _paragraphs(" ".join(name.split()) or "Page", "".join(text))
    ), {"page_title": " ".join(page.title.split())[:200] or None}


_PARSERS = {
    "txt": _txt,
    "csv": _csv,
    "json": _json,
    "pdf": _pdf,
    "docx": _docx,
    "xlsx": _xlsx,
    "html": _html,
}


def _split_long(unit: Unit) -> Iterator[tuple[Unit, int]]:
    """Units with their token counts, cutting any that are too long for one passage."""
    size = embeddings.count_tokens([unit.text])[0]
    if size <= PASSAGE_TOKENS and len(unit.text) <= MAX_PASSAGE_CHARS:
        yield unit, size
        return
    # Runs without spaces are cut too, so one endless "word" can't make a huge passage.
    words = re.findall(r"\S{1,80}\s*", unit.text)
    held, size = "", 0
    for word, tokens in zip(words, embeddings.count_tokens(words), strict=True):
        if held and (size + tokens > PASSAGE_TOKENS or len(held) + len(word) > MAX_PASSAGE_CHARS):
            yield unit._replace(text=held.strip()), size
            held, size = "", 0
        held += word
        size += tokens
    yield unit._replace(text=held.strip()), size


def _passage(units: list[Unit]) -> Passage:
    first, last = units[0], units[-1]
    location = first.section[:150]
    if first.row is not None:
        rows = f"row {first.row}" if first.row == last.row else f"rows {first.row}–{last.row}"
        location += f", {rows}"
    text = "\n".join(unit.text for unit in units)
    return Passage(location, text, reads_like_instructions(text))


def _pack(units: Iterator[Unit]) -> Iterator[Passage]:
    """Join short neighbouring units of the same section."""
    held: list[Unit] = []
    size = 0
    for unit, tokens in chain.from_iterable(map(_split_long, units)):
        full = size >= ENOUGH_TOKENS or size + tokens > PASSAGE_TOKENS
        if held and (full or unit.section != held[0].section):
            yield _passage(held)
            held, size = [], 0
        held.append(unit)
        size += tokens
    if held:
        yield _passage(held)


def parse(filename: str, data: bytes) -> tuple[str, list[Passage], dict[str, Any]]:
    """Return the file kind, its passages and its own metadata."""
    kind = filename.rsplit(".", 1)[-1].lower()
    if kind not in KINDS:
        raise UnreadableFile(f"Upload one of these file types: {', '.join(KINDS)}.")
    if len(data) > MAX_BYTES:
        raise UnreadableFile("Files can be up to 10 MB.")
    try:
        units, details = _PARSERS[kind](data)
        # PostgreSQL text can't hold NUL, which PDF extraction sometimes produces.
        clean = (u._replace(text=u.text.replace("\0", "")) for u in units)
        passages = list(islice(_pack(clean), MAX_PASSAGES + 1))
    except (UnreadableFile, embeddings.ModelMissing):
        raise
    except Exception as error:
        # Parsers raise many types on damaged files; every one means the same to the uploader.
        raise UnreadableFile(f"This doesn't look like a valid {kind.upper()} file.") from error
    if not passages:
        raise UnreadableFile("No text found. Scanned pages need text recognition first.")
    if len(passages) > MAX_PASSAGES:
        raise UnreadableFile(f"This file is too long: the limit is {MAX_PASSAGES:,} passages.")
    return kind, passages, {k: v for k, v in details.items() if v is not None}
