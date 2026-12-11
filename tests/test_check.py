import json
import time
from pathlib import Path

import check
import pytest
from check import (
    STYLE_MIN_WORDS,
    Format,
    Issue,
    Severity,
    StyleFloor,
    find_issues,
    main,
    outline,
    paragraphs,
    prose_lines,
    split_sentences,
    style,
    style_floor,
    style_issues,
    text_style,
    unsourced_number_issues,
    word_limit_issue,
)

EM_DASH = "\u2014"
EN_DASH = "\u2013"


def rules(text: str, fmt: Format = Format.PLAIN) -> set[str]:
    return {issue.rule for issue in find_issues(text, fmt)}


def uniform_paragraph(sentences: int) -> str:
    return " ".join(
        "The laser output was measured at each pump power." for _ in range(sentences)
    )


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        (f"The fit failed{EM_DASH}badly.", "dash"),
        (f"The fit failed {EN_DASH} badly.", "dash"),
        ("The fit failed - badly.", "dash"),
        ("Rocket emoji \U0001f680 here.", "emoji"),
        ("I hope this helps with the report.", "chatbot"),
        ("As an AI language model, I cannot measure.", "chatbot"),
    ],
)
def test_error_rules_flag_their_pattern(text: str, rule: str) -> None:
    issues = [i for i in find_issues(text, Format.PLAIN) if i.rule == rule]
    assert issues
    assert all(i.severity is Severity.ERROR for i in issues)


@pytest.mark.parametrize(
    "text",
    [
        f"Pages 10{EN_DASH}20 cover the derivation.",
        f"The Hartree{EN_DASH}Fock method converged.",
        "A well-known result holds.",
        "The difference 5 - 3 is two.",
        "Let me know if the figures print badly.",
    ],
)
def test_error_rules_spare_legitimate_text(text: str) -> None:
    assert not [
        i for i in find_issues(text, Format.PLAIN) if i.severity is Severity.ERROR
    ]


def test_markdown_list_marker_is_not_a_dash() -> None:
    assert "dash" not in rules("- first item\n- second item", Format.MARKDOWN)


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("This study delves into spin glasses.", "vocabulary"),
        ("The result underscores the method.", "vocabulary"),
        ("A pivotal parameter sets the scale.", "vocabulary"),
        ("Optics offers a promising avenue for computing.", "vocabulary"),
        ("Optical machines have emerged as a platform.", "stock-phrase"),
        ("The gain rose, highlighting the role of noise.", "significance-clause"),
        ("The fit converged, ensuring a stable estimate.", "significance-clause"),
        ("It is important to note that the gain saturates.", "stock-phrase"),
        ("Temperature plays a crucial role in annealing.", "stock-phrase"),
        ("The mirror serves as a reference arm.", "stock-phrase"),
        ("It is not just faster, but also cheaper.", "stock-phrase"),
        ("In conclusion, the gain saturates.", "stock-phrase"),
        ("Additionally, the gain saturates.", "connective-opener"),
        ("The gain rose. Moreover, the noise fell.", "connective-opener"),
        ("The anneal may potentially improve the result.", "hedge-stack"),
        ("We optimized the pump power.", "us-spelling"),
        ("The color of the beam changed.", "us-spelling"),
        ("The beam hit the center of the camera.", "us-spelling"),
        ("The gain saturates [UNVERIFIED].", "unresolved-marker"),
        ("The gain saturates [CITATION NEEDED: saturation].", "unresolved-marker"),
        ("The gain saturates [CLAIM NOT CHECKED: paywalled].", "unresolved-marker"),
        ("The threshold was [DATA NEEDED: threshold power] W.", "unresolved-marker"),
    ],
)
def test_warning_rules_flag_their_pattern(text: str, rule: str) -> None:
    issues = [i for i in find_issues(text, Format.PLAIN) if i.rule == rule]
    assert issues
    assert all(i.severity is Severity.WARNING for i in issues)


@pytest.mark.parametrize(
    "text",
    [
        "The potential energy has two minima.",
        "The estimator is robust to outliers.",
        "The complex amplitude has a phase.",
        "The beam size was fixed by the aperture.",
        "We won a prize for the analysis.",
        "The camera recorded the intensity, and the code fitted it.",
        "In addition to the camera, a photodiode recorded the signal.",
        "The anneal may improve the result.",
        "We optimised the pump power and normalised the signal.",
        "The colour of the beam marked the centre of the camera.",
    ],
)
def test_warning_rules_spare_near_misses(text: str) -> None:
    assert rules(text) == set()


def test_bold_in_markdown_prose_is_flagged() -> None:
    assert "bold-in-prose" in rules("The **gain** saturates.", Format.MARKDOWN)


def test_bold_is_not_checked_in_plain_text() -> None:
    assert "bold-in-prose" not in rules("The **gain** saturates.", Format.PLAIN)


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("The gain rose. The noise fell.", 2),
        ("See Fig. 3 and Eq. 2 for details. The gain rose.", 2),
        ("Smith et al. measured it. The gain rose.", 2),
        ("The gain was 3.5 dB at 1.2 W. The noise fell.", 2),
        ("This follows R. P. Feynman closely. The gain rose.", 2),
        ("Noise, e.g. shot noise, i.e. Poisson noise, dominates. The gain rose.", 2),
        ("Did it converge? Yes! It did.", 3),
        ("", 0),
    ],
)
def test_sentence_splitter(text: str, count: int) -> None:
    assert len(split_sentences(text)) == count


def test_uniform_paragraph_gets_rhythm_warning() -> None:
    assert "rhythm" in rules(uniform_paragraph(6))


def test_varied_paragraph_has_no_rhythm_warning() -> None:
    text = (
        "The laser was set to 1.2 W. "
        "We then swept the pump power from 0.1 W to 2.0 W in twenty steps, "
        "recording the camera image and the photodiode signal at each step so that "
        "the two measurements could be compared afterwards. "
        "Nothing changed. "
        "Only above 1.6 W did the intensity pattern begin to break into the "
        "two-lobed shape the model predicts. "
        "That threshold matters. "
        "It sets the lowest pump power at which the machine can represent a "
        "frustrated spin configuration at all."
    )
    assert "rhythm" not in rules(text)


def test_short_paragraph_is_not_judged_for_rhythm() -> None:
    assert "rhythm" not in rules(uniform_paragraph(4))


def test_uniform_document_gets_document_rhythm_warning() -> None:
    paragraphs = "\n\n".join(uniform_paragraph(4) for _ in range(5))
    assert "document-rhythm" in rules(paragraphs)


def test_latex_em_and_spaced_en_dashes_are_flagged() -> None:
    assert "dash" in rules("The fit failed---badly.", Format.LATEX)
    assert "dash" in rules("The fit failed -- badly.", Format.LATEX)


def test_latex_ranges_and_names_pass() -> None:
    assert rules("Pages 10--20 use the Hartree--Fock method.", Format.LATEX) == set()


def test_latex_comments_and_maths_are_ignored() -> None:
    text = (
        "% the gain plays a crucial role here\n"
        "The energy $E = -\\sum_{ij} J_{ij} s_i s_j$ is minimised.\n"
        "\\begin{equation}\n"
        "  H = - J \\cdot s . \\text{delves}\n"
        "\\end{equation}\n"
        "The result is in \\cite{leonetti2021} and Fig.~\\ref{fig:gain}.\n"
    )
    assert rules(text, Format.LATEX) == set()


def test_latex_escaped_percent_is_kept() -> None:
    assert "vocabulary" in rules("A 5\\% change, a pivotal one.", Format.LATEX)


def test_markdown_code_is_ignored() -> None:
    text = "Run `check --delves`.\n\n```\nx = a - b  # crucial\n```\n"
    assert rules(text, Format.MARKDOWN) == set()


def test_issue_reports_the_line_it_is_on() -> None:
    issues = find_issues("The gain rose.\n\nThis study delves into it.", Format.PLAIN)
    assert issues == [
        Issue(
            3,
            "vocabulary",
            Severity.WARNING,
            "decorative word 'delves': say the specific thing instead",
        )
    ]


def test_latex_line_numbers_survive_stripping() -> None:
    text = "% comment\n$x$\n\\begin{equation}\na\n\\end{equation}\nA pivotal step."
    assert [i.line for i in find_issues(text, Format.LATEX)] == [6]


@pytest.mark.parametrize("text", ["", "   \n\n  \n"])
def test_empty_input_has_no_issues(text: str) -> None:
    assert find_issues(text, Format.PLAIN) == []


# Short passages from writers admired for clarity, all published before 2022.
# Each must pass with no errors; warnings here would mean the rules punish good prose.
HUMAN_PASSAGES = [
    (
        "The fundamental problem of communication is that of reproducing at one point "
        "either exactly or approximately a message selected at another point. "
        "Frequently the messages have meaning; that is they refer to or are correlated "
        "according to some system with certain physical or conceptual entities. "
        "These semantic aspects of communication are irrelevant to the engineering "
        "problem."
    ),
    (
        "I propose to consider the question, \u201cCan machines think?\u201d "
        "This should begin with definitions of the meaning of the terms "
        "\u201cmachine\u201d and \u201cthink.\u201d"
    ),
    (
        "Let me start not logically, but psychologically. I find that the major "
        "objection is that people think great science is done by luck. It's all a "
        "matter of luck. Well, consider Einstein. Note how many different things he "
        "did that were good. Was it all luck? Wasn't it a little too repetitive?"
    ),
]


@pytest.mark.parametrize("text", HUMAN_PASSAGES)
def test_human_passages_raise_nothing(text: str) -> None:
    assert find_issues(text, Format.PLAIN) == []


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    clean = tmp_path / "clean.md"
    clean.write_text("The gain rose.", encoding="utf-8")
    dirty = tmp_path / "dirty.md"
    dirty.write_text(f"The gain rose{EM_DASH}fast.", encoding="utf-8")
    warned = tmp_path / "warned.md"
    warned.write_text("This study delves into it.", encoding="utf-8")

    assert main([str(clean)]) == 0
    assert main([str(warned)]) == 0
    assert main([str(dirty)]) == 1
    assert "dirty.md:1: error [dash]" in capsys.readouterr().out


def test_cli_missing_file_names_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "absent.tex"
    assert main([str(missing)]) == 2
    assert str(missing) in capsys.readouterr().err


def test_cli_reads_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("A pivotal step."))
    assert main(["-"]) == 0
    assert "<stdin>:1: warning [vocabulary]" in capsys.readouterr().out


def test_cli_format_flag_overrides_extension(tmp_path: Path) -> None:
    draft = tmp_path / "draft.txt"
    draft.write_text("The fit failed---badly.", encoding="utf-8")
    assert main([str(draft)]) == 0
    assert main([str(draft), "--format", "latex"]) == 1


@pytest.mark.parametrize(
    ("text", "fmt"),
    [
        ("The gap is $E - V$ at the edge.", Format.MARKDOWN),
        ("The force is m a - k x here.", Format.PLAIN),
        ("\\begin{alignat}{2}\nx &= a - b\n\\end{alignat}", Format.LATEX),
        ("\\begin{flalign}\nx &= a - b\n\\end{flalign}", Format.LATEX),
        ("where $E\n- V$ is the gap.", Format.LATEX),
        ("As an AI researcher, I study alignment.", Format.PLAIN),
        ("GPT-2 was trained as a language model on WebText.", Format.PLAIN),
        ("The model has a knowledge cutoff of 2023.", Format.PLAIN),
    ],
)
def test_legitimate_physics_and_computing_prose_has_no_errors(
    text: str, fmt: Format
) -> None:
    assert not [i for i in find_issues(text, fmt) if i.severity is Severity.ERROR]


def test_latex_line_break_with_spacing_does_not_hide_prose() -> None:
    text = f"First line\\\\[6pt]\nSecond line{EM_DASH}with a dash.\n\n\\[ x = 1 \\]"
    assert "dash" in rules(text, Format.LATEX)


def test_latex_heading_label_is_not_prose() -> None:
    assert rules("\\section{Results}\\label{sec:fiber}", Format.LATEX) == set()


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("The polarizability rose.", "us-spelling"),
        ("An organizational change.", "us-spelling"),
        ("The vapor pressure fell.", "us-spelling"),
        ("A favorable result.", "us-spelling"),
        ("A colorful plot.", "us-spelling"),
        ("Done \u2714 and fast \u26a1.", "emoji"),
        ("Made in \U0001f1ec\U0001f1e7.", "emoji"),
        ("The gain saturates [citation needed].", "unresolved-marker"),
    ],
)
def test_review_false_negatives_are_caught(text: str, rule: str) -> None:
    assert rule in rules(text)


@pytest.mark.parametrize(
    ("text", "fmt"),
    [
        ("The dose was 2 gray.", Format.PLAIN),
        ("An outsize load.", Format.PLAIN),
        ("The assizes met.", Format.PLAIN),
        ("They stand as independents.", Format.PLAIN),
        ("See [the guide](https://example.com/color-guide).", Format.MARKDOWN),
        ("See https://example.com/color-guide for details.", Format.PLAIN),
    ],
)
def test_review_false_positives_are_spared(text: str, fmt: Format) -> None:
    assert rules(text, fmt) == set()


def test_one_phrase_gets_one_issue() -> None:
    issues = find_issues("Temperature plays a crucial role in annealing.", Format.PLAIN)
    assert [i.rule for i in issues] == ["stock-phrase"]


def test_long_paragraph_is_checked_in_linear_time() -> None:
    start = time.perf_counter()
    find_issues("color\n" * 12000, Format.PLAIN)
    assert time.perf_counter() - start < 2.0


def test_repeated_latex_line_breaks_are_checked_quickly() -> None:
    start = time.perf_counter()
    find_issues("\\\\[2pt] word " * 16000, Format.LATEX)
    assert time.perf_counter() - start < 2.0


OUTLINED_DRAFT = (
    "# Method\n"
    "\n"
    "We swept the pump power. The camera recorded each step.\n"
    "\n"
    "Above 1.6 W the pattern split\n"
    "into two lobes. That was the threshold.\n"
    "\n"
    "- one item\n"
)


def test_outline_gives_each_body_paragraph_first_sentence_with_its_line() -> None:
    assert outline(OUTLINED_DRAFT, Format.MARKDOWN) == [
        (3, "We swept the pump power."),
        (5, "Above 1.6 W the pattern split into two lobes."),
        (8, "one item"),
    ]


@pytest.mark.parametrize("text", ["", "# Only a heading\n"])
def test_outline_of_a_draft_without_body_is_empty(text: str) -> None:
    assert outline(text, Format.MARKDOWN) == []


def test_cli_outline_prints_sentences_and_runs_no_checks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text(f"The fit failed{EM_DASH}badly. It was redone.", encoding="utf-8")
    assert main([str(draft), "--outline"]) == 0
    assert capsys.readouterr().out == f"{draft}:1: The fit failed{EM_DASH}badly.\n"


def test_cli_outline_of_unreadable_draft_exits_2(tmp_path: Path) -> None:
    assert main([str(tmp_path / "absent.md"), "--outline"]) == 2


def abbreviation_issues(text: str, fmt: Format = Format.PLAIN) -> list[Issue]:
    return [i for i in find_issues(text, fmt) if i.rule == "abbreviation"]


@pytest.mark.parametrize(
    ("text", "fmt"),
    [
        ("A light-emitting diode (LED) lit. The LED was bright.", Format.PLAIN),
        ("Light-emitting diodes (LEDs) lit. Two LEDs were bright.", Format.PLAIN),
        ("A light-emitting diode (LED) lit. Two LEDs were bright.", Format.PLAIN),
        ("The UK and US teams used a GPU and two CPUs to sequence DNA.", Format.PLAIN),
        ("Part II covers Type IV and Type XIV defects.", Format.PLAIN),
        ("CO2 at 3 MHz in NaCl, measured for a PhD.", Format.PLAIN),
        ("# FPGA results\n\nThe board ran.", Format.MARKDOWN),
        ("\\section{FPGA results}\nThe board ran.", Format.LATEX),
        ("The ratio $\\mathrm{SNR}$ rose.", Format.MARKDOWN),
        ("The ratio $SNR$ rose.", Format.LATEX),
        ("Run `FPGA` mode.", Format.MARKDOWN),
        ("The result is in \\cite{FPGA2020}.", Format.LATEX),
        ("The gain was [DATA NEEDED: SNR] [CLAIM NOT CHECKED: paywall].", Format.PLAIN),
    ],
)
def test_abbreviation_rule_spares_defined_exempt_and_hidden_terms(
    text: str, fmt: Format
) -> None:
    assert abbreviation_issues(text, fmt) == []


def test_undefined_abbreviation_is_reported_once_at_first_use() -> None:
    text = "The board was idle.\n\nThe FPGA ran.\nThe FPGA stopped. The FPGA reset."
    assert abbreviation_issues(text) == [
        Issue(
            3,
            "abbreviation",
            Severity.WARNING,
            "'FPGA' is never defined: spell it out at first use, with the"
            " abbreviation in brackets",
        )
    ]


def test_abbreviation_used_before_its_definition_is_reported_at_first_use() -> None:
    text = "The FPGAs ran.\n\nA field-programmable gate array (FPGA) is fast."
    assert abbreviation_issues(text) == [
        Issue(
            1,
            "abbreviation",
            Severity.WARNING,
            "'FPGA' is used before its definition on line 3: define it at first use",
        )
    ]


def test_abbreviation_defined_twice_is_reported_at_the_second_definition() -> None:
    text = (
        "A field-programmable gate array (FPGA) ran.\n"
        "\n"
        "The field-programmable gate array (FPGA) was fast."
    )
    assert abbreviation_issues(text) == [
        Issue(
            3,
            "abbreviation",
            Severity.WARNING,
            "'FPGA' is already defined on line 1: use the abbreviation alone",
        )
    ]


def test_capitals_that_are_not_roman_numerals_are_checked() -> None:
    assert [i.line for i in abbreviation_issues("The DC supply was stable.")] == [1]


PROSE_OF_SIX_WORDS = {
    Format.PLAIN: "Results\n\nThe gain rose above threshold.\n",
    Format.MARKDOWN: (
        "# Results\n\nThe gain rose [above](https://example.org/a-b-c) threshold.\n"
        "\n```\ncode words here\n```\n<!-- a hidden note -->\n| a | b |\n"
    ),
    Format.LATEX: (
        "\\section{Results}\n"
        "The gain rose $g = 2.5\\,\\mathrm{dB}$ above threshold. % four more words\n"
        "\\begin{equation}\nE = m c^2\n\\end{equation}\n"
    ),
}


@pytest.mark.parametrize("fmt", list(Format))
def test_word_limit_counts_prose_only(fmt: Format) -> None:
    assert word_limit_issue(PROSE_OF_SIX_WORDS[fmt], fmt, 6) is None
    assert word_limit_issue(PROSE_OF_SIX_WORDS[fmt], fmt, 5) is not None


def test_word_limit_errors_on_the_line_that_passes_it() -> None:
    issue = word_limit_issue("one two\nthree four\nfive", Format.PLAIN, 3)
    assert issue is not None
    assert (issue.line, issue.rule, issue.severity) == (2, "word-limit", Severity.ERROR)
    assert issue.message.startswith("5 words of prose")


def test_word_limit_accepts_an_empty_draft() -> None:
    assert word_limit_issue("", Format.PLAIN, 1) is None


def test_cli_word_limit_fails_a_long_draft(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("The gain rose.", encoding="utf-8")
    assert main([str(draft), "--max-words", "3"]) == 0
    assert main([str(draft), "--max-words", "2"]) == 1
    assert f"{draft}:1: error [word-limit] 3 words" in capsys.readouterr().out


@pytest.mark.parametrize("limit", ["0", "-5", "many"])
def test_cli_rejects_a_word_limit_below_one(tmp_path: Path, limit: str) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "draft.md"), "--max-words", limit])
    assert stopped.value.code == 2


def test_cli_word_limit_error_says_what_it_expected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main([str(tmp_path / "draft.md"), "--max-words", "many"])
    assert "expected a whole number above 0, got many" in capsys.readouterr().err


@pytest.mark.parametrize("options", [["--max-words", "5"], ["--inputs", "notes.md"]])
def test_cli_outline_refuses_check_options(tmp_path: Path, options: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "draft.md"), "--outline", *options])
    assert stopped.value.code == 2


NOTES = "Peaks at 7.1 V and 12.0 V from 6000 images, 1234.5 V in total."


@pytest.mark.parametrize(
    ("draft", "unsourced"),
    [
        ("Peaks at 7.1 V and 12.0 V.", []),
        ("Peaks at 7.2 V.", ["7.2"]),
        ("Accuracy was 94.1%.", ["94.1"]),
        ("On 17 November we ran 3 fits.", ["17"]),
        ("We ran 3 fits on 10 samples.", []),
        ("[UNVERIFIED: no record on 2026-11-11]", []),
        ("A total of 1,234.5 V.", []),
        ("Here 6,000 images, there 6000.", []),
    ],
)
def test_numbers_absent_from_the_inputs_are_flagged(
    draft: str, unsourced: list[str]
) -> None:
    issues = unsourced_number_issues(draft, Format.PLAIN, NOTES)
    assert [issue.message.split()[0] for issue in issues] == unsourced
    assert all(issue.severity is Severity.WARNING for issue in issues)


def test_unsourced_number_is_reported_once_per_line() -> None:
    issues = unsourced_number_issues(
        "Gain 94.1 then 94.1.\nAgain 94.1.", Format.PLAIN, NOTES
    )
    assert [(issue.line, issue.rule) for issue in issues] == [
        (1, "number-source"),
        (2, "number-source"),
    ]


def test_cli_inputs_warn_without_failing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("Peaks at 7.2 V.", encoding="utf-8")
    notes = tmp_path / "notes.md"
    notes.write_text("Peaks at 7.1 V.", encoding="utf-8")
    assert main([str(draft), "--inputs", str(notes)]) == 0
    assert f"{draft}:1: warning [number-source] 7.2" in capsys.readouterr().out


def test_cli_inputs_read_every_file(tmp_path: Path) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("Peaks at 7.1 V and 12.0 V.", encoding="utf-8")
    first, second = tmp_path / "a.md", tmp_path / "b.md"
    first.write_text("7.1 V", encoding="utf-8")
    second.write_text("12.0 V", encoding="utf-8")
    issues_found = main([str(draft), "--inputs", str(first), str(second)])
    assert issues_found == 0


def test_cli_missing_input_exits_2_before_checking(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text(f"The fit failed{EM_DASH}badly.", encoding="utf-8")
    missing = tmp_path / "absent.md"
    assert main([str(draft), "--inputs", str(missing)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert str(missing) in captured.err


def test_cli_undecodable_input_exits_2_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("Peaks at 7.1 V.", encoding="utf-8")
    spreadsheet = tmp_path / "results.xlsx"
    spreadsheet.write_bytes(b"PK\x03\x04\xff\xfe\x00binary")
    assert main([str(draft), "--inputs", str(spreadsheet)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert str(spreadsheet) in captured.err


def test_cli_oversized_input_is_not_called_the_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("check.MAX_DRAFT_CHARACTERS", 20)
    draft = tmp_path / "draft.md"
    draft.write_text("Peaks at 7.1 V.", encoding="utf-8")
    notes = tmp_path / "notes.md"
    notes.write_text("Peaks at 7.1 V and many more besides.", encoding="utf-8")
    assert main([str(draft), "--inputs", str(notes)]) == 2
    err = capsys.readouterr().err
    assert str(notes) in err
    assert "draft" not in err.replace(str(tmp_path), "")


@pytest.mark.parametrize(
    ("draft", "fmt"),
    [
        (r"As found before~\cite{carleo2017}.", Format.LATEX),
        (r"\includegraphics[width=0.8\textwidth]{fig12.pdf}", Format.LATEX),
        (r"\documentclass[12pt]{article}", Format.LATEX),
        (r"See Fig.~\ref{fig:run12}.", Format.LATEX),
        ("See [the data](https://example.org/set/48213).", Format.MARKDOWN),
        ("![Peaks](figures/fig12.png)", Format.MARKDOWN),
        ("Data at https://example.org/set/48213 today.", Format.PLAIN),
    ],
)
def test_numbers_in_markup_are_not_traced(draft: str, fmt: Format) -> None:
    assert unsourced_number_issues(draft, fmt, NOTES) == []


def test_numbers_in_latex_maths_are_still_traced() -> None:
    maths = r"We find $m = 125.3\,\mathrm{GeV}$."
    issues = unsourced_number_issues(maths, Format.LATEX, NOTES)
    assert [issue.message.split()[0] for issue in issues] == ["125.3"]


def test_cli_refuses_standard_input_as_an_input(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stopped:
        main([str(tmp_path / "draft.md"), "--inputs", "-"])
    assert stopped.value.code == 2


STYLE_SENTENCE = "It is the one that was there, and the gain rose with the field."


def test_style_counts_function_words_in_running_prose_only() -> None:
    body = paragraphs(
        prose_lines(
            f"{STYLE_SENTENCE} [DATA NEEDED: gain units]\n\n- Lattice quantum field\n",
            Format.MARKDOWN,
        )
    )
    found = style(body, min_words=0)
    assert found is not None
    assert found.words == 14
    assert found.sentences == 1
    assert found.function_words == pytest.approx(100 * 11 / 14)
    assert found.spread == 0.0


def test_style_reads_curly_apostrophes_and_skips_short_drafts() -> None:
    curly = text_style("It\u2019s there.", Format.PLAIN, min_words=0)
    assert curly is not None
    assert curly.function_words == 100.0
    assert text_style(STYLE_SENTENCE, Format.PLAIN) is None
    assert text_style("", Format.PLAIN, min_words=0) is None


@pytest.mark.parametrize(
    "heading",
    ["## 5 References", "## 6. Bibliography", "## References and further reading"],
)
def test_text_style_stops_at_a_numbered_reference_heading(heading: str) -> None:
    text = f"The gain rose.\n\n{heading}\n\nC. Kittel, Solid State Physics.\n"
    found = text_style(text, Format.MARKDOWN, min_words=0)
    assert found is not None
    assert found.words == 3


def test_text_style_keeps_prose_that_opens_with_sources() -> None:
    found = text_style("Sources of error were small.", Format.MARKDOWN, min_words=0)
    assert found is not None
    assert found.words == 5


def test_text_style_stops_at_a_latex_bibliography() -> None:
    text = (
        "The gain rose.\n\n\\begin{thebibliography}{9}\n"
        "\\bibitem{k} C. Kittel, Solid State Physics.\n\\end{thebibliography}\n"
    )
    found = text_style(text, Format.LATEX, min_words=0)
    assert found is not None
    assert found.words == 3


def test_text_style_leaves_out_headings_and_the_reference_list() -> None:
    text = (
        "# Results\n\nThe gain rose.\n\n**References:**\n\n"
        "[1] C. Kittel, Introduction to Solid State Physics.\n"
    )
    found = text_style(text, Format.MARKDOWN, min_words=0)
    assert found is not None
    assert found.words == 3
    assert STYLE_MIN_WORDS == 150


def ranges_file(tmp_path: Path, function_words: float, spread: float) -> Path:
    path = tmp_path / "style_ranges.json"
    figures = {"function_words": [function_words, 50, 60], "spread": [spread, 1, 1]}
    silent = {"message": "no human baseline: no emails"}
    path.write_text(
        json.dumps({"registers": {"report": figures}, "silent": silent}), "utf-8"
    )
    return path


def test_style_floor_reads_the_register_or_says_why_it_is_silent(
    tmp_path: Path,
) -> None:
    path = ranges_file(tmp_path, 43.0, 0.43)
    assert style_floor("report", path) == StyleFloor(43.0, 0.43)
    assert style_floor("message", path) == "no human baseline: no emails"
    assert style_floor("post", path) == "no human range"
    assert "cannot read missing.json" in str(
        style_floor("report", tmp_path / "missing.json")
    )
    path.write_text('{"registers": {"report": {"spread": []}}}', "utf-8")
    assert "cannot read style_ranges.json" in str(style_floor("report", path))


def test_shipped_ranges_cover_the_measured_registers() -> None:
    for register in ("report", "labbook", "essay", "explainer"):
        assert isinstance(style_floor(register), StyleFloor)
    for register in ("message", "application", "post", "decision", "research"):
        assert isinstance(style_floor(register), str)


DENSE = (
    "Parameter sensitivity analysis revealed substantial calibration drift. "
    "Detector efficiency estimates showed systematic underestimation. "
)


def test_style_issues_warn_below_the_floor_on_the_first_prose_line() -> None:
    text = "# Results\n\n" + DENSE * 20
    issues = style_issues(text, Format.MARKDOWN, StyleFloor(43.0, 0.0))
    assert isinstance(issues, list)
    assert [(i.line, i.rule, i.severity) for i in issues] == [
        (3, "function-words", Severity.WARNING)
    ]
    assert "never pad" in issues[0].message
    assert style_issues(text, Format.MARKDOWN, StyleFloor(0.0, 0.0)) == []
    short = style_issues("The gain rose.", Format.PLAIN, StyleFloor(43.0, 0.4))
    assert short == "under 150 words of running prose, so style is not scored"


@pytest.mark.parametrize(
    "character",
    ["\u200b", "\u200c", "\u200d", "\u2060", "\u202f", "\u00ad", "\ufeff"],
)
def test_invisible_characters_are_errors(character: str) -> None:
    issues = find_issues(f"The gain rose.\nIt{character} fell.", Format.PLAIN)
    assert [(i.line, i.rule, i.severity) for i in issues] == [
        (2, "invisible", Severity.ERROR)
    ]


def test_a_byte_order_mark_opening_the_file_is_spared() -> None:
    assert find_issues("﻿The gain rose.", Format.PLAIN) == []


UNEVEN = " ".join(
    ["The gain rose with the field as expected."] * 9
    + [
        "It fell back sharply once the field was removed, which is what the"
        " simple model of the coil predicts here."
    ]
    * 7
)


def test_style_issues_measure_rhythm_on_the_running_prose() -> None:
    issues = style_issues(UNEVEN, Format.PLAIN, StyleFloor(0.0, 0.9))
    assert isinstance(issues, list)
    assert [i.rule for i in issues] == ["document-rhythm"]
    assert "below 0.90" in issues[0].message
    assert style_issues(UNEVEN, Format.PLAIN, StyleFloor(0.0, 0.1)) == []


def test_main_gives_one_rhythm_warning_when_the_register_floor_applies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(check, "RANGES_FILE", ranges_file(tmp_path, 0.0, 0.5))
    draft = tmp_path / "draft.txt"
    draft.write_text(DENSE * 20, encoding="utf-8")
    assert main([str(draft), "--register", "report"]) == 0
    out = capsys.readouterr().out
    assert out.count("[document-rhythm]") == 1
    assert "where three quarters of human texts" in out


def test_find_issues_raise_the_document_rhythm_floor_on_request() -> None:
    assert "document-rhythm" not in rules(UNEVEN)
    issues = find_issues(UNEVEN, Format.PLAIN, min_spread=0.5)
    rhythm = [i for i in issues if i.rule == "document-rhythm"]
    assert rhythm
    assert "below 0.50" in rhythm[0].message


def test_main_measures_style_for_a_register(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(check, "RANGES_FILE", ranges_file(tmp_path, 99.0, 0.5))
    draft = tmp_path / "draft.txt"
    draft.write_text(UNEVEN, encoding="utf-8")
    assert main([str(draft), "--register", "report"]) == 0
    out = capsys.readouterr().out
    assert "warning [function-words]" in out
    assert "warning [document-rhythm]" in out
    assert main([str(draft), "--register", "message"]) == 0
    assert "note [style] message is not measured: no human baseline" in (
        capsys.readouterr().out
    )
    draft.write_text("The gain rose.", encoding="utf-8")
    assert main([str(draft), "--register", "report"]) == 0
    assert "note [style] under 150 words" in capsys.readouterr().out


def test_main_refuses_a_register_with_outline(tmp_path: Path) -> None:
    draft = tmp_path / "draft.txt"
    draft.write_text("The gain rose.", encoding="utf-8")
    with pytest.raises(SystemExit):
        main([str(draft), "--outline", "--register", "report"])
