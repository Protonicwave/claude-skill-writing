"""Quotes checked against pages that save_page.py saved."""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import pytest
import verify as verify_module
from verify import main

ADDRESS = "https://example.org/wage-rates"
QUOTE = "The National Living Wage is 12.71 pounds an hour from April 2026."
TEXT = f"Wage rates\n{QUOTE}\nThe rates change every April.\n"


def web_entry(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "key": "govuk2026",
        "url": ADDRESS,
        "title": "Minimum wage rates",
        "publisher": "GOV.UK",
        "published": "2026-04-01",
        "retrieved": "2026-11-25",
        "evidence": [{"claim": "The wage rose.", "quote": QUOTE, "text": "page.txt"}],
    }
    base.update(changes)
    return base


def paper_entry(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "key": "Feynman1982",
        "id": "10.1007/BF02650179",
        "title": "Simulating physics with computers",
        "authors": ["Feynman"],
        "year": 1982,
        "evidence": [{"claim": "x", "quote": "could we imitate every system?"}],
    }
    base.update(changes)
    return base


class NoRegistry:
    """Fails the test on any request: a web source needs none."""

    def __call__(self, url: str) -> bytes | None:
        pytest.fail(f"unexpected request {url}")


class OneRecord:
    """Crossref's record of the paper, and no OpenAlex record."""

    def __call__(self, url: str) -> bytes | None:
        if "crossref" not in url:
            return None
        work = {
            "title": ["Simulating physics with computers"],
            "author": [{"family": "Feynman", "given": "R."}],
            "issued": {"date-parts": [[1982]]},
            "abstract": "We ask: could we imitate every system?",
        }
        return json.dumps({"message": work}).encode()


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(verify_module, "RegistryClient", NoRegistry)
    save(tmp_path)
    return tmp_path


def save(folder: Path, name: str = "page.txt", **changes: object) -> None:
    """A saved page and its record, as save_page.py leaves them."""
    (folder / name).write_bytes(TEXT.encode())
    record: dict[str, object] = {
        "url": ADDRESS,
        "final_url": f"{ADDRESS}/current",
        "retrieved": "2026-11-25T18:25:03+00:00",
        "sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
    }
    record.update(changes)
    write_record(folder, json.dumps(record).encode(), name)


def write_record(folder: Path, content: bytes, name: str = "page.txt") -> None:
    (folder / f"{name}.source.json").write_bytes(content)


def run(folder: Path, *entries: dict[str, object], draft: str | None = None) -> int:
    path = folder / "sources.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in entries), encoding="utf-8")
    argv = [str(path)]
    if draft is not None:
        (folder / "draft.md").write_text(draft, encoding="utf-8")
        argv += ["--draft", str(folder / "draft.md")]
    return main(argv)


def row(out: str, key: str) -> list[str]:
    (line,) = (line for line in out.splitlines() if line.startswith(f"| {key} "))
    return [cell.strip() for cell in line.strip("|").split("|")]


# The row and the exit code


def test_quote_on_the_saved_page_is_passage_found_and_exits_0(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(folder, web_entry()) == 0

    out = capsys.readouterr().out
    assert row(out, "govuk2026") == [
        "govuk2026",
        "GOV.UK, Minimum wage rates (2026-04-01)",
        ADDRESS,
        f"{ADDRESS}/current",
        "2026-11-25",
        "title, publisher and date as cited, not checked",
        "not checked",
        "saved page",
        "The wage rose. (saved text page.txt)",
        "PASSAGE FOUND",
    ]
    assert "0 of 1 sources verified; 1 with each passage on a saved page." in out


def test_undated_page_says_so(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(folder, web_entry(published=None)) == 0

    cited = row(capsys.readouterr().out, "govuk2026")[1]
    assert cited == "GOV.UK, Minimum wage rates (undated)"


def test_verified_paper_and_found_passage_exit_0_together(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(verify_module, "RegistryClient", OneRecord)

    assert run(folder, paper_entry(), web_entry()) == 0

    out = capsys.readouterr().out
    assert row(out, "Feynman1982")[-1] == "VERIFIED"
    assert "1 of 2 sources verified; 1 with each passage on a saved page." in out


def test_paper_that_fails_keeps_exit_1_beside_a_found_passage(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(verify_module, "RegistryClient", OneRecord)

    assert run(folder, paper_entry(year=1999), web_entry()) == 1


@pytest.mark.parametrize("cited", [f"{ADDRESS}#rates", f"{ADDRESS}/current"])
def test_address_matches_without_its_fragment_and_after_a_redirect(
    folder: Path, cited: str
) -> None:
    assert run(folder, web_entry(url=cited)) == 0


# Claims that are not checked


def _no_record(folder: Path) -> None:
    (folder / "page.txt.source.json").unlink()


def _altered_text(folder: Path) -> None:
    with (folder / "page.txt").open("a", encoding="utf-8") as handle:
        handle.write("One more line.\n")


def _other_address(folder: Path) -> None:
    save(folder, url="https://example.com/a", final_url="https://example.com/a")


def _other_day(folder: Path) -> None:
    save(folder, retrieved="2026-11-24T10:00:00+00:00")


def _imported_file(folder: Path) -> None:
    record = {
        "file": "page.pdf",
        "retrieved": "2026-11-25T18:25:03+00:00",
        "sha256": hashlib.sha256(TEXT.encode()).hexdigest(),
    }
    write_record(folder, json.dumps(record).encode())


def _not_json(folder: Path) -> None:
    write_record(folder, b"{")


def _not_utf8(folder: Path) -> None:
    write_record(folder, b"\xff\xfe")


def _not_an_object(folder: Path) -> None:
    write_record(folder, b"[]")


def _bad_time(folder: Path) -> None:
    save(folder, retrieved="today")


def _oversized_record(folder: Path) -> None:
    save(folder, padding="x" * verify_module.MAX_PAGE_RECORD_BYTES)


NO_RECORD = "page.txt has no record of a page fetched by save_page.py"


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (_no_record, NO_RECORD),
        (_imported_file, NO_RECORD),
        (_not_json, NO_RECORD),
        (_not_utf8, NO_RECORD),
        (_not_an_object, NO_RECORD),
        (_bad_time, NO_RECORD),
        (_oversized_record, NO_RECORD),
        (_altered_text, "page.txt has changed since it was saved"),
        (_other_address, "page.txt was saved from https://example.com/a"),
        (_other_day, "page.txt was saved on 2026-11-24"),
    ],
)
def test_text_that_cannot_stand_for_the_page_leaves_the_claim_unchecked(
    folder: Path,
    capsys: pytest.CaptureFixture[str],
    damage: Callable[[Path], None],
    reason: str,
) -> None:
    damage(folder)

    assert run(folder, web_entry()) == 1

    cells = row(capsys.readouterr().out, "govuk2026")
    assert cells[-2:] == [f"The wage rose. ({reason})", "CLAIM NOT CHECKED"]


def test_quote_missing_from_the_page_leaves_the_claim_unchecked(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lost = "The wage is 99 pounds an hour."
    evidence = [
        {"claim": "Found.", "quote": QUOTE, "text": "page.txt"},
        {"claim": "Lost.", "quote": lost, "text": "page.txt"},
    ]

    assert run(folder, web_entry(evidence=evidence)) == 1

    cells = row(capsys.readouterr().out, "govuk2026")
    assert cells[-2:] == [
        "Found. (saved text page.txt)<br>Lost. (quote not found in the text read)",
        "CLAIM NOT CHECKED",
    ]


def test_one_quote_from_a_text_that_changed_leaves_the_source_unchecked(
    folder: Path,
) -> None:
    save(folder, "other.txt", sha256="0" * 64)
    evidence = [
        {"claim": "x", "quote": QUOTE, "text": name}
        for name in ("page.txt", "other.txt")
    ]

    assert run(folder, web_entry(evidence=evidence)) == 1


# Input


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"id": "10.1007/BF02650179"}, "either 'id' or 'url'"),
        ({"url": "example.org/a"}, "field 'url'"),
        ({"url": "ftp://example.org/a"}, "field 'url'"),
        ({"url": "https:///a"}, "field 'url'"),
        ({"url": "https://[::1"}, "field 'url'"),
        ({"url": None}, "field 'url'"),
        ({"title": " "}, "field 'title'"),
        ({"publisher": None}, "field 'publisher'"),
        ({"published": "April 2026"}, "field 'published'"),
        ({"published": "2026-13"}, "field 'published'"),
        ({"published": 2026}, "field 'published'"),
        ({"retrieved": None}, "field 'retrieved'"),
        ({"retrieved": "2026-11"}, "field 'retrieved'"),
        ({"retrieved": "20261125"}, "field 'retrieved'"),
        ({"evidence": []}, "field 'evidence'"),
        ({"evidence": [{"claim": "x", "quote": QUOTE}]}, "field 'text'"),
        ({"evidence": [{"claim": "x", "quote": QUOTE, "text": "no.txt"}]}, "no.txt"),
        ({"evidence": [{"claim": "x", "quote": "12.71", "text": "page.txt"}]}, "20"),
        ({"key": "a b"}, "key 'a b'"),
    ],
)
def test_invalid_web_source_exits_2(
    folder: Path,
    capsys: pytest.CaptureFixture[str],
    changes: dict[str, object],
    message: str,
) -> None:
    assert run(folder, web_entry(**changes)) == 2
    assert message in capsys.readouterr().err


def test_web_source_must_say_whether_it_is_dated(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    undeclared = web_entry()
    del undeclared["published"]

    assert run(folder, undeclared) == 2
    assert "field 'published'" in capsys.readouterr().err


@pytest.mark.parametrize("published", ["2026", "2026-04", "2026-04-30"])
def test_published_takes_a_year_month_or_day(folder: Path, published: str) -> None:
    assert run(folder, web_entry(published=published)) == 0


def test_one_page_under_two_keys_exits_2(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(folder, web_entry(), web_entry(key="other", url=f"{ADDRESS}#part"))

    assert code == 2
    assert f"{ADDRESS} is also cited as govuk2026" in capsys.readouterr().err


# The draft and the bibliography


def test_audit_accepts_a_cite_to_a_found_passage(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(folder, web_entry(), draft="It is 12.71 now [@govuk2026].") == 0
    assert "Nothing to report." in capsys.readouterr().out


def test_audit_warns_of_a_cite_whose_passage_was_not_found(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _no_record(folder)

    assert run(folder, web_entry(), draft="It rose [@govuk2026].") == 1

    out = capsys.readouterr().out
    assert "line 1: warning: `govuk2026` is cited but CLAIM NOT CHECKED" in out


@pytest.mark.parametrize(
    ("published", "warned"), [("2025-04-01", False), (None, True), ("2024", True)]
)
def test_audit_takes_the_year_from_the_published_date(
    folder: Path, capsys: pytest.CaptureFixture[str], published: str, warned: bool
) -> None:
    entry = web_entry(published=published)

    assert run(folder, entry, draft="GOV.UK (2025) reports it [@govuk2026].") == 0

    warning = "2025 appears in no quote from `govuk2026`"
    assert (warning in capsys.readouterr().out) is warned


def test_audit_lists_a_web_source_never_cited(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(verify_module, "RegistryClient", OneRecord)

    run(folder, web_entry(), paper_entry(), draft="See [@Feynman1982].")

    out = capsys.readouterr().out
    assert "`govuk2026` is in the sources but never cited" in out


def test_bib_leaves_a_web_source_out_and_names_it(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "s.jsonl").write_text(json.dumps(web_entry()), encoding="utf-8")
    bib = folder / "refs.bib"

    assert main([str(folder / "s.jsonl"), "--bib", str(bib)]) == 0

    assert bib.read_text(encoding="utf-8") == ""
    assert "left out: govuk2026 (PASSAGE FOUND)" in capsys.readouterr().err
