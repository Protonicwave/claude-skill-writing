"""Fetch human lay summaries for the explainer register's style range.

Usage: python evals/fetch_lay.py OUT [--per-source N]

Writes OUT as JSON Lines, one {"source", "id", "text"} per summary: eLife
digests of research articles in Physics of Living Systems, and author
summaries of PLOS Computational Biology research articles, all published
from 2015 to 2019, so before generated text was common. Both journals publish
under CC BY. Each source gives its first N summaries (default 60) of at least
150 words, oldest first. The texts stay out of git: only style.py's derived
numbers enter the repo.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

# check.py ships with the skill and cannot import from evals, so evals reach it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "writing" / "scripts"))
from check import Format, text_style

Fetch = Callable[[str], bytes]

ELIFE_LIST = (
    "https://api.elifesciences.org/articles?per-page=100&page={page}&order=asc"
    "&subject[]=physics-of-living-systems&type[]=research-article"
)
ELIFE_ARTICLE = "https://api.elifesciences.org/articles/{id}"
PLOS_SEARCH = (
    "https://api.plos.org/search?q=journal_key:PLoSCompBiol%20AND%20doc_type:full"
    "%20AND%20article_type:%22Research%20Article%22%20AND%20publication_date:"
    "%5B2015-01-01T00:00:00Z%20TO%202019-12-31T23:59:59Z%5D"
    "&fl=id&sort=publication_date%20asc&rows={rows}&start={start}&wt=json"
)
PLOS_ARTICLE = (
    "https://journals.plos.org/ploscompbiol/article/file?id={id}&type=manuscript"
)
FIRST_YEAR, LAST_YEAR = 2015, 2019
PAUSE_SECONDS = 0.2
SUMMARY = re.compile(r'<abstract abstract-type="summary">(.*?)</abstract>', re.DOTALL)
PARAGRAPH = re.compile(r"<p>(.*?)</p>", re.DOTALL)
TAG = re.compile(r"<[^>]+>")


def plain(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TAG.sub("", markup))).strip()


def long_enough(text: str) -> bool:
    """Long enough for the style meter, counted as it counts."""
    return text_style(text, Format.PLAIN) is not None


def elife(fetch: Fetch) -> Iterator[tuple[str, str]]:
    page = 1
    while True:
        items = json.loads(fetch(ELIFE_LIST.format(page=page)))["items"]
        if not items:
            return
        for item in items:
            year = int(item["published"][:4])
            if year > LAST_YEAR:
                return
            if year >= FIRST_YEAR:
                article = json.loads(fetch(ELIFE_ARTICLE.format(id=item["id"])))
                blocks = article.get("digest", {}).get("content", [])
                text = "\n\n".join(
                    plain(b["text"]) for b in blocks if b.get("type") == "paragraph"
                )
                yield item["id"], text
        page += 1


def plos(fetch: Fetch, rows: int = 100) -> Iterator[tuple[str, str]]:
    start = 0
    while True:
        docs = json.loads(fetch(PLOS_SEARCH.format(rows=rows, start=start)))[
            "response"
        ]["docs"]
        if not docs:
            return
        for doc in docs:
            xml = fetch(PLOS_ARTICLE.format(id=doc["id"])).decode("utf-8")
            if found := SUMMARY.search(xml):
                yield (
                    doc["id"],
                    "\n\n".join(plain(p) for p in PARAGRAPH.findall(found.group(1))),
                )
        start += rows


def collect(fetch: Fetch, per_source: int) -> list[dict[str, str]]:
    records = []
    for source, summaries in (
        ("eLife", elife(fetch)),
        ("PLOS Computational Biology", plos(fetch)),
    ):
        kept = 0
        for identifier, text in summaries:
            if long_enough(text):
                records.append({"source": source, "id": identifier, "text": text})
                kept += 1
            if kept == per_source:
                break
    return records


def http_fetch(
    url: str,
) -> bytes:  # pragma: no cover - network; collect is tested with a fake
    time.sleep(PAUSE_SECONDS)
    headers = {"User-Agent": "style-range-fetch/0.1"}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 - fixed https URLs
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed https URLs
        body: bytes = response.read()
    return body


def main(argv: list[str] | None = None, fetch: Fetch = http_fetch) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--per-source", type=int, default=60)
    args = parser.parse_args(argv)
    records = collect(fetch, args.per_source)
    lines = "".join(json.dumps(record) + "\n" for record in records)
    args.out.write_text(lines, encoding="utf-8")
    for source in sorted({r["source"] for r in records}):
        print(f"{source}: {sum(r['source'] == source for r in records)} summaries")
    return 0


if __name__ == "__main__":  # pragma: no cover - entry point only
    sys.exit(main())
