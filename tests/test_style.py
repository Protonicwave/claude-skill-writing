import json
from pathlib import Path

import pytest
from check import Format, Style, text_style
from style import (
    Draft,
    Text,
    bawe_lines,
    body_paragraphs,
    build_ranges,
    compare,
    drafts,
    exemplar_report,
    genre_families,
    main,
    quoted_passages,
    read_lay,
    register_texts,
    section_report,
    sections,
)

# Plain sentences of differing lengths, written for these tests.
SENTENCES = (
    "The beam was aligned with the slit before each run.",
    "We then measured the current.",
    "At every voltage the meter was read three times and the mean of the three"
    " readings was taken as the value for that point.",
    "It drifted.",
    "The drift was small compared with the step between points, so it was ignored.",
)


def prose(sentences: int = 30) -> str:
    return " ".join(SENTENCES[i % len(SENTENCES)] for i in range(sentences))


def bawe_xml(
    genre: str = "Methodology recount",
    discipline: str = "Physics",
    group: str = "PS",
    language: str = "English",
    body: str | None = None,
) -> str:
    if body is None:
        body = f"<div1><head>Method</head><p><s>{prose()}</s></p></div1>"
    return (
        "<TEI.2><teiHeader><sourceDesc>"
        f'<p n="genre family">{genre}</p><p n="discipline">{discipline}</p>'
        f'<p n="disciplinary group">{group}</p><p n="first language">{language}</p>'
        f"</sourceDesc></teiHeader><text><body>{body}</body></text></TEI.2>"
    )


def write_bawe(root: Path, texts: list[str]) -> Path:
    corpus = root / "CORPUS_UTF-8"
    corpus.mkdir(parents=True)
    for number, xml in enumerate(texts):
        (corpus / f"{number:04d}a.xml").write_text(xml, encoding="utf-8")
    return root


def score(function_words: float, spread: float) -> Style:
    return Style(words=200, sentences=10, function_words=function_words, spread=spread)


def text(genres: set[str], discipline: str = "Physics", group: str = "PS") -> Text:
    return Text(discipline, group, frozenset(genres), score(45.0, 0.5))


RANGES = {
    "report": {"function_words": [43.0, 45.0, 47.0], "spread": [0.4, 0.5, 0.6]},
    "explainer": {"function_words": [41.0, 44.0, 46.0], "spread": [0.3, 0.35, 0.4]},
}


def test_bawe_lines_keep_prose_and_drop_tables_figures_notes_and_quotes() -> None:
    xml = (
        '<head rend="bold">1. Method</head>'
        '<p n="p1"><s>The <hi rend="italic">gain</hi> was &amp; set.</s></p>'
        "<table><head>Source</head><row><cell>9</cell></row></table>"
        '<figure id="f1"><head>Figure 1</head></figure><figure id="f2"/>'
        "<note>A footnote.</note><quote>Another writer.</quote>"
        "<list><item>First step</item></list>"
        '<p rend="bulleted">A bulleted line</p><p n="p2"/>'
    )
    found = [(line.kind, line.text) for line in bawe_lines(xml) if line.text]
    assert found == [
        ("heading", "1. Method"),
        ("text", "The gain was & set."),
        ("item", "First step"),
        ("item", "A bulleted line"),
    ]


def test_body_paragraphs_leave_out_headings() -> None:
    paragraphs = body_paragraphs("<head>Results</head><p>It rose.</p>")
    assert [p.text for p in paragraphs] == ["It rose."]


def test_genre_families_split_combined_genres() -> None:
    assert genre_families("Critique + essay+ ") == {"Critique", "Essay"}


def test_register_texts_keep_physics_and_computing_when_there_are_enough() -> None:
    texts = [text({"Essay"})] * 30 + [text({"Essay"}, "Chemistry")]
    chosen, scope = register_texts(texts, frozenset({"Essay", "Critique"}))
    assert len(chosen) == 30
    assert scope == "physics and computer science"


def test_register_texts_widen_to_the_group_and_skip_other_genres() -> None:
    texts = [
        text({"Essay"}),
        text({"Essay"}, "Chemistry"),
        text({"Essay"}, "Sociology", "SS"),
        text({"Essay", "Proposal"}),
        text(set()),
    ]
    chosen, scope = register_texts(texts, frozenset({"Essay"}))
    assert len(chosen) == 2
    assert scope == "physical sciences group"


def test_build_ranges_adds_lay_summaries_to_the_explainer_only() -> None:
    texts = (
        [text({"Methodology recount"})] * 30
        + [text({"Essay"})] * 30
        + [text({"Explanation"})] * 10
    )
    lay = [("eLife", score(40.0, 0.3))] * 15 + [("PLOS", score(42.0, 0.3))] * 5
    ranges = build_ranges(texts, lay)["registers"]
    assert isinstance(ranges, dict)
    assert ranges["explainer"]["texts"] == 30
    assert ranges["explainer"]["sources"][1:] == [
        "PLOS lay summaries (5 texts)",
        "eLife lay summaries (15 texts)",
    ]
    assert ranges["report"]["function_words"] == [45.0, 45.0, 45.0]
    assert len(ranges["report"]["sources"]) == 1


def test_build_ranges_refuses_a_register_with_too_few_texts() -> None:
    with pytest.raises(ValueError, match="report: 29 texts"):
        build_ranges([text({"Methodology recount"})] * 29, [])


def test_read_lay_skips_blank_lines_and_short_summaries(tmp_path: Path) -> None:
    path = tmp_path / "lay.jsonl"
    records = [
        {"source": "eLife", "text": prose()},
        {"source": "PLOS", "text": "Short."},
    ]
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n\n", "utf-8")
    found = read_lay(path)
    assert [source for source, _ in found] == ["eLife"]


def write_draft(
    root: Path, case: str, arm: str, body: str, model: str = "opus"
) -> None:
    outputs = root / model / case / arm / "outputs"
    outputs.mkdir(parents=True)
    (outputs / "deliverable.md").write_text(body, encoding="utf-8")


def test_drafts_take_every_run_of_the_arm_and_read_latex_as_latex(
    tmp_path: Path,
) -> None:
    write_draft(tmp_path, "data-gap", "with_skill", prose())
    write_draft(tmp_path, "data-gap", "with_skill-2", "Too short.")
    write_draft(tmp_path, "data-gap", "without_skill", prose())
    write_draft(tmp_path, "data-gap", "with_skill", prose(), model="sonnet")
    cited = prose().replace("current.", "current~\\cite{Hertz1887}.")
    write_draft(tmp_path, "novelty-claim", "with_skill-3", cited)
    found = drafts([tmp_path], "opus", "with_skill")
    assert [(d.case, d.style is None) for d in found] == [
        ("data-gap", False),
        ("data-gap", True),
        ("novelty-claim", False),
    ]
    plain = found[0].style
    latex = found[2].style
    assert plain is not None
    assert latex is not None
    assert latex.words == plain.words


def draft(case: str, function_words: float, spread: float) -> Draft:
    return Draft(case, Path(case), score(function_words, spread))


def test_compare_passes_when_every_median_meets_its_budget() -> None:
    found = [
        draft("data-gap", 44.0, 0.5),
        draft("novelty-claim", 46.0, 0.45),
        draft("lay-summary-limit", 42.0, 0.3),
        draft("cover-letter", 10.0, 0.1),
        draft("muon-g2", 10.0, 0.1),
        Draft("data-gap", Path("short"), None),
    ]
    lines, passed = compare(found, RANGES, by_case=False)
    assert passed
    assert lines[0] == "6 drafts, 1 under the minimum length, not scored"
    assert "application: 1 drafts, silent" in lines
    assert "research: 1 drafts, silent" in lines
    assert (
        "report: 2 drafts, function words, % median 45"
        " (budget at least 43, human median 45) ok"
    ) in lines


def test_compare_fails_below_an_injected_budget_and_lists_cases() -> None:
    found = [draft("data-gap", 44.0, 0.5), draft("data-gap", 40.0, 0.3)]
    budget = {
        "report": {"function_words": [43.0, 45.0, 47.0], "spread": [0.5, 0.5, 0.6]}
    }
    lines, passed = compare(found, budget, by_case=True)
    assert not passed
    assert any(line.endswith("BELOW") and "sentence spread" in line for line in lines)
    assert lines[-1] == "  data-gap: 2 drafts, function words 42.0%, spread 0.40"


def test_sections_name_one_job_per_division() -> None:
    xml = (
        "<div1><p>No heading here.</p></div1>"
        "<div1><head>Results and discussion</head><p>Both.</p></div1>"
        "<div1><head>2. Experimental method</head><p>It was set up.</p></div1>"
    )
    found = [(job, [p.text for p in body]) for job, body in sections(xml)]
    assert found == [("method", ["It was set up."])]


def test_section_report_compares_only_cases_with_drafts_and_a_human_pool() -> None:
    human = {"method": [score(44.0, 0.4), score(46.0, 0.5)], "results": [score(1, 1)]}
    found = [draft("rubric-methods", 40.0, 0.3), draft("data-gap", 40.0, 0.3)]
    lines = section_report(human, found)
    assert (
        "rubric-methods (method): 1 drafts, 2 human sections; function words 40.0%"
        " against human 45.0 (44.5 to 45.5); spread 0.30 against human 0.45"
        " (0.42 to 0.47)"
    ) in lines
    assert "data-gap (results): 1 drafts, 1 human sections, not compared" in lines
    assert (
        "book-citation (background): 0 drafts, 0 human sections, not compared" in lines
    )


def test_quoted_passages_group_consecutive_quote_lines() -> None:
    text = "# Heading\n\n> One line\n> and the next.\n\nComment.\n\n>Second.\n"
    assert quoted_passages(text) == ["One line and the next.", "Second."]


def test_exemplar_report_counts_passages_at_or_above_each_floor() -> None:
    text = "> It is the one that was there.\n\n> Quantum chromodynamics lattice.\n"
    lines = exemplar_report(text, RANGES)
    assert lines[0].startswith("2 passages, pooled: function words")
    assert lines[1] == "explainer: 1 of 2 at or above 41%"
    assert exemplar_report("No quotations.", RANGES) == ["no quoted passages"]


def test_text_style_of_a_fixture_is_stable() -> None:
    found = text_style(prose(), Format.PLAIN)
    assert found is not None
    assert found.sentences == 30


def bawe_corpus(tmp_path: Path) -> Path:
    texts = (
        [bawe_xml()] * 30
        + [bawe_xml("Essay")] * 30
        + [bawe_xml("Explanation")] * 30
        + [bawe_xml(language="Chinese unspecified")]
        + ['<TEI.2><p n="first language">English</p></TEI.2>']
        + [bawe_xml("Essay", "Sociology", "SS")]
        + [bawe_xml(body="<div1><head>Method</head><p>Too short.</p></div1>")]
    )
    return write_bawe(tmp_path / "bawe", texts)


def test_main_ranges_writes_derived_figures_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lay = tmp_path / "lay.jsonl"
    lay.write_text(json.dumps({"source": "eLife", "text": prose()}) + "\n", "utf-8")
    out = tmp_path / "ranges.json"
    root = bawe_corpus(tmp_path)
    assert main(["ranges", str(root), "--out", str(out), "--lay", str(lay)]) == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["registers"]["explainer"]["texts"] == 31
    assert written["registers"]["report"]["texts"] == 30
    assert "message" in written["silent"]
    assert "The beam was aligned" not in out.read_text(encoding="utf-8")
    assert "report:" in capsys.readouterr().out
    assert main(["ranges", str(root), "--out", str(out)]) == 0


def test_main_compare_exits_one_below_budget_and_zero_at_it(tmp_path: Path) -> None:
    ranges = tmp_path / "ranges.json"
    workspace = tmp_path / "iteration"
    write_draft(workspace, "data-gap", "with_skill", prose())
    found = text_style(prose(), Format.MARKDOWN)
    assert found is not None
    for margin, expected in ((0.01, 1), (-0.01, 0)):
        floor = {
            "function_words": [found.function_words + margin] * 3,
            "spread": [0.0] * 3,
        }
        ranges.write_text(json.dumps({"registers": {"report": floor}}), "utf-8")
        args = ["compare", str(workspace), "--ranges", str(ranges), "--by-case"]
        assert main(args) == expected


def test_main_reports_missing_inputs_with_exit_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ranges = tmp_path / "missing.json"
    assert main(["compare", str(tmp_path), "--ranges", str(ranges)]) == 2
    assert "no with_skill drafts for opus" in capsys.readouterr().err
    write_draft(tmp_path, "data-gap", "with_skill", prose())
    assert main(["compare", str(tmp_path), "--ranges", str(ranges)]) == 2
    assert "style.py:" in capsys.readouterr().err
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["ranges", str(empty), "--out", str(tmp_path / "r.json")]) == 2


def test_main_sections_and_exemplars_print_their_reports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = bawe_corpus(tmp_path)
    workspace = tmp_path / "iteration"
    write_draft(workspace, "rubric-methods", "with_skill", prose())
    assert main(["sections", str(root), str(workspace), "--min-words", "60"]) == 0
    assert "rubric-methods (method): 1 drafts, 90 human sections;" in (
        capsys.readouterr().out
    )
    ranges = tmp_path / "ranges.json"
    ranges.write_text(json.dumps({"registers": RANGES}), "utf-8")
    exemplars = tmp_path / "exemplars.md"
    exemplars.write_text(f"> {prose(3)}\n", "utf-8")
    assert main(["exemplars", str(exemplars), "--ranges", str(ranges)]) == 0
    assert "1 passages, pooled" in capsys.readouterr().out
