import io
import json
import sys
import urllib.parse
from collections.abc import Sequence
from pathlib import Path

import pytest
import sweep
from sweep import main, parse_seeds
from verify import RegistryUnavailableError

REVIEW_A = "10.1000/review-a"
REVIEW_B = "10.1000/review-b"


def record(
    number: int,
    *,
    doi: str | None = None,
    arxiv: str | None = None,
    refs: Sequence[int] = (),
    **fields: object,
) -> dict[str, object]:
    """An OpenAlex work; `fields` replace its other fields by their OpenAlex names."""
    work: dict[str, object] = {
        "id": f"https://openalex.org/W{number}",
        "doi": None if doi is None else f"https://doi.org/{doi}",
        "ids": {} if arxiv is None else {"arxiv": f"https://arxiv.org/abs/{arxiv}"},
        "title": f"Study number {number} of quantum states",
        "publication_year": 2020,
        "cited_by_count": 10,
        "is_retracted": False,
        "referenced_works": [f"https://openalex.org/W{ref}" for ref in refs],
    }
    return work | fields


class FakeOpenAlex:
    """Answers seed lookups, batch lookups and the citing search from records.

    `fail` maps a kind of request ("seed", "batch" or "cites") to the number
    of such requests answered before the next one gives up on HTTP 429, and
    `body` maps a kind to the body every such request gets.
    """

    def __init__(
        self,
        seeds: dict[str, dict[str, object]],
        works: Sequence[dict[str, object]] = (),
        citing: Sequence[dict[str, object]] = (),
        *,
        fail: dict[str, int] | None = None,
        body: dict[str, bytes] | None = None,
    ) -> None:
        self.seeds = seeds
        self.works = {str(work["id"]).rsplit("/", 1)[1]: work for work in works}
        self.citing = list(citing)
        self.fail = fail or {}
        self.body = body or {}
        self.requested: list[str] = []

    def __call__(self, url: str) -> bytes | None:
        self.requested.append(url)
        kind = self.kind(url)
        answered = sum(self.kind(earlier) == kind for earlier in self.requested) - 1
        if kind in self.fail and answered >= self.fail[kind]:
            raise RegistryUnavailableError("api.openalex.org: HTTP 429")
        if kind in self.body:
            return self.body[kind]
        if kind == "seed":
            doi = urllib.parse.unquote(url.split("/works/doi:")[1].split("?")[0])
            seed = self.seeds.get(doi)
            return None if seed is None else json.dumps(seed).encode()
        if kind == "batch":
            names = self.filters(url)["openalex"].split("|")
            assert len(names) <= sweep.BATCH_SIZE
            return results(*(self.works[name] for name in names if name in self.works))
        return results(*self.citing)

    @staticmethod
    def kind(url: str) -> str:
        if "/works/doi:" in url:
            return "seed"
        return "batch" if "filter=openalex:" in url else "cites"

    @staticmethod
    def filters(url: str) -> dict[str, str]:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        pairs = (part.split(":", 1) for part in query["filter"][0].split(","))
        return dict(pairs)


def results(*works: dict[str, object]) -> bytes:
    return json.dumps({"meta": {"count": len(works)}, "results": list(works)}).encode()


def two_reviews(
    refs_a: Sequence[int], refs_b: Sequence[int]
) -> dict[str, dict[str, object]]:
    return {
        REVIEW_A: record(
            900, doi=REVIEW_A, title="Review A", publication_year=2024, refs=refs_a
        ),
        REVIEW_B: record(
            901, doi=REVIEW_B, title="Review B", publication_year=2024, refs=refs_b
        ),
    }


def run_main(
    monkeypatch: pytest.MonkeyPatch,
    registry: FakeOpenAlex,
    out: Path,
    *args: str,
    seeds: Sequence[str] = (REVIEW_A, REVIEW_B),
) -> int:
    monkeypatch.setattr(sweep, "RegistryClient", lambda: registry)
    return main([*seeds, "--out", str(out), *args])


def listed(out: Path, kind: str = "cited") -> list[dict[str, object]]:
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    return [row for row in rows if row["list"] == kind]


def test_ranks_works_by_the_number_of_seeds_citing_them_then_citations(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    works = [
        record(1, cited_by_count=500),
        record(2, cited_by_count=5),
        record(3, cited_by_count=50),
    ]
    registry = FakeOpenAlex(two_reviews([1, 2, 3], [2, 3]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert [(row["openalex"], row["seeds"]) for row in listed(out)] == [
        (["W3"], 2),
        (["W2"], 2),
        (["W1"], 1),
    ]


def test_lists_a_preprint_and_its_published_version_once_under_both(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    title = "Solving the quantum many-body problem with neural networks"
    works = [
        record(1, doi="10.48550/arxiv.1606.02318", title=title, publication_year=2016),
        record(
            2, doi="10.1126/science.aag2302", title=title.upper(), publication_year=2017
        ),
        record(3, doi="10.1103/prx.7.021021", publication_year=2017),
        record(4, arxiv="1701.04844", doi="10.48550/arxiv.1701.04844"),
    ]
    registry = FakeOpenAlex(two_reviews([1, 3], [2, 4]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    rows = listed(out)
    assert len(rows) == 3
    joined = next(row for row in rows if row["doi"] == "10.1126/science.aag2302")
    assert joined["arxiv"] == "1606.02318"
    assert joined["openalex"] == ["W1", "W2"]
    assert joined["seeds"] == 2
    assert joined["year"] == 2016


def test_joins_a_preprint_through_the_arxiv_link_of_its_published_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    works = [
        record(1, doi="10.48550/arxiv.1701.04844", title="Entanglement in states"),
        record(2, doi="10.1103/prx.7.021021", arxiv="1701.04844v2", title="Other"),
    ]
    registry = FakeOpenAlex(two_reviews([1], [2]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    rows = listed(out)
    assert [(row["doi"], row["arxiv"], row["seeds"]) for row in rows] == [
        ("10.1103/prx.7.021021", "1701.04844", 2)
    ]


def test_joins_two_listed_works_that_a_later_version_connects(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    works = [
        record(1, doi="10.1000/journal", title="First title words here"),
        record(2, arxiv="2001.00001", title="Second title words here"),
        record(3, doi="10.1000/journal", arxiv="2001.00001", title="Third"),
        record(4),
    ]
    registry = FakeOpenAlex(two_reviews([1, 2, 4], [3]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    rows = listed(out)
    assert [row["openalex"] for row in rows] == [["W1", "W2", "W3"], ["W4"]]


def test_keeps_works_apart_whose_short_titles_match(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    works = [record(1, title="Quantum chaos"), record(2, title="Quantum chaos")]
    registry = FakeOpenAlex(two_reviews([1], [2]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert len(listed(out)) == 2


def test_adds_newer_works_citing_the_top_ten_ranked_by_how_many_they_cite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cited = [record(n, cited_by_count=100 - n) for n in range(1, 13)]
    citing = [
        record(20, cited_by_count=900, refs=[1]),
        record(21, cited_by_count=3, refs=[1, 2, 3]),
        record(22, cited_by_count=50, refs=[2, 11]),
        record(5, refs=[1, 2, 3, 4]),
        record(901, refs=[1, 2]),
    ]
    registry = FakeOpenAlex(two_reviews(range(1, 13), []), cited, citing)
    out = tmp_path / "sweep.jsonl"

    code = run_main(monkeypatch, registry, out, "--terms", "neural quantum states")

    assert code == 0
    filters = FakeOpenAlex.filters(registry.requested[-1])
    assert filters["cites"].split("|") == [f"W{n}" for n in range(1, 11)]
    assert filters["from_publication_date"] == "2024-01-01"
    assert filters["title_and_abstract.search"] == "neural quantum states"
    rows = listed(out, "citing")
    assert [(row["openalex"], row["cites_top"]) for row in rows] == [
        (["W21"], 3),
        (["W20"], 1),
        (["W22"], 1),
    ]


@pytest.mark.parametrize(
    ("since", "start"), [("2019", "2019-01-01"), ("2023-06-30", "2023-06-30")]
)
def test_since_replaces_the_newest_seed_year_and_no_terms_means_no_search(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, since: str, start: str
) -> None:
    registry = FakeOpenAlex(two_reviews([1], [1]), [record(1)])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, "--since", since) == 0

    filters = FakeOpenAlex.filters(registry.requested[-1])
    assert filters["from_publication_date"] == start
    assert "title_and_abstract.search" not in filters


def test_sets_no_date_when_no_seed_has_a_year(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeds = {REVIEW_A: record(900, doi=REVIEW_A, publication_year=None, refs=[1])}
    registry = FakeOpenAlex(seeds, [record(1)])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, seeds=[REVIEW_A]) == 0

    assert "from_publication_date" not in FakeOpenAlex.filters(registry.requested[-1])
    assert "published from any date" in capsys.readouterr().out


def test_makes_no_citing_request_when_the_seeds_cite_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    registry = FakeOpenAlex(two_reviews([], []))
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert [FakeOpenAlex.kind(url) for url in registry.requested] == ["seed", "seed"]
    assert out.read_text(encoding="utf-8") == ""


def test_flags_a_retracted_work_in_the_table_and_the_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry = FakeOpenAlex(
        two_reviews([1, 2], []), [record(1, is_retracted=True), record(2)]
    )
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert [row["retracted"] for row in listed(out)] == [True, False]
    table = [
        line for line in capsys.readouterr().out.splitlines() if "OpenAlex:W" in line
    ]
    assert table[0].endswith("| RETRACTED |")
    assert table[1].endswith("|  |")


def test_a_held_paper_is_a_seed_and_is_marked_wherever_it_is_listed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeds = two_reviews([1, 2, 3], [])
    seeds["10.1000/mine"] = record(3, doi="10.1000/mine", refs=[2])
    works = [record(1, arxiv="2101.00001"), record(2), record(3, doi="10.1000/mine")]
    registry = FakeOpenAlex(seeds, works)
    out = tmp_path / "sweep.jsonl"

    code = run_main(
        monkeypatch, registry, out, "--held", "10.1000/mine", "--held", "2101.00001"
    )

    assert code == 0
    assert [(row["openalex"], row["seeds"], row["held"]) for row in listed(out)] == [
        (["W2"], 2, False),
        (["W1"], 1, True),
        (["W3"], 1, True),
    ]
    report = capsys.readouterr().out
    assert "3. held 10.1000/mine:" in report
    assert "4. held 2101.00001: not in OpenAlex" in report


def test_names_a_seed_not_in_openalex_and_sweeps_the_others(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeds = two_reviews([1], [])
    del seeds[REVIEW_B]
    registry = FakeOpenAlex(seeds, [record(1)])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    report = capsys.readouterr().out
    assert f"2. seed {REVIEW_B}: not in OpenAlex" in report
    assert f'1. seed {REVIEW_A}: "Review A" (2024), 1 references in OpenAlex' in report
    assert len(listed(out)) == 1


def test_looks_up_an_arxiv_seed_by_its_arxiv_doi(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seeds = {"10.48550/arxiv.2402.09402": record(900, refs=[1])}
    registry = FakeOpenAlex(seeds, [record(1)])
    out = tmp_path / "sweep.jsonl"

    code = run_main(monkeypatch, registry, out, seeds=["arXiv:2402.09402v2"])

    assert code == 0
    assert len(listed(out)) == 1


def test_exits_1_when_no_seed_is_in_openalex(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry = FakeOpenAlex({})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 1

    assert "Partial: no seed is in OpenAlex." in capsys.readouterr().out
    assert len(registry.requested) == 2


def test_keeps_the_batches_answered_before_openalex_gave_up(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    works = [record(n) for n in range(1, 81)]
    registry = FakeOpenAlex(two_reviews(range(1, 81), []), works, fail={"batch": 1})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 1

    report = capsys.readouterr().out
    assert "Partial: api.openalex.org: HTTP 429." in report
    assert (
        "50 works cited by the seeds; 30 references OpenAlex did not return" in report
    )
    assert len(listed(out)) == 50
    assert "cites" not in {FakeOpenAlex.kind(url) for url in registry.requested}


def test_keeps_the_cited_list_when_the_citing_request_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)], fail={"cites": 0})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 1

    assert len(listed(out)) == 1


def test_stops_on_a_seed_lookup_that_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)], fail={"seed": 1})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 1

    report = capsys.readouterr().out
    assert "Partial: api.openalex.org: HTTP 429." in report
    assert f"2. seed {REVIEW_B}: not in OpenAlex" in report


@pytest.mark.parametrize(
    "answer",
    [
        ("seed", b"<html>", "not JSON"),
        (
            "seed",
            b'{"id": "https://openalex.org/A1"}',
            "a seed's record has no OpenAlex id",
        ),
        ("seed", b"[]", "a seed's record has no OpenAlex id"),
        ("batch", b'{"results": "none"}', "no list of results"),
        ("cites", b"{}", "no list of results"),
    ],
)
def test_exits_1_on_a_malformed_answer(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    answer: tuple[str, bytes, str],
) -> None:
    kind, body, problem = answer
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)], body={kind: body})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 1

    assert f"Partial: {problem}" in capsys.readouterr().out


def test_skips_records_without_an_openalex_id_and_reads_junk_fields_as_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    junk = record(2, publication_year=True, cited_by_count=-4, title=None)
    junk.update(title=7, ids="none", doi="not an identifier")
    junk["referenced_works"] = "W1"
    no_id = record(3)
    no_id["id"] = "https://openalex.org/authors/A3"
    seed = record(900, doi=REVIEW_A, refs=[1, 2, 3])
    seed["referenced_works"] = [*seed["referenced_works"], 5, "https://openalex.org/Wx"]  # type: ignore[misc]
    registry = FakeOpenAlex({REVIEW_A: seed}, [record(1), junk, no_id])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, seeds=[REVIEW_A]) == 0

    rows = listed(out)
    junk_row = next(row for row in rows if row["openalex"] == ["W2"])
    assert (junk_row["year"], junk_row["cited_by"], junk_row["title"]) == (None, 0, "")
    assert junk_row["doi"] is None
    assert len(rows) == 2


def test_fetches_a_seed_citing_over_a_thousand_works_in_batches_of_fifty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    works = [record(n) for n in range(1, 1201)]
    registry = FakeOpenAlex(two_reviews(range(1, 1201), []), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    batches = [url for url in registry.requested if FakeOpenAlex.kind(url) == "batch"]
    assert len(batches) == 24
    assert len(listed(out)) == 1200


def test_counts_references_openalex_does_not_return_and_those_over_the_limit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sweep, "MAX_REFERENCED_WORKS", 3)
    works = [record(n) for n in (1, 2, 4, 5)]
    registry = FakeOpenAlex(two_reviews([1, 2, 3, 4, 5], [3, 4]), works)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert [row["openalex"] for row in listed(out)] == [["W4"], ["W1"]]
    assert "3 references OpenAlex did not return" in capsys.readouterr().out


def test_starts_no_request_after_the_run_time_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clock = iter([0.0, 0.0, sweep.MAX_RUN_SECONDS + 1])
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)])
    seeds = parse_seeds([REVIEW_A, REVIEW_B], [])

    result = sweep.sweep(seeds, registry, now=lambda: next(clock))

    assert result.problem == f"run time limit of {sweep.MAX_RUN_SECONDS:.0f} s reached"
    assert len(registry.requested) == 1
    assert result.seeds[0].work is not None


def test_prints_the_top_of_each_list_and_writes_every_candidate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    works = [record(n, cited_by_count=1000 - n) for n in range(1, 71)]
    citing = [record(n, refs=[1]) for n in range(100, 125)]
    registry = FakeOpenAlex(two_reviews(range(1, 71), []), works, citing)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    report = capsys.readouterr().out
    assert "| 60 | 1 | 940 | 2020 | OpenAlex:W60 | Study number 60 of" in report
    assert "| 61 |" not in report.split("## Citing")[0]
    assert f"10 more in {out}." in report
    assert f"5 more in {out}." in report
    assert len(listed(out)) == 70
    assert len(listed(out, "citing")) == 25


def test_a_rerun_answers_from_the_cache_beside_the_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)])
    assert run_main(monkeypatch, registry, tmp_path / "first.jsonl") == 0
    asked = len(registry.requested)

    assert run_main(monkeypatch, registry, tmp_path / "second.jsonl") == 0

    assert len(registry.requested) == asked
    assert (tmp_path / "sources.cache.json").exists()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["not-an-id"],
        [REVIEW_A, REVIEW_A.upper()],
        ["2402.09402", "arXiv:2402.09402v3"],
        [REVIEW_A, "--held", REVIEW_A],
        [f"10.1000/{n}" for n in range(21)],
        [REVIEW_A, "--since", "last year"],
        [REVIEW_A, "--terms", "neural, quantum"],
        [REVIEW_A, "--terms", " "],
        [REVIEW_A, "--terms", "one two three four five six seven eight nine"],
    ],
)
def test_exits_2_on_invalid_arguments_before_any_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, args: list[str]
) -> None:
    registry = FakeOpenAlex({})
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, *args, seeds=()) == 2

    assert registry.requested == []
    assert not out.exists()


def test_exits_2_when_the_output_name_is_taken(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "sweep.jsonl"
    out.write_text("kept\n", encoding="utf-8")
    registry = FakeOpenAlex({})

    assert run_main(monkeypatch, registry, out) == 2

    assert registry.requested == []
    assert out.read_text(encoding="utf-8") == "kept\n"
    assert "exists" in capsys.readouterr().err


def test_exits_2_when_the_output_folder_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    registry = FakeOpenAlex({})

    assert run_main(monkeypatch, registry, tmp_path / "no" / "sweep.jsonl") == 2

    assert registry.requested == []


def test_exits_3_when_the_output_cannot_be_written(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "sweep.jsonl"
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)])
    real_open = Path.open

    def refuse_output(path: Path, *args: object, **kwargs: object) -> object:
        if path == out:
            raise PermissionError(f"denied: {path}")
        return real_open(path, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(Path, "open", refuse_output)

    assert run_main(monkeypatch, registry, out) == 3

    assert "cannot write" in capsys.readouterr().err


def test_ignores_a_work_openalex_returns_that_was_not_asked_for(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = {"batch": results(record(1), record(77))}
    registry = FakeOpenAlex(two_reviews([1], []), [record(1)], body=body)
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out) == 0

    assert [row["openalex"] for row in listed(out)] == [["W1"]]
    assert "0 references OpenAlex did not return" in capsys.readouterr().out


def test_writes_utf8_whatever_the_console_code_page(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    console = io.BytesIO()
    stdout = io.TextIOWrapper(console, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stdout)
    registry = FakeOpenAlex(two_reviews([1], []), [record(1, title="Spin ψ states")])

    assert run_main(monkeypatch, registry, tmp_path / "sweep.jsonl") == 0
    stdout.flush()
    assert "Spin ψ states" in console.getvalue().decode("utf-8")


def test_prints_to_a_console_that_is_not_a_byte_stream(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stdout = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stdout)
    registry = FakeOpenAlex(two_reviews([1], []), [record(1, title="Spin ψ states")])

    assert run_main(monkeypatch, registry, tmp_path / "sweep.jsonl") == 0
    assert "Spin ψ states" in stdout.getvalue()


def test_a_held_paper_does_not_move_the_default_start_date(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seeds = two_reviews([1], [1])
    seeds["10.1000/mine"] = record(
        3, doi="10.1000/mine", publication_year=2026, refs=[1]
    )
    registry = FakeOpenAlex(seeds, [record(1)])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, "--held", "10.1000/mine") == 0

    filters = FakeOpenAlex.filters(registry.requested[-1])
    assert filters["from_publication_date"] == "2024-01-01"


def test_counts_the_reviews_citing_each_work_apart_from_held_papers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seeds = two_reviews([1, 2], [1, 2])
    seeds["10.1000/mine"] = record(3, doi="10.1000/mine", refs=[2])
    registry = FakeOpenAlex(seeds, [record(1), record(2)])
    out = tmp_path / "sweep.jsonl"

    assert run_main(monkeypatch, registry, out, "--held", "10.1000/mine") == 0

    assert [(row["openalex"], row["seeds"], row["reviews"]) for row in listed(out)] == [
        (["W2"], 3, 2),
        (["W1"], 2, 2),
    ]
