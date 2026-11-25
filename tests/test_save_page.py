import hashlib
import http.client
import itertools
import json
import shutil
import socket
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Iterator
from datetime import datetime
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import save_page
from save_page import main

ADDRESS = "http://example.org/report"
PUBLIC = "93.184.215.14"
SENTENCE = "The scheme paid for 1,204 heat pumps in the year to March 2026."
PROSE = " ".join([SENTENCE, "Take-up was highest in rural districts."] * 3)
HTML = (
    "<html><head><title>Heat pumps</title><script>var hidden = 1;</script></head>"
    f"<body><h1>Take-up</h1><p>{PROSE}</p><p>Second block.</p></body></html>"
)


class Site(ThreadingHTTPServer):
    """A local server whose answers the tests set by path."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), SiteHandler)
        self.answers: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.requests: list[tuple[str, Message]] = []

    def answer(
        self,
        body: bytes | str = HTML,
        *,
        path: str = "/report",
        status: int = 200,
        content_type: str | None = "text/html; charset=utf-8",
        **headers: str,
    ) -> None:
        sent = {name.replace("_", "-"): value for name, value in headers.items()}
        if content_type is not None:
            sent["Content-Type"] = content_type
        raw = body.encode() if isinstance(body, str) else body
        self.answers[path] = (status, sent, raw)

    def redirect(self, path: str, location: str) -> None:
        self.answer("", path=path, status=302, Location=location)


class SiteHandler(BaseHTTPRequestHandler):
    server: Site

    def do_GET(self) -> None:
        self.server.requests.append((self.path, self.headers))
        status, headers, body = self.server.answers[self.path]
        self.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output clean."""


class Names(dict[str, str]):
    """The address each host name resolves to; a public one unless set."""

    def __missing__(self, host: str) -> str:
        return PUBLIC


@pytest.fixture
def names(monkeypatch: pytest.MonkeyPatch) -> Names:
    table = Names()

    def resolve(host: str, port: int | None, **_: object) -> list[object]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (table[host], port or 80))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    return table


@pytest.fixture
def site(names: Names, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    """A server that every host name in the test connects to."""
    server = Site()

    def connect(connection: http.client.HTTPConnection) -> None:
        connection.sock = socket.socket()
        connection.sock.connect(("127.0.0.1", server.server_port))

    monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def record_of(output: Path) -> dict[str, str]:
    loaded = json.loads(Path(f"{output}.source.json").read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def assert_refused(
    capsys: pytest.CaptureFixture[str], folder: Path, cause: str, code: int, want: int
) -> None:
    assert code == want
    assert cause in capsys.readouterr().err
    assert [p for p in folder.iterdir() if p.name.startswith("page.txt")] == []


# Saving


def test_html_page_is_saved_as_text_a_block_a_line(site: Site, tmp_path: Path) -> None:
    site.answer()
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8").splitlines() == [
        "Heat pumps",
        "Take-up",
        PROSE,
        "Second block.",
    ]


def test_record_holds_addresses_time_and_hash(site: Site, tmp_path: Path) -> None:
    site.redirect("/report", "http://www.example.org/final?a=1#top")
    site.answer(path="/final?a=1")
    output = tmp_path / "page.txt"
    before = datetime.now().astimezone().replace(microsecond=0)

    assert main([f"{ADDRESS}#part", str(output)]) == 0

    record = record_of(output)
    retrieved = datetime.fromisoformat(record.pop("retrieved"))
    assert before <= retrieved <= datetime.now().astimezone()
    assert record == {
        "url": f"{ADDRESS}#part",
        "final_url": "http://www.example.org/final?a=1",
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }


def test_request_carries_no_cookie_or_credential(site: Site, tmp_path: Path) -> None:
    site.answer("", path="/report", status=302, Location="/b", Set_Cookie="id=1")
    site.answer(path="/b")

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 0

    for _, headers in site.requests:
        assert "Cookie" not in headers
        assert "Authorization" not in headers


@pytest.mark.parametrize("media_type", ["text/plain", "text/markdown", "text/csv"])
def test_text_is_saved_with_its_markup(
    site: Site, tmp_path: Path, media_type: str
) -> None:
    site.answer(f"  a <b>  c\n\n{PROSE}", content_type=media_type)
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8") == f"a <b> c\n{PROSE}\n"


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (f"café {PROSE}".encode("cp1252"), "text/plain; charset=iso-8859-1"),
        (f"café {PROSE}".encode("utf-8-sig"), "text/plain; charset=ascii"),
        (f"café {PROSE}".encode("utf-16"), "text/plain"),
        (f"café {PROSE}".encode(), "text/plain"),
        (
            f'<meta charset="windows-1252">café {PROSE}'.encode("cp1252"),
            "text/html",
        ),
    ],
)
def test_character_set_is_read_from_mark_header_or_markup(
    site: Site, tmp_path: Path, body: bytes, content_type: str
) -> None:
    site.answer(body, content_type=content_type)
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8").startswith("café The scheme")


def test_latin_1_label_is_read_as_windows_1252(site: Site, tmp_path: Path) -> None:
    site.answer(b"\x93" + PROSE.encode(), content_type="text/plain; charset=latin-1")
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8").startswith("“The scheme")


def test_characters_that_utf8_cannot_hold_are_replaced(
    site: Site, tmp_path: Path
) -> None:
    site.answer(
        f"+2AA- {PROSE}".replace(" 1,204", ""), content_type="text/plain; charset=utf-7"
    )
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8").startswith("? The scheme")


def test_international_address_is_sent_in_ascii(site: Site, tmp_path: Path) -> None:
    site.answer(path="/caf%C3%A9%20a?q=%C3%A9")

    assert (
        main(
            [
                "http://bücher.example:80/café a?q=é",
                str(tmp_path / "page.txt"),
            ]
        )
        == 0
    )

    assert site.requests[0][1]["Host"] == "xn--bcher-kva.example:80"


def test_redirect_to_an_unescaped_path_is_followed(site: Site, tmp_path: Path) -> None:
    site.redirect("/report", "/café")
    site.answer(path="/caf%E9")

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 0


def test_public_ipv6_address_is_fetched(
    site: Site, names: Names, tmp_path: Path
) -> None:
    names["2606:2800:220:1::1"] = "2606:2800:220:1::1"
    site.answer()

    assert main(["http://[2606:2800:220:1::1]/report", str(tmp_path / "page.txt")]) == 0


# Refused addresses


@pytest.mark.parametrize(
    ("address", "cause"),
    [
        ("file:///etc/passwd", "expected an http or https address"),
        ("ftp://example.org/a", "expected an http or https address"),
        ("example.org/a", "expected an http or https address"),
        ("http:///a", "expected an http or https address"),
        ("http://[::1", "is not a web address"),
        ("http://example.org:port/", "is not a web address"),
        ("http://a..b/", "is not a web address"),
        ("http://user:secret@example.org/", "holds a user name or password"),
    ],
)
def test_address_that_is_not_a_plain_web_address_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    address: str,
    cause: str,
) -> None:
    code = main([address, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, cause, code, 1)
    assert site.requests == []


@pytest.mark.parametrize(
    "private",
    [
        "127.0.0.1",
        "10.0.0.8",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104  # an address that must be refused
        "224.0.1.1",
        "255.255.255.255",
        "::1",
        "::",
        "::127.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::1",
        "fe80::1",
        "fec0::1",
        "fc00::1",
        "ff02::1",
        "2001:db8::1",
    ],
)
def test_host_that_leads_to_a_private_address_is_refused(
    site: Site,
    names: Names,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    private: str,
) -> None:
    names["example.org"] = private

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "not a public address", code, 1)
    assert site.requests == []


def test_host_with_one_private_address_among_public_ones_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_, **__: [(2, 1, 6, "", (ip, 80)) for ip in (PUBLIC, "10.0.0.1")],
    )

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "10.0.0.1, not a public address", code, 1)
    assert site.requests == []


@pytest.mark.parametrize("embedded", ["::ffff:8.8.8.8", "64:ff9b::808:808"])
def test_public_ipv4_address_inside_ipv6_is_fetched(
    site: Site, names: Names, tmp_path: Path, embedded: str
) -> None:
    names["example.org"] = embedded
    site.answer()

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 0


def test_redirect_to_a_private_address_is_refused(
    site: Site, names: Names, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    names["inside.example"] = "192.168.0.1"
    site.redirect("/report", "http://inside.example/admin")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "inside.example leads to", code, 1)
    assert [path for path, _ in site.requests] == ["/report"]


@pytest.mark.parametrize("location", ["file:///etc/passwd", "ftp://example.org/a"])
def test_redirect_to_another_scheme_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], location: str
) -> None:
    site.redirect("/report", location)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "expected an http or https address", code, 1)


@pytest.mark.parametrize(("hops", "code"), [(5, 0), (6, 1)])
def test_five_redirects_are_followed_and_a_sixth_is_not(
    site: Site, tmp_path: Path, hops: int, code: int
) -> None:
    for here, there in itertools.pairwise(range(hops + 1)):
        site.redirect(f"/{here}", f"/{there}")
    site.answer(path=f"/{hops}")

    assert main(["http://example.org/0", str(tmp_path / "page.txt")]) == code
    assert len(site.requests) == 6


def test_unknown_host_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", fail)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "cannot resolve example.org", code, 1)


# Refused answers


@pytest.mark.parametrize(
    ("status", "cause"),
    [
        (403, "HTTP 403, which usually means a login or bot check"),
        (404, "HTTP 404\n"),
        (302, "HTTP 302\n"),
    ],
)
def test_answer_that_is_not_a_page_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    status: int,
    cause: str,
) -> None:
    site.answer(status=status)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, cause, code, 1)


def test_dropped_connection_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_: http.client.HTTPConnection) -> None:
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(http.client.HTTPConnection, "connect", refuse)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, f"cannot fetch {ADDRESS}", code, 1)


def test_answer_slower_than_the_limit_is_refused(
    names: Names,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()

    def stall(*_: object, **__: object) -> list[object]:
        release.wait(10)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", stall)
    monkeypatch.setattr(save_page, "MAX_FETCH_SECONDS", 0.05)
    try:
        code = main([ADDRESS, str(tmp_path / "page.txt")])
    finally:
        release.set()

    assert_refused(capsys, tmp_path, "no answer within", code, 1)


def test_oversized_page_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(save_page, "MAX_PAGE_BYTES", len(HTML) - 1)
    site.answer()

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "the page is over", code, 1)


def test_page_at_the_size_limit_is_saved(
    site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(save_page, "MAX_PAGE_BYTES", len(HTML))
    site.answer()

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 0


def test_page_cut_short_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site.answer(Content_Length=str(len(HTML) + 10))

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "cut short", code, 1)


def test_compressed_page_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site.answer(Content_Encoding="gzip")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "gzip encoding", code, 1)


@pytest.mark.parametrize(
    ("content_type", "cause"),
    [
        ("image/png", "the image/png type"),
        ("application/pdf", "the application/pdf type"),
        (None, "the unnamed type"),
    ],
)
def test_unsupported_type_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    content_type: str | None,
    cause: str,
) -> None:
    site.answer(content_type=content_type)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, cause, code, 1)


@pytest.mark.parametrize("charset", ["no-such-set", "undefined"])
def test_unreadable_character_set_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], charset: str
) -> None:
    site.answer(content_type=f"text/plain; charset={charset}")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, f"{charset!r} character set", code, 1)


@pytest.mark.parametrize(
    ("page", "cause"),
    [
        (("<body></body>", "text/html"), "0 characters of text; the page may need"),
        (("", "text/plain"), "0 characters of text; the text is almost empty"),
        ((f"<script>{PROSE}</script><p>Loading", "text/html"), "only 7 characters"),
    ],
)
def test_page_with_almost_no_text_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    page: tuple[str, str],
    cause: str,
) -> None:
    body, content_type = page
    site.answer(body, content_type=content_type)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, cause, code, 1)


@pytest.mark.parametrize(
    "body",
    [
        f'<p>{PROSE}</p><form><input name="p" type="password"></form>',
        f"<title>Just a moment...</title><p>{PROSE}</p>",
        f"<title>Sign in to your account</title><p>{PROSE}</p>",
        f"<title>Client Challenge</title><p>{PROSE}</p>",
        f"<title>Checking your browser</title><p>{PROSE}</p>",
        f"<p>Please verify you are human. {PROSE}</p>",
        f"<p>Enable JavaScript and cookies to continue. {PROSE}</p>",
    ],
)
def test_login_bot_or_script_notice_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str
) -> None:
    site.answer(body)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "login, bot check or JavaScript", code, 1)


def test_markup_the_parser_rejects_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    site.answer(f"<p>{PROSE}</p><![unknown[ x ]]>")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "markup cannot be parsed", code, 1)


def test_long_page_with_a_login_form_is_saved(site: Site, tmp_path: Path) -> None:
    site.answer(f'<p>{PROSE * 10}</p><input type="password">')

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 0


@pytest.mark.parametrize(
    "location", ["/login?next=report", "/account/Login.aspx", "http://sso.example.org/"]
)
def test_redirect_to_a_login_is_refused(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], location: str
) -> None:
    site.redirect("/report", location)
    site.answer(path=location.removeprefix("http://sso.example.org"))

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "redirects to a login", code, 1)


def test_page_about_logins_asked_for_by_name_is_saved(
    site: Site, tmp_path: Path
) -> None:
    site.redirect("/guides/login", "/guides/login/")
    site.answer(path="/guides/login/")

    assert main(["http://example.org/guides/login", str(tmp_path / "page.txt")]) == 0


# PDF


class FakePdftotext:
    """Stands in for the external program, writing `text` as its output."""

    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self.error = error

    def __call__(self, command: list[str], **_: object) -> None:
        _tool, *options, pdf, output = command
        assert options == ["-enc", "UTF-8"]
        assert Path(pdf).read_bytes().startswith(b"%PDF-")
        if self.error is not None:
            raise self.error
        Path(output).write_text(self.text, encoding="utf-8")


def use_pdftotext(monkeypatch: pytest.MonkeyPatch, tool: FakePdftotext) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: "pdftotext")
    monkeypatch.setattr(subprocess, "run", tool)


@pytest.mark.parametrize(
    "content_type", ["application/pdf", "application/octet-stream", None]
)
def test_pdf_is_saved_as_text_whatever_type_it_is_sent_as(
    site: Site,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    content_type: str | None,
) -> None:
    use_pdftotext(monkeypatch, FakePdftotext(f"Title\n\n{PROSE}\fPage two"))
    site.answer(b"%PDF-1.7 ...", content_type=content_type)
    output = tmp_path / "page.txt"

    assert main([ADDRESS, str(output)]) == 0

    assert output.read_text(encoding="utf-8") == f"Title\n{PROSE}\nPage two\n"


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(1, "pdftotext"),
        subprocess.TimeoutExpired("pdftotext", 60),
    ],
)
def test_pdf_that_pdftotext_cannot_read_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    use_pdftotext(monkeypatch, FakePdftotext(error=error))
    site.answer(b"%PDF-1.7 ...", content_type="application/pdf")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "pdftotext could not read the PDF", code, 1)


def test_scanned_pdf_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_pdftotext(monkeypatch, FakePdftotext("\f\f"))
    site.answer(b"%PDF-1.7 ...", content_type="application/pdf")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "0 characters of text; the PDF may be", code, 1)


def test_pdf_without_pdftotext_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)
    site.answer(b"%PDF-1.7 ...", content_type="application/pdf")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "pdftotext, which is not installed", code, 1)


def test_pdf_with_oversized_text_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_pdftotext(monkeypatch, FakePdftotext(PROSE))
    monkeypatch.setattr(save_page, "MAX_TEXT_FILE_BYTES", len(PROSE) - 1)
    site.answer(b"%PDF-1.7 ...", content_type="application/pdf")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "the text is over", code, 1)


# Files


@pytest.mark.parametrize(
    ("name", "content"), [("paper.html", HTML), ("Paper.TXT", PROSE)]
)
def test_file_is_saved_with_its_name_and_no_address(
    tmp_path: Path, name: str, content: str
) -> None:
    supplied, output = tmp_path / name, tmp_path / "page.txt"
    supplied.write_text(content, encoding="utf-8")

    assert main(["--file", str(supplied), str(output)]) == 0

    assert SENTENCE in output.read_text(encoding="utf-8")
    record = record_of(output)
    assert record["file"] == name
    assert "url" not in record


def test_supplied_pdf_is_saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    use_pdftotext(monkeypatch, FakePdftotext(PROSE))
    supplied, output = tmp_path / "paper.pdf", tmp_path / "page.txt"
    supplied.write_bytes(b"%PDF-1.7 ...")

    assert main(["--file", str(supplied), str(output)]) == 0
    assert SENTENCE in output.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "cause"), [("a.docx", "the .docx type"), ("a", "the unnamed type")]
)
def test_file_of_an_unsupported_type_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, cause: str
) -> None:
    (tmp_path / name).write_text(PROSE, encoding="utf-8")

    code = main(["--file", str(tmp_path / name), str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, cause, code, 1)


def test_oversized_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(save_page, "MAX_PAGE_BYTES", len(PROSE) - 1)
    (tmp_path / "a.txt").write_text(PROSE, encoding="utf-8")

    code = main(["--file", str(tmp_path / "a.txt"), str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "the file is over", code, 1)


def test_missing_file_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--file", str(tmp_path / "no.txt"), str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "cannot read", code, 2)


# Output


@pytest.mark.parametrize("taken", ["page.txt", "page.txt.source.json"])
def test_existing_output_is_kept_and_exits_2_before_any_request(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], taken: str
) -> None:
    (tmp_path / taken).write_text("kept", encoding="utf-8")

    assert main([ADDRESS, str(tmp_path / "page.txt")]) == 2

    assert "already exists" in capsys.readouterr().err
    assert [path.name for path in tmp_path.iterdir()] == [taken]
    assert (tmp_path / taken).read_text(encoding="utf-8") == "kept"
    assert site.requests == []


@pytest.mark.parametrize(
    ("name", "cause"),
    [("page.html", "must end in .txt"), ("no/page.txt", "does not exist")],
)
def test_unusable_output_name_exits_2_before_any_request(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    cause: str,
) -> None:
    code = main([ADDRESS, str(tmp_path / name)])

    assert_refused(capsys, tmp_path, cause, code, 2)
    assert site.requests == []


def test_text_that_grows_past_the_limit_in_utf8_is_refused(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = ("é" * 200).encode("cp1252")
    monkeypatch.setattr(save_page, "MAX_TEXT_FILE_BYTES", 300)
    site.answer(body, content_type="text/plain; charset=cp1252")

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "the text is over 300 bytes", code, 1)


def test_text_is_removed_when_its_record_cannot_be_written(
    site: Site,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    site.answer()
    real_open = Path.open

    def open_unless_record(path: Path, *args: object, **kwargs: object) -> object:
        if path.name.endswith(".source.json"):
            raise OSError("disk full")
        return real_open(path, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(Path, "open", open_unless_record)

    code = main([ADDRESS, str(tmp_path / "page.txt")])

    assert_refused(capsys, tmp_path, "disk full", code, 1)


# Isolated mode


def test_script_runs_in_isolated_mode(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text(PROSE, encoding="utf-8")
    script = Path(save_page.__file__)

    done = subprocess.run(  # noqa: S603  # this interpreter on this repository's script
        [sys.executable, "-I", script, "--file", "a.txt", "page.txt"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert (done.returncode, done.stderr) == (0, "")
    assert SENTENCE in (tmp_path / "page.txt").read_text(encoding="utf-8")
