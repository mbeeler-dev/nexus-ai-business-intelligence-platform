"""Text embeddings from a small local model, so document search needs no API key.

all-MiniLM-L6-v2 (Apache 2.0) runs on the CPU through ONNX Runtime. The archive is the one
Chroma publishes; its checksum is verified before anything is unpacked.
Download it with: uv run python -m app.services.embeddings
"""

import hashlib
import io
import tarfile
import urllib.request
from functools import lru_cache
from typing import Any

import numpy as np
import onnxruntime
from numpy.typing import NDArray
from tokenizers import Padding, Tokenizer, Truncation

from app.config import get_settings

MODEL = "all-MiniLM-L6-v2"
URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
FILES = ("tokenizer.json", "model.onnx")
MAX_TOKENS = 256
BATCH = 32


class ModelMissing(Exception):
    """The embedding model has not been downloaded."""


def download() -> bool:
    """Fetch the model. Returns False if it is already there."""
    folder = get_settings().model_dir / MODEL
    if all((folder / name).exists() for name in FILES):
        return False
    with urllib.request.urlopen(URL, timeout=120) as response:  # noqa: S310 - fixed https URL
        archive = response.read()
    if hashlib.sha256(archive).hexdigest() != SHA256:
        raise SystemExit("The embedding model download is corrupted. Run this again.")
    folder.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for name in FILES:
            member = tar.extractfile(f"onnx/{name}")
            assert member is not None
            # Renamed into place, so an interrupted run never leaves half a file behind.
            partial = folder / f"{name}.part"
            partial.write_bytes(member.read())
            partial.rename(folder / name)
    return True


@lru_cache
def _load() -> tuple[Any, Any]:
    folder = get_settings().model_dir / MODEL
    if not all((folder / name).exists() for name in FILES):
        raise ModelMissing(
            "Document search needs its embedding model. Run scripts/setup.sh to download it."
        )
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
    session = onnxruntime.InferenceSession(
        str(folder / "model.onnx"), providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def count_tokens(texts: list[str]) -> list[int]:
    tokenizer, _ = _load()
    encoded = tokenizer.encode_batch(texts, add_special_tokens=False, padding=None, truncation=None)
    return [len(e) for e in encoded]


def embed(texts: list[str]) -> NDArray[np.float32]:
    """One unit-length vector per text."""
    tokenizer, session = _load()
    batches = []
    for start in range(0, len(texts), BATCH):
        encoded = tokenizer.encode_batch(
            texts[start : start + BATCH],
            padding=Padding(),
            truncation=Truncation(max_length=MAX_TOKENS),
        )
        ids = np.array([e.ids for e in encoded], dtype=np.int64)
        mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
        hidden = session.run(
            None,
            {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)},
        )[0]
        weights = mask[..., None].astype(np.float32)
        mean = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        batches.append(mean / np.linalg.norm(mean, axis=1, keepdims=True))
    return np.concatenate(batches).astype(np.float32)


if __name__ == "__main__":
    print("Downloaded the embedding model." if download() else "Embedding model already there.")
