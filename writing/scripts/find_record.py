"""Propose registry records for a title, as candidates to cite and then verify.

Usage:
    find_record.py "<title>" [--author <surname>] [--year <year of the edition>]

Sends the title once each to Crossref, OpenAlex, arXiv and Open Library, and
prints one line per candidate: its identifier as a sources file takes it, its
year, title, authors, where it appeared, the registries that returned it, and
whether its title matches. Matching titles come first. `--author` narrows all
but the OpenAlex search. For a book with that title, the editions that have an
ISBN are listed one by one, newest first, or nearest to `--year` first.

A candidate is a search result, not a check: nothing here says it is the work
meant, and no file is read or written. Copy the fields that are right into the
sources file and run verify.py. Exits 0 when every registry answered, whether
or not anything was found, 1 when one was unavailable or sent a malformed
answer, with the others' candidates printed, and 2 when the arguments are
invalid.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import urllib.parse
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

# `python -I` leaves the script's own folder off sys.path, and its neighbours
# sit in it.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gap_search import (
    OPENALEX_ID_PREFIX,
    MalformedAnswerError,
    arxiv_papers,
    clean_text,
    doi_or_arxiv,
    json_items,
    search_answer,
    trim,
)
from verify import (
    CROSSREF_WORKS,
    EARLIEST_YEAR,
    Fetch,
    RegistryClient,
    RegistryUnavailableError,
    crossref_record,
    is_title_among,
    parse_isbn,
    visible_text,
    years_in,
)

MAX_TITLE_CHARACTERS = 300
MAX_AUTHOR_CHARACTERS = 100
MAX_HITS_PER_REGISTRY = 5
MAX_BOOKS_LISTED = 2
MAX_EDITIONS_READ = 100
MAX_EDITIONS_LISTED = 10
MAX_AUTHORS_LISTED = 6
MAX_CELL_CHARACTERS = 200
CROSSREF_SELECT = (
    "DOI,title,subtitle,author,issued,published-print,published-online,"
    "container-title,volume,page,article-number"
)
OPENALEX_SELECT = "id,doi,title,publication_year,authorships,primary_location"
OPEN_LIBRARY_FIELDS = "key,title,subtitle,author_name,first_publish_year,edition_count"
OPEN_LIBRARY = "https://openlibrary.org"

_NON_WORD = re.compile(r"[\W_]+")
_WORK_KEY = re.compile(r"/works/(OL[0-9]+W)")


@dataclass(frozen=True, slots=True)
class Wanted:
    """What the search is for: a title, and what narrows it."""

    title: str
    author: str | None
    year: int | None

    @property
    def words(self) -> str:
        """The title as lower-case words, so nothing in it reads as query syntax."""
        return _search_words(self.title)


@dataclass(frozen=True, slots=True)
class Candidate:
    label: str
    years: tuple[int, ...]
    title: str
    authors: tuple[str, ...]
    venue: str
    found_by: tuple[str, ...]
    is_title_match: bool


@dataclass(frozen=True, slots=True)
class Answer:
    """One registry's candidates, and what it could not answer, if anything."""

    candidates: tuple[Candidate, ...]
    note: str | None = None
    problem: str | None = None


type Search = Callable[[Wanted, Fetch], Answer]


def parse_wanted(title: str, author: str | None, year: int | None) -> Wanted:
    """The search asked for. Raises ValueError naming what is wrong with it."""
    _check_words("title", title, MAX_TITLE_CHARACTERS)
    if author is not None:
        _check_words("author", author, MAX_AUTHOR_CHARACTERS)
    if year is not None and year < EARLIEST_YEAR:
        raise ValueError(f"expected a year from {EARLIEST_YEAR}, got {year}")
    return Wanted(title, author, year)


def _check_words(name: str, text: str, limit: int) -> None:
    if len(text) > limit:
        raise ValueError(
            f"expected a {name} of at most {limit} characters, got {len(text)}"
        )
    if not _search_words(text):
        raise ValueError(f"expected a {name} with words in it, got {text!r}")


def _search_words(text: str) -> str:
    return _NON_WORD.sub(" ", text).strip().lower()


def find(wanted: Wanted, fetch: Fetch) -> dict[str, Answer]:
    """Each registry's answer. One that fails does not stop the others."""
    with ThreadPoolExecutor(len(SEARCHES)) as pool:
        pending = {
            name: pool.submit(_answer, search, wanted, fetch)
            for name, search in SEARCHES.items()
        }
    return {name: future.result() for name, future in pending.items()}


def _answer(search: Search, wanted: Wanted, fetch: Fetch) -> Answer:
    try:
        return search(wanted, fetch)
    except (RegistryUnavailableError, MalformedAnswerError) as err:
        return Answer((), problem=_problem(err))


def _problem(err: RegistryUnavailableError | MalformedAnswerError) -> str:
    if isinstance(err, MalformedAnswerError):
        return f"malformed answer ({err})"
    return f"unavailable ({err})"


def _search_crossref(wanted: Wanted, fetch: Fetch) -> Answer:
    query = {
        "query.bibliographic": wanted.title,
        "rows": str(MAX_HITS_PER_REGISTRY),
        "select": CROSSREF_SELECT,
    }
    if wanted.author is not None:
        query["query.author"] = wanted.author
    url = f"{CROSSREF_WORKS.rstrip('/')}?{urllib.parse.urlencode(query)}"
    works = json_items(search_answer(url, fetch), "message", "items")
    return Answer(
        tuple(
            candidate
            for work in works[:MAX_HITS_PER_REGISTRY]
            if (candidate := _crossref_candidate(wanted, url, work)) is not None
        )
    )


def _crossref_candidate(
    wanted: Wanted, url: str, work: dict[str, Any]
) -> Candidate | None:
    doi, _ = doi_or_arxiv(work.get("DOI"))
    if doi is None:
        return None
    record = crossref_record(url, work)
    place = (
        record.venue,
        record.volume and f"vol {record.volume}",
        record.first_page and f"p {record.first_page}",
    )
    return Candidate(
        label=f"doi:{doi}",
        years=record.years,
        title=visible_text(record.titles[-1]),
        authors=record.authors,
        venue=", ".join(part for part in place if part),
        found_by=("Crossref",),
        is_title_match=is_title_among(wanted.title, record.titles),
    )


def _search_openalex(wanted: Wanted, fetch: Fetch) -> Answer:
    query = {
        "select": OPENALEX_SELECT,
        "per-page": str(MAX_HITS_PER_REGISTRY),
        "filter": f"title.search:{wanted.words}",
    }
    url = f"https://api.openalex.org/works?{urllib.parse.urlencode(query)}"
    works = json_items(search_answer(url, fetch), "results")
    return Answer(
        tuple(
            _openalex_candidate(wanted, work) for work in works[:MAX_HITS_PER_REGISTRY]
        )
    )


def _openalex_candidate(wanted: Wanted, work: dict[str, Any]) -> Candidate:
    doi, arxiv = doi_or_arxiv(work.get("doi"))
    if doi is not None:
        label = f"doi:{doi}"
    elif arxiv is not None:
        label = f"arXiv:{arxiv}"
    else:
        label = f"OpenAlex:{_text(work.get('id')).removeprefix(OPENALEX_ID_PREFIX)}"
    title = _text(work.get("title"))
    authors = (
        _text(_as_dict(_as_dict(authorship).get("author")).get("display_name"))
        for authorship in _as_list(work.get("authorships"))
    )
    source = _as_dict(_as_dict(work.get("primary_location")).get("source"))
    return Candidate(
        label=label,
        years=_years(work.get("publication_year")),
        title=visible_text(title),
        authors=tuple(name for name in authors if name),
        venue=_text(source.get("display_name")),
        found_by=("OpenAlex",),
        is_title_match=is_title_among(wanted.title, (title,)),
    )


def _search_arxiv(wanted: Wanted, fetch: Fetch) -> Answer:
    terms = f'ti:"{wanted.words}"'
    if wanted.author is not None:
        terms += f' AND au:"{_search_words(wanted.author)}"'
    query = {"search_query": terms, "max_results": str(MAX_HITS_PER_REGISTRY)}
    url = f"https://export.arxiv.org/api/query?{urllib.parse.urlencode(query)}"
    papers = arxiv_papers(search_answer(url, fetch))
    return Answer(
        tuple(
            Candidate(
                label=f"arXiv:{identifier}",
                years=() if paper.published_year is None else (paper.published_year,),
                title=paper.title,
                authors=paper.authors,
                venue=paper.journal_ref or "arXiv",
                found_by=("arXiv",),
                is_title_match=is_title_among(wanted.title, (paper.title,)),
            )
            for identifier, paper in papers[:MAX_HITS_PER_REGISTRY]
        )
    )


def _search_open_library(wanted: Wanted, fetch: Fetch) -> Answer:
    query = {
        # Its title search misses a title given with its subtitle.
        "q": wanted.words,
        "fields": OPEN_LIBRARY_FIELDS,
        "limit": str(MAX_HITS_PER_REGISTRY),
    }
    if wanted.author is not None:
        query["author"] = _search_words(wanted.author)
    url = f"{OPEN_LIBRARY}/search.json?{urllib.parse.urlencode(query)}"
    works = json_items(search_answer(url, fetch), "docs")[:MAX_HITS_PER_REGISTRY]
    books = [
        book for work in works if (book := _book_candidate(wanted, work)) is not None
    ]
    editions: dict[str, Candidate] = {}
    expanded: set[str] = set()
    problems: list[str] = []
    for book in _books_to_list(wanted, books):
        try:
            found = _editions(wanted, book, fetch)
        except (RegistryUnavailableError, MalformedAnswerError) as err:
            problems.append(f"editions of {book.label} {_problem(err)}")
            continue
        if found:
            expanded.add(book.label)
        editions = found | editions
    ordered = sorted(
        editions.values(),
        key=lambda edition: (
            not edition.is_title_match,
            _years_away(edition, wanted.year),
        ),
    )
    hidden = len(ordered) - MAX_EDITIONS_LISTED
    return Answer(
        (
            *ordered[:MAX_EDITIONS_LISTED],
            *(book for book in books if book.label not in expanded),
        ),
        note=f"{hidden} more editions not listed; --year lists the nearest first"
        if hidden > 0
        else None,
        problem="; ".join(problems) or None,
    )


def _books_to_list(wanted: Wanted, books: Sequence[Candidate]) -> list[Candidate]:
    """The books to list editions of: the title itself, then titles that extend it.

    A catalogue may hold a book as several works, one titled "Optics (2nd
    Edition)" whose editions are titled "Optics".
    """
    named = [
        book
        for book in books
        if book.is_title_match or _search_words(book.title).startswith(wanted.words)
    ]
    named.sort(key=lambda book: not book.is_title_match)
    return named[:MAX_BOOKS_LISTED]


def _years_away(edition: Candidate, wanted: int | None) -> float:
    """How far down the list its year puts an edition: undated ones come last."""
    if not edition.years:
        return float("inf")
    if wanted is None:
        return -max(edition.years)
    return min(abs(year - wanted) for year in edition.years)


def _book_candidate(wanted: Wanted, work: dict[str, Any]) -> Candidate | None:
    key = _WORK_KEY.fullmatch(_text(work.get("key")))
    if key is None:
        return None
    titles = _book_titles(work)
    count = work.get("edition_count")
    return Candidate(
        label=f"OpenLibrary:{key[1]}",
        years=_years(work.get("first_publish_year")),
        title=titles[-1],
        authors=tuple(
            name for a in _as_list(work.get("author_name")) if (name := _text(a))
        ),
        venue=f"editions: {count}" if isinstance(count, int) else "",
        found_by=("Open Library",),
        is_title_match=is_title_among(wanted.title, titles),
    )


def _editions(wanted: Wanted, book: Candidate, fetch: Fetch) -> dict[str, Candidate]:
    """The book's editions that have an ISBN, by ISBN."""
    work = book.label.removeprefix("OpenLibrary:")
    url = f"{OPEN_LIBRARY}/works/{work}/editions.json?limit={MAX_EDITIONS_READ}"
    found: dict[str, Candidate] = {}
    for edition in json_items(search_answer(url, fetch), "entries"):
        isbn = _first_isbn(edition)
        if isbn is None:
            continue
        titles = _book_titles(edition)
        publishers = (_text(name) for name in _as_list(edition.get("publishers")))
        found.setdefault(
            isbn,
            replace(
                book,
                label=f"isbn:{isbn}",
                years=years_in(_text(edition.get("publish_date"))),
                title=titles[-1],
                venue=", ".join(name for name in publishers if name),
                is_title_match=is_title_among(wanted.title, titles),
            ),
        )

    return found


def _first_isbn(edition: dict[str, Any]) -> str | None:
    for raw in _as_list(edition.get("isbn_13")) + _as_list(edition.get("isbn_10")):
        try:
            return str(parse_isbn(_text(raw)))
        except ValueError:
            continue
    return None


def _book_titles(book: dict[str, Any]) -> tuple[str, ...]:
    title, subtitle = _text(book.get("title")), _text(book.get("subtitle"))
    return (title, f"{title}: {subtitle}") if subtitle else (title,)


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _years(value: object) -> tuple[int, ...]:
    if isinstance(value, int) and not isinstance(value, bool):
        return (value,)
    return ()


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


# The order candidates are listed in: the registrant's own record first.
SEARCHES: dict[str, Search] = {
    "Crossref": _search_crossref,
    "OpenAlex": _search_openalex,
    "arXiv": _search_arxiv,
    "Open Library": _search_open_library,
}


def ranked(answers: dict[str, Answer]) -> list[Candidate]:
    """The candidates, each identifier once and matching titles first."""
    merged: dict[str, Candidate] = {}
    for answer in answers.values():
        for candidate in answer.candidates:
            earlier = merged.get(candidate.label)
            merged[candidate.label] = (
                candidate if earlier is None else _merge(earlier, candidate)
            )
    return sorted(merged.values(), key=lambda candidate: not candidate.is_title_match)


def _merge(earlier: Candidate, later: Candidate) -> Candidate:
    return replace(
        earlier,
        years=earlier.years or later.years,
        authors=earlier.authors or later.authors,
        venue=earlier.venue or later.venue,
        found_by=tuple(dict.fromkeys(earlier.found_by + later.found_by)),
        is_title_match=earlier.is_title_match or later.is_title_match,
    )


def render(answers: dict[str, Answer]) -> str:
    """What the search prints: a summary, each problem and note, each candidate."""
    candidates = ranked(answers)
    answered = sum(answer.problem is None for answer in answers.values())
    lines = [
        f"{answered} of {len(answers)} registries answered; "
        f"{len(candidates)} candidates, each to be checked with verify.py."
    ]
    for name, answer in answers.items():
        lines += [f"{name}: {text}" for text in (answer.problem, answer.note) if text]
    return "\n".join([*lines, *(_line(candidate) for candidate in candidates)])


def _line(candidate: Candidate) -> str:
    authors = list(candidate.authors[:MAX_AUTHORS_LISTED])
    hidden = len(candidate.authors) - len(authors)
    if hidden > 0:
        authors.append(f"and {hidden} more")
    cells = (
        candidate.label,
        ", ".join(str(year) for year in candidate.years) or "no year",
        candidate.title or "no title",
        "; ".join(authors) or "no authors",
        candidate.venue or "no venue",
        ", ".join(candidate.found_by),
        "title matches" if candidate.is_title_match else "title differs",
    )
    return " | ".join(trim(clean_text(cell), MAX_CELL_CHARACTERS) for cell in cells)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Propose registry records for a title, to check with verify.py."
    )
    parser.add_argument("title", help="the title, or its main words")
    parser.add_argument("--author", metavar="SURNAME", help="one author's surname")
    parser.add_argument(
        "--year", type=int, help="list a book's editions nearest this year first"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(None if argv is None else list(argv))
    try:
        wanted = parse_wanted(args.title, args.author, args.year)
    except ValueError as err:
        print(f"find_record.py: {err}", file=sys.stderr)
        return 2
    # Titles and names are UTF-8; a Windows console defaults to a legacy code
    # page that would fail on them.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    answers = find(wanted, RegistryClient())
    print(render(answers))
    return 0 if all(answer.problem is None for answer in answers.values()) else 1


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover: entry point; main is tested directly
