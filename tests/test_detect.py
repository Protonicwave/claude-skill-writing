import math
from pathlib import Path

import pytest
from check import Format
from detect import (
    TokenStatistics,
    criterion,
    flagged,
    human_sets,
    main,
    report,
    running_prose,
    threshold,
)
from style import Draft

SENTENCE = "The beam was aligned with the slit before each run of the experiment. "


def fake_scorer(text: str) -> list[TokenStatistics]:
    """A score that rises with the number of times 'machine' appears."""
    bias = float(text.count("machine"))
    return [(bias, 0.0, 1.0)] * 4


def bawe_text(
    number: int, genre: str = "Methodology recount", group: str = "PS"
) -> str:
    body = f"<div1><head>Method</head><p>{SENTENCE * 15} Text {number}.</p></div1>"
    return (
        f'<TEI.2><p n="genre family">{genre}</p><p n="disciplinary group">{group}</p>'
        f'<p n="first language">English</p><text><body>{body}</body></text></TEI.2>'
    )


def write_bawe(root: Path, texts: list[str]) -> Path:
    corpus = root / "CORPUS_UTF-8"
    corpus.mkdir(parents=True)
    for number, xml in enumerate(texts):
        (corpus / f"{number:04d}.xml").write_text(xml, encoding="utf-8")
    return root


def test_criterion_is_the_normalised_sampling_discrepancy() -> None:
    stats = [(-1.0, -2.0, 1.0), (-3.0, -2.0, 3.0)]
    assert criterion(stats) == 0.0
    assert criterion([(-1.0, -3.0, 4.0)]) == pytest.approx(1.0)
    assert criterion([(0.0, -1.0, 2.0)] * 2) == pytest.approx(2 / math.sqrt(4))


def test_threshold_leaves_the_target_share_of_human_scores_above_it() -> None:
    scores = [float(n) for n in range(1, 21)]
    cut = threshold(scores)
    assert cut == 19.0
    assert flagged(scores, cut) == pytest.approx(0.05)
    assert threshold([3.0]) == 3.0


def test_running_prose_reads_a_draft_as_the_style_meter_does() -> None:
    text = (
        f"# Method\n\n{SENTENCE * 15}\n\n- an item\n\nIt fell [DATA NEEDED: why].\n\n"
        "## 5 References\n\nC. Kittel, Solid State Physics."
    )
    prose = running_prose(text, Format.MARKDOWN)
    assert prose == f"{SENTENCE * 15}".strip() + "\n\nIt fell  ."
    assert running_prose("# Method\n\nThe gain rose.", Format.MARKDOWN) is None


def test_human_sets_alternate_report_texts_from_the_physical_sciences(
    tmp_path: Path,
) -> None:
    texts = [bawe_text(n) for n in range(6)]
    texts += [bawe_text(9, genre="Essay"), bawe_text(9, group="SS")]
    texts.append(bawe_text(9).replace(SENTENCE * 15, SENTENCE))
    texts += [
        '<TEI.2><p n="first language">English</p>'
        "<text><body><p>Short.</p></body></text></TEI.2>"
    ]
    calibration, held_out = human_sets(write_bawe(tmp_path, texts), 3)
    assert [t.split()[-1] for t in calibration] == ["0.", "2.", "4."]
    assert [t.split()[-1] for t in held_out] == ["1.", "3.", "5."]
    with pytest.raises(ValueError, match="only 3 held-out texts"):
        human_sets(tmp_path, 4)


def draft(tmp_path: Path, case: str, text: str) -> Draft:
    path = tmp_path / f"{case}-{len(list(tmp_path.iterdir()))}.md"
    path.write_text(text, encoding="utf-8")
    return Draft(case, path, None)


def test_report_flags_drafts_above_the_human_threshold(tmp_path: Path) -> None:
    calibration = [SENTENCE] * 19 + [SENTENCE + "machine"]
    held_out = [SENTENCE] * 9 + [SENTENCE + "machine machine"]
    found = [
        draft(tmp_path, "data-gap", SENTENCE * 15 + "machine machine"),
        draft(tmp_path, "data-gap", SENTENCE * 15),
        draft(tmp_path, "novelty-claim", "Too short."),
    ]
    lines = report(fake_scorer, calibration, held_out, found)
    assert lines[0] == (
        "human calibration: 20 texts, median 0.00, threshold 0.00, flagged 5%"
    )
    assert lines[1] == "human held-out: 10 texts, median 0.00, false-positive rate 10%"
    assert lines[2] == "drafts: 2, median 2.00, flagged 50%"
    assert lines[3] == "  data-gap: 2 drafts, median 2.00, flagged 50%"
    assert report(fake_scorer, calibration, held_out, found[2:])[2:] == []


def write_run(root: Path, case: str, text: str) -> None:
    outputs = root / "opus" / case / "with_skill" / "outputs"
    outputs.mkdir(parents=True)
    (outputs / "deliverable.md").write_text(text, encoding="utf-8")


def test_main_prints_the_report_or_exits_two_on_missing_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_bawe(tmp_path / "bawe", [bawe_text(n) for n in range(4)])
    workspace = tmp_path / "iteration"
    workspace.mkdir()
    args = [str(root), str(workspace), "--per-set", "2"]
    assert main(args, scorer=fake_scorer) == 2
    assert "no with_skill drafts" in capsys.readouterr().err
    write_run(workspace, "data-gap", SENTENCE * 15)
    assert main(args, scorer=fake_scorer) == 0
    out = capsys.readouterr().out
    assert "scoring model EleutherAI/gpt-neo-1.3B" in out
    assert "  data-gap: 1 drafts" in out
    assert main([str(tmp_path / "none"), str(workspace)], scorer=fake_scorer) == 2
    assert "detect.py:" in capsys.readouterr().err
