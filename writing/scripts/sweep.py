"""Rank a field's candidate papers from the citations of its published reviews.

Usage:
    sweep.py <seed> [<seed> ...] --out <folder>/sweep.jsonl
        [--held <id> ...] [--since YYYY-MM-DD] [--terms "<words>"]

Each seed, a DOI or arXiv identifier of a review, is looked up in OpenAlex and
every work it cites is fetched, 50 to a request. A paper the user already
holds, given with `--held`, is a seed too and is marked as held wherever it is
listed. The works are ranked by how many seeds cite them, then by their
citation counts; a preprint and its published version are listed once, under
both identifiers, when OpenAlex links them or their titles match. Then one
request lists the most-cited works that cite the ten highest-ranked papers,
published on or after `--since` (by default 1 January of the newest
review's year) and, with `--terms`, with those words in the title or abstract; they
are ranked by how many of those ten they cite. A retracted work is flagged,
and each line of the file counts the reviews citing the work apart from the
held papers.

The top of each list prints as a Markdown table, after a line per seed with
its number of references in OpenAlex; every candidate goes to the `--out`
file, one JSON object a line. Registry responses are kept for 24 hours in
`sources.cache.json` beside it. No request starts after 120 s. Exits 0 when
the sweep is complete, 1 when no seed is in OpenAlex or the sweep stopped
early, which the output names as partial, 2 when the arguments are invalid or
the output name is taken, and 3 when the output cannot be written.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import time
import urllib.parse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

# `python -I` leaves the script's own folder off sys.path, and verify.py sits in it.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gap_search import (
    CACHE_NAME,
    MalformedAnswerError,
    clean_text,
    doi_or_arxiv,
    json_items,
    search_answer,
    trim,
)
from verify import (
    ARXIV_DOI_PREFIX,
    ArxivId,
    Fetch,
    PaperId,
    RegistryClient,
    RegistryUnavailableError,
    ResponseCache,
    parse_identifier,
)

MAX_SEEDS = 20
BATCH_SIZE = 50
MAX_REFERENCED_WORKS = 5000
TOP_CITED_FOR_CITING = 10
MAX_CITING_WORKS = 50
MAX_TERMS_WORDS = 8
MIN_TITLE_WORDS_TO_MERGE = 4
MAX_RUN_SECONDS = 120.0
PRINTED_CITED_ROWS = 60
PRINTED_CITING_ROWS = 20
MAX_TITLE_CHARACTERS = 120
WORK_FIELDS = "id,doi,title,publication_year,ids,is_retracted,cited_by_count"
OPENALEX_WORK = "https://api.openalex.org/works/doi:"
OPENALEX_WORKS = "https://api.openalex.org/works?per-page={count}&select={fields}"
OPENALEX_ID_PREFIX = "https://openalex.org/"


@dataclass(frozen=True, slots=True)
class Work:
    """One OpenAlex record, with the works it cites when they were asked for."""

    openalex: str
    doi: str | None
    arxiv: str | None
    title: str
    year: int | None
    cited_by: int
    is_retracted: bool
    references: tuple[str, ...]

    @property
    def keys(self) -> frozenset[str]:
        return work_keys(self.doi, self.arxiv, (self.openalex,), self.title)


@dataclass(frozen=True, slots=True)
class Candidate:
    """A paper under every version's identifiers, with what ranks it."""

    openalex: tuple[str, ...]
    doi: str | None
    arxiv: str | None
    title: str
    year: int | None
    cited_by: int
    is_retracted: bool
    seeds: frozenset[int]
    cites_top: int

    @property
    def keys(self) -> frozenset[str]:
        return work_keys(self.doi, self.arxiv, self.openalex, self.title)

    def merged(self, other: Candidate) -> Candidate:
        years = [year for year in (self.year, other.year) if year is not None]
        return Candidate(
            openalex=self.openalex
            + tuple(name for name in other.openalex if name not in self.openalex),
            doi=self.doi or other.doi,
            arxiv=self.arxiv or other.arxiv,
            title=self.title or other.title,
            year=min(years) if years else None,
            cited_by=max(self.cited_by, other.cited_by),
            is_retracted=self.is_retracted or other.is_retracted,
            seeds=self.seeds | other.seeds,
            cites_top=max(self.cites_top, other.cites_top),
        )


@dataclass(frozen=True, slots=True)
class Seed:
    """A seed as given, and its record, or None when OpenAlex has none."""

    identifier: PaperId
    is_held: bool
    work: Work | None


@dataclass(frozen=True, slots=True)
class SweepResult:
    seeds: tuple[Seed, ...]
    cited: tuple[Candidate, ...]
    citing: tuple[Candidate, ...]
    citing_since: date | None
    unresolved: int
    problem: str | None


class _StoppedError(Exception):
    """The sweep cannot go on; what it found so far still stands."""


def work_keys(
    doi: str | None, arxiv: str | None, openalex: Iterable[str], title: str
) -> frozenset[str]:
    """Identifiers that mark another record as a version of the same paper."""
    keys = {f"openalex:{name}" for name in openalex}
    keys |= {f"doi:{doi}"} if doi else set()
    keys |= {f"arxiv:{arxiv}"} if arxiv else set()
    words = "".join(c if c.isalnum() else " " for c in title.casefold()).split()
    if len(words) >= MIN_TITLE_WORDS_TO_MERGE:
        keys.add("title:" + " ".join(words))
    return frozenset(keys)


def identifier_keys(identifier: PaperId) -> frozenset[str]:
    if isinstance(identifier, ArxivId):
        return frozenset({f"arxiv:{identifier.base}"})
    return frozenset({f"doi:{identifier}"})


def parse_seeds(raw: Sequence[str], held: Sequence[str]) -> tuple[Seed, ...]:
    """The seeds, then the held papers, each parsed once.

    Raises ValueError naming an identifier that is not a DOI or arXiv
    identifier, one given twice, or a count outside 1 to MAX_SEEDS.
    """
    given = [(text, False) for text in raw] + [(text, True) for text in held]
    if not 1 <= len(given) <= MAX_SEEDS:
        raise ValueError(f"expected 1 to {MAX_SEEDS} seeds, got {len(given)}")
    seeds: list[Seed] = []
    seen: set[frozenset[str]] = set()
    for text, is_held in given:
        identifier = parse_identifier(text)
        keys = identifier_keys(identifier)
        if keys in seen:
            raise ValueError(f"seed {text!r} is given twice")
        seen.add(keys)
        seeds.append(Seed(identifier, is_held, None))
    return tuple(seeds)


def parse_terms(raw: str | None) -> str | None:
    """The terms on one line; raises ValueError for too many or for a comma.

    A comma would end OpenAlex's filter; `clean_text` has already turned any
    `|`, which would split it, into `/`.
    """
    if raw is None:
        return None
    terms = clean_text(raw)
    words = len(terms.split())
    if not 1 <= words <= MAX_TERMS_WORDS:
        raise ValueError(f"expected 1 to {MAX_TERMS_WORDS} terms, got {words}")
    if "," in terms:
        raise ValueError(f"terms may not hold a comma, got {terms!r}")
    return terms


def parse_since(raw: str | None) -> date | None:
    """A date from YYYY-MM-DD or YYYY; raises ValueError for anything else."""
    if raw is None:
        return None
    text = raw.strip()
    try:
        return date(int(text), 1, 1) if text.isdigit() else date.fromisoformat(text)
    except ValueError as err:
        raise ValueError(
            f"expected --since as YYYY-MM-DD or YYYY, got {raw!r}"
        ) from err


def sweep(
    seeds: Sequence[Seed],
    fetch: Fetch,
    *,
    since: date | None = None,
    terms: str | None = None,
    now: Callable[[], float] = time.monotonic,
) -> SweepResult:
    """Rank the works the seeds cite, then the newer works citing the top ten."""
    run = _Sweep(fetch, now() + MAX_RUN_SECONDS, now)
    try:
        run.look_up_seeds(seeds)
        run.fetch_cited()
        run.fetch_citing(since, terms)
    except (RegistryUnavailableError, MalformedAnswerError, _StoppedError) as err:
        run.problem = str(err)
    return SweepResult(
        tuple(run.seeds),
        tuple(run.cited),
        tuple(run.citing),
        run.citing_since,
        run.unresolved,
        run.problem,
    )


@dataclass(slots=True)
class _Sweep:
    fetch: Fetch
    deadline: float
    now: Callable[[], float]
    seeds: list[Seed] = field(default_factory=list)
    cited: list[Candidate] = field(default_factory=list)
    citing: list[Candidate] = field(default_factory=list)
    citing_since: date | None = None
    unresolved: int = 0
    problem: str | None = None

    def check_time(self) -> None:
        if self.now() > self.deadline:
            raise _StoppedError(f"run time limit of {MAX_RUN_SECONDS:.0f} s reached")

    def ask(self, url: str) -> bytes:
        self.check_time()
        return search_answer(url, self.fetch)

    def look_up_seeds(self, seeds: Sequence[Seed]) -> None:
        self.seeds = list(seeds)
        for index, seed in enumerate(seeds):
            self.check_time()
            body = self.fetch(_seed_url(seed.identifier))
            if body is not None:
                self.seeds[index] = Seed(
                    seed.identifier, seed.is_held, _seed_work(body)
                )
        if all(seed.work is None for seed in self.seeds):
            raise _StoppedError("no seed is in OpenAlex")

    def fetch_cited(self) -> None:
        citing_seeds: dict[str, set[int]] = {}
        for index, seed in enumerate(self.seeds):
            for name in seed.work.references if seed.work else ():
                citing_seeds.setdefault(name, set()).add(index)
        names = sorted(citing_seeds, key=lambda name: (-len(citing_seeds[name]), name))
        if len(names) > MAX_REFERENCED_WORKS:
            self.unresolved = len(names) - MAX_REFERENCED_WORKS
            names = names[:MAX_REFERENCED_WORKS]
        returned = 0
        found: list[Candidate] = []
        try:
            for start in range(0, len(names), BATCH_SIZE):
                batch = names[start : start + BATCH_SIZE]
                url = _works_url(WORK_FIELDS, BATCH_SIZE, "openalex:" + "|".join(batch))
                for work in _works(self.ask(url)):
                    if work.openalex in citing_seeds:
                        returned += 1
                        found.append(_candidate(work, citing_seeds[work.openalex]))
        finally:
            self.unresolved += len(names) - returned
            self.cited = sorted(merge_versions(found), key=_cited_rank)

    def fetch_citing(self, since: date | None, terms: str | None) -> None:
        top = self.cited[:TOP_CITED_FOR_CITING]
        if not top:
            return
        years = [
            seed.work.year
            for seed in self.seeds
            if seed.work and seed.work.year and not seed.is_held
        ]
        self.citing_since = since or (date(max(years), 1, 1) if years else None)
        names = [name for candidate in top for name in candidate.openalex]
        filters = ["cites:" + "|".join(names[:BATCH_SIZE])]
        if self.citing_since:
            filters.append(f"from_publication_date:{self.citing_since.isoformat()}")
        if terms:
            filters.append(f"title_and_abstract.search:{terms}")
        url = (
            _works_url(
                WORK_FIELDS + ",referenced_works", MAX_CITING_WORKS, ",".join(filters)
            )
            + "&sort=cited_by_count:desc"
        )
        listed = frozenset().union(
            *(c.keys for c in self.cited),
            *(seed.work.keys for seed in self.seeds if seed.work),
        )
        found = []
        for work in _works(self.ask(url)):
            if work.keys & listed:
                continue
            cites_top = sum(bool(set(c.openalex) & set(work.references)) for c in top)
            found.append(_candidate(work, set(), cites_top))
        self.citing = sorted(merge_versions(found), key=_citing_rank)


def _seed_url(identifier: PaperId) -> str:
    doi = (
        ARXIV_DOI_PREFIX + identifier.base
        if isinstance(identifier, ArxivId)
        else str(identifier)
    )
    fields = WORK_FIELDS + ",referenced_works"
    return f"{OPENALEX_WORK}{urllib.parse.quote(doi, safe='/')}?select={fields}"


def _works_url(fields: str, count: int, filters: str) -> str:
    return (
        OPENALEX_WORKS.format(count=count, fields=fields)
        + "&filter="
        + (urllib.parse.quote(filters, safe=":|,"))
    )


def _seed_work(body: bytes) -> Work:
    try:
        found = json.loads(body)
    except (ValueError, RecursionError) as err:
        raise MalformedAnswerError(f"not JSON: {err}") from err
    work = _work(found) if isinstance(found, dict) else None
    if work is None:
        raise MalformedAnswerError("a seed's record has no OpenAlex id")
    return work


def _works(body: bytes) -> list[Work]:
    return [work for item in json_items(body, "results") if (work := _work(item))]


def _work(item: dict[str, Any]) -> Work | None:
    """The record as a Work, or None when it has no OpenAlex id."""
    openalex = _openalex_name(item.get("id"))
    if openalex is None:
        return None
    doi, arxiv = doi_or_arxiv(item.get("doi"))
    ids = item.get("ids")
    _, linked_arxiv = doi_or_arxiv(ids.get("arxiv") if isinstance(ids, dict) else None)
    title = item.get("title")
    year = item.get("publication_year")
    cited_by = item.get("cited_by_count")
    references = item.get("referenced_works")
    return Work(
        openalex=openalex,
        doi=doi,
        arxiv=arxiv or linked_arxiv,
        title=clean_text(title) if isinstance(title, str) else "",
        year=year if isinstance(year, int) and not isinstance(year, bool) else None,
        cited_by=cited_by if isinstance(cited_by, int) and cited_by > 0 else 0,
        is_retracted=item.get("is_retracted") is True,
        references=tuple(
            name
            for raw in (references if isinstance(references, list) else ())
            if (name := _openalex_name(raw))
        ),
    )


def _openalex_name(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.startswith(OPENALEX_ID_PREFIX):
        return None
    name = raw.removeprefix(OPENALEX_ID_PREFIX)
    return name if name[:1] == "W" and name[1:].isdigit() else None


def _candidate(work: Work, seeds: set[int], cites_top: int = 0) -> Candidate:
    return Candidate(
        openalex=(work.openalex,),
        doi=work.doi,
        arxiv=work.arxiv,
        title=work.title,
        year=work.year,
        cited_by=work.cited_by,
        is_retracted=work.is_retracted,
        seeds=frozenset(seeds),
        cites_top=cites_top,
    )


def merge_versions(candidates: Iterable[Candidate]) -> list[Candidate]:
    """The candidates with every two that share a key joined into one."""
    groups: dict[int, Candidate] = {}
    owner: dict[str, int] = {}
    for number, candidate in enumerate(candidates):
        joined = sorted({owner[key] for key in candidate.keys if key in owner})
        index = joined[0] if joined else number
        merged = candidate
        for other in reversed(joined):
            merged = groups.pop(other).merged(merged)
        groups[index] = merged
        owner.update(dict.fromkeys(merged.keys, index))
    return [groups[index] for index in sorted(groups)]


def _cited_rank(candidate: Candidate) -> tuple[int, int, str]:
    return (-len(candidate.seeds), -candidate.cited_by, candidate.title.casefold())


def _citing_rank(candidate: Candidate) -> tuple[int, int, str]:
    return (-candidate.cites_top, -candidate.cited_by, candidate.title.casefold())


def _identifiers(candidate: Candidate) -> str:
    names = [f"doi:{candidate.doi}"] if candidate.doi else []
    names += [f"arXiv:{candidate.arxiv}"] if candidate.arxiv else []
    return " ".join(names) or f"OpenAlex:{candidate.openalex[0]}"


def _row(rank: int, count: int, candidate: Candidate, held: frozenset[str]) -> str:
    cells = (
        str(rank),
        str(count),
        str(candidate.cited_by),
        "no year" if candidate.year is None else str(candidate.year),
        _identifiers(candidate),
        trim(candidate.title, MAX_TITLE_CHARACTERS) or "no title",
        "yes" if candidate.keys & held else "",
        "RETRACTED" if candidate.is_retracted else "",
    )
    return "| " + " | ".join(cells) + " |"


def _seed_line(number: int, seed: Seed) -> str:
    role = "held" if seed.is_held else "seed"
    if seed.work is None:
        return f"{number}. {role} {seed.identifier}: not in OpenAlex"
    year = seed.work.year or "no year"
    return (
        f'{number}. {role} {seed.identifier}: "{trim(seed.work.title, 80)}" ({year}), '
        f"{len(seed.work.references)} references in OpenAlex"
    )


def _held_keys(seeds: Sequence[Seed]) -> frozenset[str]:
    return frozenset(
        key
        for seed in seeds
        if seed.is_held
        for key in identifier_keys(seed.identifier)
        | (seed.work.keys if seed.work else frozenset())
    )


def render_report(result: SweepResult, out: Path) -> str:
    """The seed lines, a summary, and the top of each list as a table."""
    held = _held_keys(result.seeds)
    lines = [_seed_line(n, seed) for n, seed in enumerate(result.seeds, start=1)]
    lines.append(
        f"{len(result.cited)} works cited by the seeds; {result.unresolved} "
        f"references OpenAlex did not return. {len(result.citing)} newer works "
        f"citing the top {TOP_CITED_FOR_CITING}. Every candidate: {out}"
    )
    if result.problem:
        lines.append(f"Partial: {result.problem}.")
    header = "| Rank | {} | Cited by | Year | Identifiers | Title | Held | Retracted |"
    lines += ["", "## Cited by the seeds", "", header.format("Seeds"), "|---" * 8 + "|"]
    lines += [
        _row(rank, len(c.seeds), c, held)
        for rank, c in enumerate(result.cited[:PRINTED_CITED_ROWS], start=1)
    ]
    if len(result.cited) > PRINTED_CITED_ROWS:
        lines.append(f"{len(result.cited) - PRINTED_CITED_ROWS} more in {out}.")
    since = result.citing_since.isoformat() if result.citing_since else "any date"
    lines += [
        "",
        f"## Citing the top {TOP_CITED_FOR_CITING}, published from {since}",
        "",
        header.format(f"Cites of top {TOP_CITED_FOR_CITING}"),
        "|---" * 8 + "|",
    ]
    lines += [
        _row(rank, c.cites_top, c, held)
        for rank, c in enumerate(result.citing[:PRINTED_CITING_ROWS], start=1)
    ]
    if len(result.citing) > PRINTED_CITING_ROWS:
        lines.append(f"{len(result.citing) - PRINTED_CITING_ROWS} more in {out}.")
    return "\n".join(lines)


def render_candidates(result: SweepResult) -> str:
    """Every candidate as a JSON line, the cited list first, each in rank order."""
    held = _held_keys(result.seeds)
    lines = []
    for kind, candidates in (("cited", result.cited), ("citing", result.citing)):
        for rank, candidate in enumerate(candidates, start=1):
            record = {
                "list": kind,
                "rank": rank,
                "seeds": len(candidate.seeds),
                "reviews": sum(
                    not result.seeds[index].is_held for index in candidate.seeds
                ),
                "cites_top": candidate.cites_top,
                "cited_by": candidate.cited_by,
                "year": candidate.year,
                "title": candidate.title,
                "doi": candidate.doi,
                "arxiv": candidate.arxiv,
                "openalex": list(candidate.openalex),
                "held": bool(candidate.keys & held),
                "retracted": candidate.is_retracted,
            }
            lines.append(json.dumps(record, ensure_ascii=False))
    return "".join(line + "\n" for line in lines)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Rank a field's papers from the citations of its reviews."
    )
    parser.add_argument("seeds", nargs="*", help="DOIs or arXiv identifiers of reviews")
    parser.add_argument(
        "--out", type=Path, required=True, metavar="PATH", help="JSON lines to write"
    )
    parser.add_argument(
        "--held",
        action="append",
        default=[],
        metavar="ID",
        help="a paper the user holds",
    )
    parser.add_argument(
        "--since", metavar="DATE", help="earliest citing work, YYYY-MM-DD"
    )
    parser.add_argument(
        "--terms", metavar="WORDS", help="words a citing work must hold"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        seeds = parse_seeds(args.seeds, args.held)
        terms = parse_terms(args.terms)
        since = parse_since(args.since)
    except ValueError as err:
        print(f"sweep.py: {err}", file=sys.stderr)
        return 2
    out: Path = args.out
    if not out.parent.is_dir():
        print(f"sweep.py: no folder {out.parent} for the output", file=sys.stderr)
        return 2
    if out.exists():
        print(f"sweep.py: {out} exists; give another name", file=sys.stderr)
        return 2
    # Titles are UTF-8; a Windows console defaults to a legacy code page.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    cache = ResponseCache(RegistryClient(), out.parent / CACHE_NAME)
    try:
        result = sweep(seeds, cache, since=since, terms=terms)
    finally:
        cache.save()
    print(render_report(result, out))
    try:
        with out.open("x", encoding="utf-8") as handle:
            handle.write(render_candidates(result))
    except OSError as err:
        print(f"cannot write {out}: {err}", file=sys.stderr)
        return 3
    return 0 if result.problem is None else 1


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover: entry point; main is tested directly
