"""Books checked by ISBN against Open Library."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest
import verify as verify_module
from verify import RegistryUnavailableError, main

ISBN = "9780521592710"
QUOTE = "Probability theory is an extension of Aristotelian logic."


def book_entry(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "key": "Jaynes2003",
        "id": "isbn:978-0-521-59271-0",
        "title": "Probability Theory: The Logic of Science",
        "authors": ["Jaynes"],
        "year": 2003,
        "pages": "112",
        "evidence": [{"claim": "It extends logic.", "quote": QUOTE, "text": "b.txt"}],
    }
    base.update(changes)
    return base


def book(**changes: object) -> bytes:
    """Open Library's answer for Jaynes 2003, with fields replaced."""
    record: dict[str, object] = {
        "key": "/books/OL22584017M",
        "title": "PROBABILITY THEORY: THE LOGIC OF SCIENCE.",
        "authors": [{"name": "E. T. Jaynes"}],
        "publishers": [
            {"name": "Cambridge University Press"},
            {"name": "CAMBRIDGE UNIV PRESS"},
        ],
        "publish_date": "Jun 09, 2003",
    }
    record.update(changes)
    return json.dumps({f"ISBN:{ISBN}": record}).encode()


class OpenLibrary:
    """Answers the one request a book makes, and fails the test on any other."""

    def __init__(self, answer: bytes | Exception | None) -> None:
        self.answer = answer

    def __call__(self, url: str) -> bytes | None:
        if not url.startswith("https://openlibrary.org/api/books?"):
            pytest.fail(f"unexpected request {url}")
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def run(
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    answer: bytes | Exception | None,
    *entries: dict[str, object],
    options: Sequence[str] = (),
) -> int:
    registry = OpenLibrary(answer)
    monkeypatch.setattr(verify_module, "RegistryClient", lambda: registry)
    (folder / "b.txt").write_text(f"Preface. {QUOTE}", encoding="utf-8")
    path = folder / "sources.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    return main([str(path), *options])


def row(out: str) -> list[str]:
    (line,) = (line for line in out.splitlines() if line.startswith("| Jaynes2003 "))
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_matching_book_is_verified_with_a_row_naming_the_edition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(tmp_path, monkeypatch, book(), book_entry()) == 0

    cells = row(capsys.readouterr().out)
    assert cells[2] == f"isbn:{ISBN}"
    assert cells[3] == (
        f"https://openlibrary.org/api/books?bibkeys=ISBN:{ISBN}&jscmd=data&format=json"
    )
    assert cells[5] == (
        "match / match / match / not given / not in record; "
        "venue Cambridge University Press, CAMBRIDGE UNIV PRESS"
    )
    assert cells[6] == "not checked"
    assert cells[7] == "edition dated Jun 09, 2003"
    assert cells[8] == "It extends logic. (saved text b.txt)"
    assert cells[9] == "VERIFIED"


@pytest.mark.parametrize(
    "isbn",
    [
        "isbn:9780521592710",
        "ISBN 0-521-59271-2",
        "ISBN: 0521592712",
        "isbn978 0521592710",
    ],
)
def test_isbn_is_read_in_its_usual_forms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, isbn: str
) -> None:
    assert run(tmp_path, monkeypatch, book(), book_entry(id=isbn)) == 0


def test_isbn_ending_in_x_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 0-8044-2957-X is printed in the book itself, whose ISBN-13 ends 2957-3.
    assert run(tmp_path, monkeypatch, b"{}", book_entry(id="isbn:080442957x")) == 1
    assert "isbn:9780804429573" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("isbn", "problem"),
    [
        ("isbn:9780521592711", "check digit"),
        ("isbn:0521592713", "check digit"),
        ("isbn:97805215927", "10 or 13 digits"),
        ("isbn:X521592712", "10 or 13 digits"),
        ("isbn:1230521592710", "10 or 13 digits"),
        ("isbn:", "10 or 13 digits"),
        ("isbn:\N{ARABIC-INDIC DIGIT NINE}780521592710", "10 or 13 digits"),
        ("9780521592710", "isbn: and an ISBN"),
    ],
)
def test_bad_isbn_exits_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    isbn: str,
    problem: str,
) -> None:
    assert run(tmp_path, monkeypatch, book(), book_entry(id=isbn)) == 2
    err = capsys.readouterr().err
    assert "line 1" in err
    assert problem in err


def test_one_book_under_both_its_isbns_is_a_duplicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    second = book_entry(key="Again", id="isbn:0521592712")
    assert run(tmp_path, monkeypatch, book(), book_entry(), second) == 2
    assert "also cited as Jaynes2003" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("fields", "detail"),
    [
        (({"title": "Probability"}, {}), "record has 'PROBABILITY THEORY"),
        (({"authors": ["Jeffreys"]}, {}), "author 1: cited Jeffreys, record has E. T."),
        (({"authors": ["Jaynes", "Bretthorst"]}, {}), "cited 2, record has 1"),
        (({"year": 2002}, {}), "record gives 2003"),
        (({}, {"publish_date": "Third printing"}), "record gives no year"),
        (({}, {"publish_date": "No. 20031"}), "record gives no year"),
        (({}, {"publish_date": None}), "record gives no year"),
        (({}, {"authors": None}), "cited 1, record has 0"),
        (({}, {"title": None}), "record has ''"),
    ],
)
def test_a_field_that_differs_is_a_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fields: tuple[dict[str, object], dict[str, object]],
    detail: str,
) -> None:
    cited, recorded = fields
    assert run(tmp_path, monkeypatch, book(**recorded), book_entry(**cited)) == 1
    cells = row(capsys.readouterr().out)
    assert detail in cells[5]
    assert cells[9] == "MISMATCH"


@pytest.mark.parametrize(
    "recorded",
    [
        {"publish_date": "2003"},
        {"publish_date": "c2003."},
        {"publish_date": "2003-06-09"},
        {"title": "Probability Theory", "subtitle": "The Logic of Science"},
        {"authors": [{"name": "Jaynes, E. T."}]},
        {"authors": [{"name": "E. T. Jaynes"}, {"url": "/authors/OL1A"}, "x"]},
    ],
)
def test_catalogue_forms_of_the_same_field_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recorded: dict[str, object]
) -> None:
    assert run(tmp_path, monkeypatch, book(**recorded), book_entry()) == 0


def test_main_title_alone_matches_when_the_record_has_a_subtitle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer = book(title="Probability Theory", subtitle="The Logic of Science")
    cited = book_entry(title="Probability theory")
    assert run(tmp_path, monkeypatch, answer, cited) == 0


def test_quote_in_no_supplied_text_is_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    evidence = [{"claim": "x", "quote": "A passage the book does not hold."}]
    cited = book_entry(evidence=evidence)
    assert run(tmp_path, monkeypatch, book(), cited) == 1
    assert row(capsys.readouterr().out)[9] == "CLAIM NOT CHECKED"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (b"{}", "no Open Library record for this ISBN"),
        (None, "no Open Library record for this ISBN"),
        (b"<html>", "Open Library returned an unreadable record"),
        (b"[]", "Open Library returned an unreadable record"),
        (b'{"ISBN:9780521592710": 3}', "Open Library returned an unreadable record"),
        (b'{"ISBN:9780804429573": {}}', "Open Library returned an unreadable record"),
        (
            RegistryUnavailableError("openlibrary.org: HTTP 503"),
            "Open Library unavailable (openlibrary.org: HTTP 503)",
        ),
    ],
)
def test_book_without_a_usable_record_is_unverified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: bytes | Exception | None,
    reason: str,
) -> None:
    assert run(tmp_path, monkeypatch, answer, book_entry()) == 1
    cells = row(capsys.readouterr().out)
    assert reason in cells[5]
    assert cells[9] == "UNVERIFIED"


def test_bib_entry_of_a_book_comes_from_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bib = tmp_path / "references.bib"
    answer = book(
        title="Probability Theory & Practice",
        authors=[{"name": "E. T. Jaynes"}, {"name": "Open Science Collaboration"}],
        publishers=[{"name": "Wiley & Sons"}, {"name": "Wiley"}],
    )
    cited = book_entry(
        title="Probability theory practice",
        authors=["Jaynes", "Collaboration"],
    )
    options = ["--bib", str(bib)]
    assert run(tmp_path, monkeypatch, answer, cited, options=options) == 0
    assert bib.read_text(encoding="utf-8") == (
        "@book{Jaynes2003,\n"
        "  author = {E. T. Jaynes and {Open Science Collaboration}},\n"
        "  title = {Probability Theory \\& Practice},\n"
        "  publisher = {Wiley \\& Sons},\n"
        "  year = {2003},\n"
        "  isbn = {9780521592710},\n"
        "}\n"
    )


def test_bib_entry_leaves_out_a_publisher_the_record_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bib = tmp_path / "references.bib"
    options = ["--bib", str(bib)]
    answer = book(publishers=None)
    assert run(tmp_path, monkeypatch, answer, book_entry(), options=options) == 0
    assert "publisher" not in bib.read_text(encoding="utf-8")
