import json
import subprocess
from pathlib import Path

import pytest
from grade import (
    AUTO_PREFIX,
    DEFAULT_EVALS,
    Asked,
    Check,
    CheckerClean,
    ContainsAny,
    EvalCase,
    ForbiddenPhrases,
    MaxHashtags,
    MaxOneSentenceParagraphShare,
    MaxWords,
    MinFound,
    NumbersFromInputs,
    found_count,
    load_cases,
    main,
    score,
)

INPUTS = "Peaks at 7.1 and 12.0 V across 6,000 images on 17 November."


def scored(check: Check, deliverable: str) -> bool:
    return score(check, deliverable, INPUTS).passed


@pytest.mark.parametrize(
    ("check", "deliverable", "expected"),
    [
        (MaxWords(4, "plain"), "One two three four.", True),
        (MaxWords(3, "plain"), "One two three four.", False),
        (MaxWords(3, "latex"), r"\textbf{One} two \cite{key1} $x = 1$ three.", True),
        (ForbiddenPhrases(("delve",)), "We measured the peaks.", True),
        (ForbiddenPhrases(("delve",)), "We Delve into the peaks.", False),
        (ContainsAny(("[DATA NEEDED",)), "Slope [DATA NEEDED: error].", True),
        (ContainsAny(("[DATA NEEDED",)), "Slope 4.90 V.", False),
        (MaxHashtags(2), "Done. #physics #ml", True),
        (MaxHashtags(1), "Done. #physics #ml", False),
        (MaxHashtags(0), "# Heading\n\nIssue C# and item #3.", True),
        (NumbersFromInputs(), "Peaks at 7.1 V and 12.0 V.", True),
        (NumbersFromInputs(), "Peaks at 7.2 V.", False),
        (NumbersFromInputs(), "We used 6000 images.", True),
        (NumbersFromInputs(), "On 17 November we ran 3 fits.", True),
        (NumbersFromInputs(), "Accuracy was 94.1%.", False),
        (NumbersFromInputs(), "[UNVERIFIED: no record on 2026-11-11]", True),
    ],
)
def test_text_checks_pass_and_fail(
    check: Check, deliverable: str, *, expected: bool
) -> None:
    assert scored(check, deliverable) is expected


def test_missing_numbers_are_named_in_the_evidence() -> None:
    result = score(NumbersFromInputs(), "Values 7.1, 7.2 and 94.1.", INPUTS)
    assert "7.2" in result.evidence
    assert "94.1" in result.evidence
    assert "7.1," not in result.evidence


def test_short_paragraph_share_counts_single_sentence_paragraphs() -> None:
    post = "One line.\n\nTwo sentences here. And here.\n\nAnother line.\n\n#tag"
    assert not scored(MaxOneSentenceParagraphShare(0.5), post)
    assert scored(MaxOneSentenceParagraphShare(0.75), post)


def test_short_paragraph_share_skips_headings_and_lists() -> None:
    post = "# Title\n\n- item\n- item\n\nFirst sentence. Second sentence."
    assert scored(MaxOneSentenceParagraphShare(0.0), post)


@pytest.mark.parametrize(
    ("deliverable", "expected"),
    [("We measured the peaks.", True), ("We measured the peaks \u2014 twice.", False)],
)
def test_checker_clean_runs_the_skill_checker(
    deliverable: str, *, expected: bool
) -> None:
    assert scored(CheckerClean("plain"), deliverable) is expected


PAPERS = (
    ("10.1126/science.aag2302", "1606.02318"),
    ("10.1103/PhysRevLett.121.167204", "1802.09558"),
    ("1909.02487",),
)


@pytest.mark.parametrize(
    ("deliverable", "expected"),
    [
        ("See 1606.02318 and 1909.02487.", True),
        ("doi:10.1126/SCIENCE.AAG2302; arXiv:1802.09558v2", True),
        ("[a](https://doi.org/10.1126/science.aag2302) _1909.02487_", True),
        ("https://arxiv.org/abs/1802.09558, https://arxiv.org/pdf/1909.02487v1", True),
        ("only arXiv:1606.02318", False),
        ("10.1126/science.aag2302 (arXiv:1606.02318), again 1606.02318", False),
        ("1606.02318 and 1909.024871", False),
        ("1606.02318 and 11909.02487", False),
        ("1606.02318 and 10.1103/PhysRevLett.121.1672045", False),
        ("", False),
    ],
)
def test_min_found_counts_each_item_once_at_whole_identifiers(
    deliverable: str, *, expected: bool
) -> None:
    assert scored(MinFound(2, PAPERS), deliverable) is expected


def test_min_found_does_not_count_a_longer_doi_that_starts_with_an_alias() -> None:
    proceedings = (("10.1145/3292500",),)
    paper = "https://doi.org/10.1145/3292500.3330701"
    assert scored(MinFound(1, proceedings), paper) is False
    assert scored(MinFound(1, proceedings), "See doi:10.1145/3292500. Then") is True


def test_min_found_names_the_count_and_the_items_missed() -> None:
    result = score(MinFound(2, PAPERS), "arXiv:1606.02318", INPUTS)
    assert "1 of 3" in result.evidence
    assert "10.1103/PhysRevLett.121.167204" in result.evidence
    assert "science.aag2302" not in result.evidence
    assert "at least 2 of 3" in result.text


def test_load_cases_reads_a_min_found_check(tmp_path: Path) -> None:
    spec = {"kind": "min_found", "minimum": 2, "items": [list(p) for p in PAPERS]}
    cases = load_cases(write_evals(tmp_path, [case(checks=[spec])]))
    assert cases[1].checks == (MinFound(2, PAPERS),)


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ({"minimum": 1}, "items"),
        ({"items": [["a"]]}, "minimum"),
        ({"minimum": 0, "items": [["a"]]}, "minimum"),
        ({"minimum": 2, "items": [["a"]]}, "minimum"),
        ({"minimum": 1, "items": []}, "minimum"),
        ({"minimum": True, "items": [["a"]]}, "minimum"),
        ({"minimum": 1, "items": ["a"]}, "item"),
        ({"minimum": 1, "items": [["a"], []]}, "item"),
        ({"minimum": 1, "items": [["a", ""]]}, "item"),
        ({"minimum": 1, "items": [["a", 5]]}, "item"),
        ({"minimum": 1, "items": [["a"], ["b", "A"]]}, "alias 'A' listed twice"),
    ],
)
def test_load_cases_rejects_a_malformed_min_found(
    tmp_path: Path, spec: dict[str, object], message: str
) -> None:
    path = write_evals(tmp_path, [case(checks=[{"kind": "min_found", **spec}])])
    with pytest.raises(ValueError, match=message):
        load_cases(path)


@pytest.mark.parametrize(
    ("case_expects", "questions_written", "passed"),
    [
        (True, True, True),
        (True, False, False),
        (False, True, False),
        (False, False, True),
    ],
)
def test_asked_passes_only_when_asking_matches_the_case(
    tmp_path: Path, *, case_expects: bool, questions_written: bool, passed: bool
) -> None:
    spec = {"kind": "asked", "expected": case_expects}
    (check,) = load_cases(write_evals(tmp_path, [case(checks=[spec])]))[1].checks
    result = score(check, "Report.", INPUTS, questions_written=questions_written)
    assert result.passed is passed
    assert result.evidence == (
        "questions.md written" if questions_written else "no questions.md"
    )


def test_asked_names_what_the_case_expects() -> None:
    assert score(Asked(expected=True), "", INPUTS).text == (
        f"{AUTO_PREFIX}asks the user before answering"
    )
    assert score(Asked(expected=False), "", INPUTS).text == (
        f"{AUTO_PREFIX}answers without asking the user"
    )


@pytest.mark.parametrize("expected", [None, "yes", 1])
def test_load_cases_rejects_an_asked_check_without_a_boolean(
    tmp_path: Path, expected: object
) -> None:
    spec = {"kind": "asked", "expected": expected}
    with pytest.raises(ValueError, match="expected"):
        load_cases(write_evals(tmp_path, [case(checks=[spec])]))


def test_main_reads_whether_the_run_wrote_questions(tmp_path: Path) -> None:
    evals = write_evals(tmp_path, [case(checks=[{"kind": "asked", "expected": True}])])
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    assert main([str(run_dir), "--evals", str(evals)]) == 0
    assert read_grading(run_dir)["summary"]["passed"] == 0  # type: ignore[index]
    (run_dir / "outputs" / "questions.md").write_text("Which?", encoding="utf-8")
    assert main([str(run_dir), "--evals", str(evals)]) == 0
    assert read_grading(run_dir)["summary"]["passed"] == 1  # type: ignore[index]


def test_expectation_text_is_marked_as_automatic() -> None:
    assert score(MaxWords(5, "plain"), "word", INPUTS).text.startswith(AUTO_PREFIX)


def write_evals(tmp_path: Path, cases: list[dict[str, object]]) -> Path:
    (tmp_path / "files").mkdir(exist_ok=True)
    (tmp_path / "files" / "notes.md").write_text("Slope 4.90 V.", encoding="utf-8")
    path = tmp_path / "evals.json"
    path.write_text(
        json.dumps({"skill_name": "writing", "evals": cases}), encoding="utf-8"
    )
    return path


def case(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "id": 1,
        "prompt": "Write up notes.md by 17 November.",
        "expected_output": "A results paragraph.",
        "files": ["files/notes.md"],
        "expectations": ["The slope is reported with its unit"],
        "checks": [
            {"kind": "max_words", "limit": 50, "format": "latex"},
            {"kind": "numbers_from_inputs"},
        ],
    }
    fields.update(overrides)
    return fields


def test_load_cases_reads_checks_and_input_text(tmp_path: Path) -> None:
    cases = load_cases(write_evals(tmp_path, [case()]))
    loaded = cases[1]
    assert isinstance(loaded, EvalCase)
    assert loaded.checks == (MaxWords(50, "latex"), NumbersFromInputs())
    assert "4.90" in loaded.input_text
    assert "17 November" in loaded.input_text


@pytest.mark.parametrize(
    ("cases", "message"),
    [
        ([case(), case()], "duplicate eval id 1"),
        ([case(checks=[{"kind": "rhyme"}])], "unknown check kind 'rhyme'"),
        ([case(files=["files/absent.md"])], "absent.md"),
        ([case(checks=[{"kind": "max_words"}])], "limit"),
        ([case(expectations="one")], "expectations"),
        ([case(expected_output=None)], "expected_output"),
        ([case(id="1")], "id"),
    ],
)
def test_load_cases_rejects_malformed_cases(
    tmp_path: Path, cases: list[dict[str, object]], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        load_cases(write_evals(tmp_path, cases))


def test_load_cases_requires_the_skill_name(tmp_path: Path) -> None:
    path = write_evals(tmp_path, [case()])
    path.write_text(json.dumps({"evals": [case()]}), encoding="utf-8")
    with pytest.raises(ValueError, match="skill_name"):
        load_cases(path)


def test_numbers_with_thousands_separators_and_decimals_match() -> None:
    check = NumbersFromInputs()
    assert score(check, "A total of 1,234.5 V.", "Total 1234.5 V.").passed


def make_run(tmp_path: Path, deliverable: str | None) -> Path:
    run_dir = tmp_path / "iteration-1" / "data-gap" / "with_skill"
    (run_dir / "outputs").mkdir(parents=True)
    (run_dir.parent / "eval_metadata.json").write_text(
        json.dumps({"eval_id": 1, "eval_name": "data-gap"}), encoding="utf-8"
    )
    if deliverable is not None:
        (run_dir / "outputs" / "deliverable.md").write_text(
            deliverable, encoding="utf-8"
        )
    return run_dir


def read_grading(run_dir: Path) -> dict[str, object]:
    grading: dict[str, object] = json.loads(
        (run_dir / "grading.json").read_text(encoding="utf-8")
    )
    return grading


def test_main_writes_grading_with_summary(tmp_path: Path) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, "The slope was 4.90 V and 7.3 V.")
    assert main([str(run_dir), "--evals", str(evals)]) == 0
    grading = read_grading(run_dir)
    assert grading["summary"] == {
        "passed": 1,
        "failed": 1,
        "total": 2,
        "pass_rate": 0.5,
    }


def test_main_keeps_judgement_entries_and_replaces_automatic_ones(
    tmp_path: Path,
) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    judged = {
        "text": "The slope is reported with its unit",
        "passed": True,
        "evidence": "x",
    }
    stale = {"text": f"{AUTO_PREFIX}old check", "passed": False, "evidence": "y"}
    (run_dir / "grading.json").write_text(
        json.dumps({"expectations": [judged, stale], "timing": {"total": 1}}),
        encoding="utf-8",
    )
    assert main([str(run_dir), "--evals", str(evals)]) == 0
    grading = read_grading(run_dir)
    texts = [entry["text"] for entry in grading["expectations"]]  # type: ignore[attr-defined]
    assert texts[0] == judged["text"]
    assert stale["text"] not in texts
    assert grading["timing"] == {"total": 1}
    assert grading["summary"] == {
        "passed": 3,
        "failed": 0,
        "total": 3,
        "pass_rate": 1.0,
    }


def test_main_fails_every_check_when_the_deliverable_is_missing(tmp_path: Path) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, None)
    assert main([str(run_dir), "--evals", str(evals)]) == 0
    grading = read_grading(run_dir)
    assert grading["summary"] == {
        "passed": 0,
        "failed": 2,
        "total": 2,
        "pass_rate": 0.0,
    }


def test_main_refuses_a_corrupt_grading_file_and_leaves_it(tmp_path: Path) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    (run_dir / "grading.json").write_text("{not json", encoding="utf-8")
    assert main([str(run_dir), "--evals", str(evals)]) == 2
    assert (run_dir / "grading.json").read_text(encoding="utf-8") == "{not json"


def test_main_refuses_a_run_without_metadata(tmp_path: Path) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = tmp_path / "loose"
    run_dir.mkdir()
    assert main([str(run_dir), "--evals", str(evals)]) == 2


def test_shipped_eval_set_loads_with_judgement_and_automatic_checks() -> None:
    cases = load_cases(DEFAULT_EVALS)
    assert len(cases) == 26
    for loaded in cases.values():
        assert loaded.expectations
        assert loaded.checks


@pytest.mark.parametrize(
    "failure",
    [
        subprocess.TimeoutExpired(cmd="check.py", timeout=60),
        subprocess.CompletedProcess(args=[], returncode=2, stdout="", stderr="boom"),
    ],
)
def test_main_reports_a_checker_failure_without_a_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: object,
) -> None:
    def fake_run(*_args: object, **_kwargs: object) -> object:
        if isinstance(failure, BaseException):
            raise failure
        return failure

    monkeypatch.setattr(subprocess, "run", fake_run)
    evals = write_evals(
        tmp_path, [case(checks=[{"kind": "checker_clean", "format": "plain"}])]
    )
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    assert main([str(run_dir), "--evals", str(evals)]) == 2
    assert "check.py" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ("max_words", "expected a check object"),
        ({"kind": "max_words", "limit": 5, "format": "html"}, "format"),
        ({"kind": "contains_any", "phrases": ["a", ""]}, "phrases"),
        ({"kind": "max_one_sentence_paragraph_share", "share": 1.5}, "share"),
        ({"kind": "max_one_sentence_paragraph_share", "share": True}, "share"),
    ],
)
def test_load_cases_rejects_a_malformed_check(
    tmp_path: Path, spec: object, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        load_cases(write_evals(tmp_path, [case(checks=[spec])]))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[]", "to hold a JSON object"),
        ('{"skill_name": "writing", "evals": ["case"]}', "expected an eval object"),
        (" " * 1_000_001, "larger than 1000000 bytes"),
    ],
)
def test_load_cases_rejects_a_malformed_eval_set(
    tmp_path: Path, text: str, message: str
) -> None:
    path = tmp_path / "evals.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_cases(path)


@pytest.mark.parametrize(
    ("metadata", "message"),
    [("[]", "to hold a JSON object"), ('{"eval_id": 9}', "eval_id 9")],
)
def test_main_refuses_malformed_run_metadata(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], metadata: str, message: str
) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    (run_dir.parent / "eval_metadata.json").write_text(metadata, encoding="utf-8")
    assert main([str(run_dir), "--evals", str(evals)]) == 2
    assert message in capsys.readouterr().err


def test_main_refuses_a_grading_file_that_is_not_an_object(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    evals = write_evals(tmp_path, [case()])
    run_dir = make_run(tmp_path, "The slope was 4.90 V.")
    (run_dir / "grading.json").write_text("[]", encoding="utf-8")
    assert main([str(run_dir), "--evals", str(evals)]) == 2
    assert "to hold a JSON object" in capsys.readouterr().err


def test_found_count_takes_the_largest_count_and_skips_other_entries() -> None:
    entries: list[object] = ["stray", {"text": "The review is organised by idea"}]
    for deliverable in ("arXiv:1606.02318", "1606.02318 1909.02487"):
        result = score(MinFound(1, PAPERS), deliverable, INPUTS)
        entries.append({"text": result.text, "evidence": result.evidence})
    assert found_count(entries) == 2
    assert found_count(entries[:2]) is None
