"""Save a public web page or a supplied file as text that verify.py can quote from.

Usage:
    save_page.py <address> <output.txt>
    save_page.py --file <paper.pdf> <output.txt>

Fetches an http or https address, or reads a file, and writes its visible
text as UTF-8. HTML, plain text, Markdown, CSV and PDF are read; a PDF needs
`pdftotext` on the path. Beside the text it writes `<output.txt>.source.json`:
the address asked for and the one that answered (or the file's name), when it
was saved, and the SHA-256 of the text, so verify.py can tell a saved page
from one written or changed by hand.

The address comes from pages nobody vetted, so it and each redirect must lead
only to public network addresses. No cookie or credential is sent. A page that
asks for a login or a bot check, needs JavaScript or holds almost no text is
not saved.

Exits 0 when both files are written; 1, with the cause and nothing saved, when
the page cannot be fetched or read as text; and 2 when the output name is taken
or not usable, or the file cannot be read.
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import http.client
import ipaddress
import json
import re
import shutil
import socket
import string
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import Future
from dataclasses import dataclass
from datetime import datetime
from email.message import Message
from pathlib import Path
from typing import IO

# `python -I` leaves the script's own folder off sys.path, and verify.py sits in it.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify import MAX_TEXT_FILE_BYTES, page_record_path, visible_text

MAX_PAGE_BYTES = 20 * 1024 * 1024
MAX_FETCH_SECONDS = 30.0
MAX_PDF_SECONDS = 60.0
MAX_REDIRECTS = 5
# Less than this is an empty shell, such as a scan or a page built by scripts.
MIN_TEXT_CHARACTERS = 100
# A login or bot page says little else; a long page may mention either.
MAX_GATE_CHARACTERS = 2000
MAX_META_BYTES = 4096
USER_AGENT = "writing-skill-save-page/0.1"

_WEB_SCHEMES = frozenset({"http", "https"})
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_REFUSAL_STATUSES = frozenset({401, 402, 403, 407, 429, 503})
_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_TEXT_TYPES = frozenset({"text/plain", "text/markdown", "text/csv"})
_PDF_SIGNATURE = b"%PDF-"
_TYPES_BY_SUFFIX = {
    ".html": "text/html",
    ".htm": "text/html",
    ".xhtml": "application/xhtml+xml",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
}
_BYTE_ORDER_MARKS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)
# Browsers read both labels as Windows-1252, and pages rely on it.
_READ_AS_WINDOWS_1252 = frozenset({"iso8859-1", "ascii"})
_META_CHARSET = re.compile(
    rb"<meta[^>]{0,200}?charset\s{0,5}=\s{0,5}[\"']?([\w.:-]{1,40})", re.IGNORECASE
)
_GLOBAL_UNICAST = ipaddress.IPv6Network("2000::/3")
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")
_IPV4_MASK = 0xFFFFFFFF
_LOGIN_WORDS = frozenset(
    {"login", "log-in", "signin", "sign-in", "sso", "auth", "authenticate", "wayf"}
)
_ADDRESS_SEPARATOR = re.compile(r"[/.]")
_PASSWORD_FIELD = re.compile(
    r"<input[^>]{0,300}?type\s{0,5}=\s{0,5}[\"']?password", re.IGNORECASE
)
_GATE_TITLE = re.compile(
    r"<title[^>]{0,100}>\s{0,50}(?:just a moment|client challenge|checking your browser"
    r"|attention required|access denied"
    r"|are you a robot|robot check|security check|pardon our interruption"
    r"|request rejected|sign in|log ?in)\b",
    re.IGNORECASE,
)
_GATE_TEXT = re.compile(
    r"verify(?:ing)? (?:that )?you are (?:a )?human|you are not a robot"
    r"|unusual traffic|complete the captcha|enable javascript"
    r"|javascript is (?:required|disabled|not enabled)",
    re.IGNORECASE,
)


class PageError(Exception):
    """The page or file cannot be saved as text, and why."""


@dataclass(frozen=True, slots=True)
class Download:
    """A page or file as received, before it is read as text."""

    media_type: str
    charset: str | None
    body: bytes


@dataclass(frozen=True, slots=True)
class Page:
    final_url: str
    download: Download


# Addresses


def normalise_address(address: str) -> str:
    """The address as it is sent: ASCII, without its fragment.

    Raises PageError unless it is an http or https address with a host and no
    credentials.
    """
    try:
        parts = urllib.parse.urlsplit(address)
        host = (parts.hostname or "").encode("idna").decode("ascii")
        port = parts.port
    except ValueError as err:
        raise PageError(f"{address!r} is not a web address: {err}") from err
    if parts.scheme not in _WEB_SCHEMES or not host:
        raise PageError(f"expected an http or https address, got {address!r}")
    if parts.username is not None:
        raise PageError("the address holds a user name or password")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    path = urllib.parse.quote(parts.path, safe=string.punctuation)
    query = urllib.parse.quote(parts.query, safe=string.punctuation)
    return urllib.parse.urlunsplit((parts.scheme, netloc, path, query, ""))


def _require_public(url: str) -> None:
    """Raise PageError unless every address the host resolves to is public."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or ""
    try:
        found = socket.getaddrinfo(host, parts.port, type=socket.SOCK_STREAM)
    except OSError as err:
        raise PageError(f"cannot resolve {host}: {err}") from err
    for *_, address in found:
        if not _is_public(str(address[0])):
            raise PageError(f"{host} leads to {address[0]}, not a public address")


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & _IPV4_MASK)
        if embedded is None:
            return ip in _GLOBAL_UNICAST and ip.is_global
        ip = embedded
    return ip.is_global and not ip.is_multicast


# Fetching


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Leaves each redirect to the caller, which checks where it leads."""

    def redirect_request(
        self,
        _req: urllib.request.Request,
        _fp: IO[bytes],
        _code: int,
        _msg: str,
        _headers: Message,
        _newurl: str,
    ) -> None:
        return None


def fetch_page(address: str) -> Page:
    """Fetch a public page. Raises PageError when it cannot be fetched.

    Runs in a thread so that a slow name lookup, or a server that sends a byte
    at a time, cannot hold the run past MAX_FETCH_SECONDS.
    """
    result: Future[Page] = Future()

    def fetch() -> None:
        try:
            result.set_result(_follow(address))
        except BaseException as err:
            # Raised again in the calling thread by result().
            result.set_exception(err)

    threading.Thread(target=fetch, daemon=True).start()
    try:
        return result.result(timeout=MAX_FETCH_SECONDS)
    except TimeoutError as err:
        raise PageError(f"no answer within {MAX_FETCH_SECONDS:.0f} s") from err


def _follow(address: str) -> Page:
    url = normalise_address(address)
    opener = urllib.request.build_opener(_NoRedirect)
    for _ in range(MAX_REDIRECTS + 1):
        _require_public(url)
        # normalise_address accepts only http and https.
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
        try:
            with opener.open(request, timeout=MAX_FETCH_SECONDS) as response:
                return Page(url, _receive(response))
        except urllib.error.HTTPError as err:
            with err:
                url = _redirect_target(url, err)
        except (OSError, http.client.HTTPException) as err:
            raise PageError(f"cannot fetch {url}: {err}") from err
    raise PageError(f"more than {MAX_REDIRECTS} redirects")


def _redirect_target(url: str, err: urllib.error.HTTPError) -> str:
    location = err.headers.get("Location")
    if err.code in _REDIRECT_STATUSES and location:
        # Headers are read as Latin-1, so an unescaped byte is escaped as one.
        escaped = urllib.parse.quote(
            location, safe=string.punctuation, encoding="iso-8859-1"
        )
        return normalise_address(urllib.parse.urljoin(url, escaped))
    hint = (
        ", which usually means a login or bot check"
        if err.code in _REFUSAL_STATUSES
        else ""
    )
    raise PageError(f"{url} answered HTTP {err.code}{hint}")


def _receive(response: http.client.HTTPResponse) -> Download:
    headers = response.headers
    encoding = headers.get("Content-Encoding", "identity").strip().lower()
    if encoding != "identity":
        raise PageError(f"the page is sent with {encoding} encoding, which is not read")
    body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise PageError(f"the page is over {MAX_PAGE_BYTES} bytes")
    # What the server declared and did not send.
    if response.length:
        raise PageError("the page was cut short")
    # Without a header the email parser answers text/plain, whatever the body is.
    media_type = headers.get_content_type() if "Content-Type" in headers else "unnamed"
    return Download(media_type, headers.get_content_charset(), body)


# Reading as text


def read_text(download: Download) -> str:
    """The visible text, one block a line. Raises PageError when there is none."""
    if download.body.startswith(_PDF_SIGNATURE):
        return _tidy(_pdf_text(download.body), "the PDF may be a scan")
    if download.media_type in _HTML_TYPES:
        markup = _decode(download)
        text = _tidy(_html_text(markup), "the page may need JavaScript")
        _refuse_gate(markup, text)
        return text
    if download.media_type in _TEXT_TYPES:
        return _tidy(_decode(download), "the text is almost empty")
    raise PageError(f"the {download.media_type} type is not read")


def _html_text(markup: str) -> str:
    try:
        return visible_text(markup)
    except AssertionError as err:
        # How html.parser reports a marked section it does not know.
        raise PageError(f"the markup cannot be parsed: {err}") from err


def _tidy(text: str, cause_if_empty: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    tidy = "\n".join(line for line in lines if line)
    if len(tidy) < MIN_TEXT_CHARACTERS:
        raise PageError(f"only {len(tidy)} characters of text; {cause_if_empty}")
    return tidy + "\n"


def _decode(download: Download) -> str:
    body = download.body
    marked = [name for mark, name in _BYTE_ORDER_MARKS if body.startswith(mark)]
    named = marked[0] if marked else download.charset or _meta_charset(body)
    try:
        codec = codecs.lookup(named).name
        if codec in _READ_AS_WINDOWS_1252:
            codec = "cp1252"
        return body.decode(codec, errors="replace")
    except (LookupError, UnicodeError) as err:
        raise PageError(f"cannot read the {named!r} character set") from err


def _meta_charset(body: bytes) -> str:
    match = _META_CHARSET.search(body[:MAX_META_BYTES])
    return match.group(1).decode("ascii") if match else "utf-8"


def _refuse_gate(markup: str, text: str) -> None:
    if len(text) > MAX_GATE_CHARACTERS:
        return
    if (
        _PASSWORD_FIELD.search(markup)
        or _GATE_TITLE.search(markup)
        or _GATE_TEXT.search(text)
    ):
        raise PageError("the page is a login, bot check or JavaScript notice")


def _refuse_login_redirect(address: str, final_url: str) -> None:
    if _login_words(final_url) - _login_words(address):
        raise PageError(f"the page redirects to a login at {final_url}")


def _login_words(address: str) -> frozenset[str]:
    parts = urllib.parse.urlsplit(address.lower())
    words = _ADDRESS_SEPARATOR.split(f"{parts.netloc}{parts.path}")
    return _LOGIN_WORDS.intersection(words)


def _pdf_text(body: bytes) -> str:
    tool = shutil.which("pdftotext")
    if tool is None:
        raise PageError("a PDF needs pdftotext, which is not installed")
    with tempfile.TemporaryDirectory() as folder:
        pdf, text = Path(folder, "page.pdf"), Path(folder, "page.txt")
        pdf.write_bytes(body)
        try:
            # A fixed command on two files named above.
            subprocess.run(  # noqa: S603
                [tool, "-enc", "UTF-8", str(pdf), str(text)],
                check=True,
                capture_output=True,
                timeout=MAX_PDF_SECONDS,
            )
        except subprocess.SubprocessError as err:
            raise PageError(f"pdftotext could not read the PDF: {err}") from err
        if text.stat().st_size > MAX_TEXT_FILE_BYTES:
            raise PageError(f"the text is over {MAX_TEXT_FILE_BYTES} bytes")
        return text.read_text(encoding="utf-8", errors="replace")


# Saving


def _save(text: str, origin: dict[str, str], output: Path) -> None:
    """Write the text and its record, or neither."""
    # "replace" because some character sets decode to lone surrogates.
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) > MAX_TEXT_FILE_BYTES:
        raise PageError(f"the text is over {MAX_TEXT_FILE_BYTES} bytes")
    record = origin | {
        "retrieved": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }
    contents = {
        output: encoded,
        page_record_path(output): f"{json.dumps(record, indent=2)}\n".encode(),
    }
    written: list[Path] = []
    try:
        for path, content in contents.items():
            with path.open("xb") as handle:
                written.append(path)
                handle.write(content)
    except OSError as err:
        for path in written:
            path.unlink()
        raise PageError(f"cannot write {output}: {err}") from err


def _output_problem(output: Path) -> str | None:
    if output.suffix.lower() != ".txt":
        return "the name must end in .txt"
    if not output.parent.is_dir():
        return f"the folder {output.parent} does not exist"
    for path in (output, page_record_path(output)):
        if path.exists():
            return f"{path} already exists"
    return None


def _read_file(path: Path) -> Download:
    with path.open("rb") as handle:
        body = handle.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise PageError(f"the file is over {MAX_PAGE_BYTES} bytes")
    suffix = path.suffix.lower()
    return Download(_TYPES_BY_SUFFIX.get(suffix, suffix or "unnamed"), None, body)


def _fetch_text(address: str) -> tuple[str, dict[str, str]]:
    page = fetch_page(address)
    _refuse_login_redirect(address, page.final_url)
    origin = {"url": address, "final_url": page.final_url}
    return read_text(page.download), origin


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Save a public web page or a supplied file as text."
    )
    parser.add_argument("source", help="http or https address, or with --file a path")
    parser.add_argument("output", type=Path, help="text file to write, ending in .txt")
    parser.add_argument(
        "--file", action="store_true", help="read the source as a file, not an address"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    problem = _output_problem(args.output)
    if problem is not None:
        print(f"cannot save to {args.output}: {problem}", file=sys.stderr)
        return 2
    try:
        if args.file:
            path = Path(args.source)
            text, origin = read_text(_read_file(path)), {"file": path.name}
        else:
            text, origin = _fetch_text(args.source)
        _save(text, origin, args.output)
    except PageError as err:
        print(f"not saved: {err}", file=sys.stderr)
        return 1
    except OSError as err:
        print(f"cannot read {args.source}: {err}", file=sys.stderr)
        return 2
    print(f"saved {args.output}, {len(text.split())} words")
    return 0


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover: entry point; main is tested directly
