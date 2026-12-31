"""Fetches public pages for the Research agent, from the websites the operator allows."""

from urllib.parse import urljoin, urlsplit

import httpx2

from app.config import get_settings
from app.services.parsing import MAX_BYTES

KINDS = {
    "text/html": "html",
    "text/plain": "txt",
    "text/csv": "csv",
    "application/json": "json",
    "application/pdf": "pdf",
}
MAX_REDIRECTS = 3


class SourceRefused(Exception):
    """The page can't be used. The message is safe to show."""


def check_url(url: str) -> str:
    """Only plain HTTPS addresses on an allowed host, so nobody can aim the server elsewhere."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise SourceRefused("That is not a valid web address.") from error
    if parts.scheme != "https" or port not in (None, 443) or parts.username is not None:
        raise SourceRefused("Use a plain https:// address.")
    allowed = get_settings().research_hosts
    if parts.hostname not in allowed:
        raise SourceRefused(f"Pages can only come from: {', '.join(allowed)}.")
    return parts._replace(fragment="").geturl()


def fetch(url: str, transport: httpx2.BaseTransport | None = None) -> tuple[str, str, bytes]:
    """Return the final address, the file kind and the contents."""
    address = check_url(url)
    try:
        with httpx2.Client(
            timeout=15, transport=transport, headers={"User-Agent": "nexus-ai-research/1.0"}
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", address) as response:
                    if response.has_redirect_location:
                        # Every hop is checked, or an allowed site could point anywhere.
                        address = check_url(urljoin(address, response.headers["location"]))
                        continue
                    if response.status_code != 200:
                        raise SourceRefused(f"The website answered {response.status_code}.")
                    kind = KINDS.get(
                        response.headers.get("content-type", "").split(";")[0].strip().lower()
                    )
                    if kind is None:
                        raise SourceRefused("That address is not a readable page or document.")
                    data = bytearray()
                    for part in response.iter_bytes():
                        data += part
                        if len(data) > MAX_BYTES:
                            raise SourceRefused("That page is over 10 MB.")
                    return address, kind, bytes(data)
    except httpx2.HTTPError as error:
        raise SourceRefused("The website could not be reached.") from error
    raise SourceRefused("The website redirected too many times.")
