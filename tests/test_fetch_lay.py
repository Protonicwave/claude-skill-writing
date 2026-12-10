import json
from pathlib import Path

import pytest
from fetch_lay import (
    ELIFE_ARTICLE,
    ELIFE_LIST,
    PLOS_ARTICLE,
    PLOS_SEARCH,
    collect,
    elife,
    main,
    plain,
    plos,
)

LONG = " ".join(["word"] * 150)


def elife_pages() -> dict[str, bytes]:
    items = [
        {"id": "1", "published": "2014-05-01T00:00:00Z"},
        {"id": "2", "published": "2015-02-01T00:00:00Z"},
        {"id": "3", "published": "2016-02-01T00:00:00Z"},
    ]
    digest = {
        "digest": {
            "content": [
                {"type": "paragraph", "text": f"<i>{LONG}</i>"},
                {"type": "image", "text": "ignored"},
            ]
        }
    }
    return {
        ELIFE_LIST.format(page=1): json.dumps({"items": items}).encode(),
        ELIFE_LIST.format(page=2): json.dumps({"items": []}).encode(),
        ELIFE_ARTICLE.format(id="2"): json.dumps(digest).encode(),
        ELIFE_ARTICLE.format(id="3"): json.dumps({}).encode(),
    }


def plos_pages(rows: int) -> dict[str, bytes]:
    summary = (
        '<abstract abstract-type="summary"><title>Author summary</title>'
        f"<p>{LONG} &amp; more</p></abstract>"
    )
    return {
        PLOS_SEARCH.format(rows=rows, start=0): json.dumps(
            {"response": {"docs": [{"id": "a"}, {"id": "b"}]}}
        ).encode(),
        PLOS_SEARCH.format(rows=rows, start=rows): json.dumps(
            {"response": {"docs": []}}
        ).encode(),
        PLOS_ARTICLE.format(id="a"): summary.encode(),
        PLOS_ARTICLE.format(id="b"): b"<article>no summary</article>",
    }


def test_plain_strips_markup_and_entities() -> None:
    assert plain("<i>a</i>  &amp;\n b") == "a & b"


def test_elife_keeps_paragraphs_from_the_years_in_range() -> None:
    pages = elife_pages()
    found = list(elife(pages.__getitem__))
    assert found == [("2", LONG), ("3", "")]


def test_elife_stops_at_the_first_article_after_the_range() -> None:
    pages = elife_pages()
    late = {"items": [{"id": "9", "published": "2020-01-01T00:00:00Z"}]}
    pages[ELIFE_LIST.format(page=2)] = json.dumps(late).encode()
    assert [identifier for identifier, _ in elife(pages.__getitem__)] == ["2", "3"]


def test_plos_reads_author_summaries_and_skips_articles_without_one() -> None:
    found = list(plos(plos_pages(2).__getitem__, rows=2))
    assert found == [("a", f"{LONG} & more")]


def test_collect_keeps_long_summaries_up_to_the_limit() -> None:
    pages = elife_pages() | plos_pages(100)
    records = collect(pages.__getitem__, per_source=1)
    assert [(r["source"], r["id"]) for r in records] == [
        ("eLife", "2"),
        ("PLOS Computational Biology", "a"),
    ]


def test_main_writes_json_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = elife_pages() | plos_pages(100)
    out = tmp_path / "lay.jsonl"
    assert main([str(out), "--per-source", "5"], fetch=pages.__getitem__) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["id"] for line in lines] == ["2", "a"]
    assert "eLife: 1 summaries" in capsys.readouterr().out
