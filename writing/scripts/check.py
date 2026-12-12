"""Flag the measurable signs of machine-written prose in a draft.

Usage:
    check.py <path> [--format plain|markdown|latex] [--max-words N]
             [--register NAME] [--inputs FILE ...]
    check.py <path> --outline [--format ...]
    check.py - [...]                 read the draft from standard input

--max-words N is an error when the prose, without markup, maths or code, runs
past N words; it is reported on the line where the limit is passed.

--inputs FILE [FILE ...] is a warning for each number in the draft, maths and
markup included, that none of the files contains. ISO dates and integers up
to 10 are skipped, and 1,234 matches 1234. A file that cannot be read exits 2
before any check. Put --inputs after the draft's path.

--register NAME measures the draft's style against human writing of the same
kind, from style_ranges.json beside this folder: a warning when function words
(the, of, which, to) are a smaller share of the prose than in three quarters
of human texts, and a document rhythm warning when the running prose's
sentence-length spread is below the human floor, in place of the default.
Drafts under 150 words of running prose are not scored, and registers with no
human range (messages, applications, posts, decisions, research) are not
measured; a note line says so.

Zero-width characters, the narrow no-break space and soft hyphens are errors
anywhere in the file: they are invisible and do not belong in delivered text.

--outline prints the first sentence of each body paragraph with its line,
so the argument can be read in order, and runs no checks.

The format follows the extension (.md is markdown, .tex is latex, anything
else is plain) unless --format is given. Exits 1 if any error is found, 2 if
the draft cannot be read, 0 otherwise.

Errors are never acceptable in a finished draft. Warnings need judgement:
physics uses some listed words in their technical sense, and a hedge or a
connective is sometimes the right word.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import statistics
import sys
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from itertools import accumulate
from pathlib import Path
from typing import Literal

MAX_DRAFT_CHARACTERS = 5_000_000
PARAGRAPH_RHYTHM_MIN_SENTENCES = 5
PARAGRAPH_RHYTHM_MIN_SPREAD = 0.25
DOCUMENT_RHYTHM_MIN_SENTENCES = 15
# Admired human prose spreads sentence length by 0.46 to 0.71 of the mean;
# below 0.35 across a whole document the rhythm reads as generated.
DOCUMENT_RHYTHM_MIN_SPREAD = 0.35


class Format(StrEnum):
    PLAIN = "plain"
    MARKDOWN = "markdown"
    LATEX = "latex"


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Issue:
    line: int
    rule: str
    severity: Severity
    message: str


@dataclass(frozen=True, slots=True)
class PatternRule:
    """A regular expression whose matches are issues. A group named `hit`,
    when present, is the part reported; the rest is context."""

    name: str
    severity: Severity
    pattern: re.Pattern[str]
    message: str  # formatted with {hit}


LineKind = Literal["text", "item", "heading"]


@dataclass(frozen=True, slots=True)
class ProseLine:
    number: int
    text: str
    kind: LineKind


@dataclass(frozen=True, slots=True)
class Paragraph:
    lines: tuple[ProseLine, ...]

    @property
    def is_heading(self) -> bool:
        return self.lines[0].kind == "heading"

    @property
    def text(self) -> str:
        return " ".join(line.text for line in self.lines)

    def line_starts(self) -> list[int]:
        """Offset in `text` at which each line begins."""
        return list(
            accumulate((len(line.text) + 1 for line in self.lines[:-1]), initial=0)
        )


def _rule(
    name: str, severity: Severity, pattern: str, message: str, *, flags: int = 0
) -> PatternRule:
    return PatternRule(name, severity, re.compile(pattern, flags), message)


ERR, WARN, NOCASE = Severity.ERROR, Severity.WARNING, re.IGNORECASE
DASH_FIX = "use a comma, colon, brackets or a full stop"
# Two letters either side: a dash joins words, while "m a - k x" is algebra.
SPACED_HYPHEN = _rule(
    "dash",
    ERR,
    r"(?<=[A-Za-z]{2})\s+-\s+(?=[A-Za-z]{2})",
    f"spaced hyphen used as a dash: {DASH_FIX}",
)

DASH_RULES: dict[Format, tuple[PatternRule, ...]] = {
    Format.PLAIN: (
        _rule("dash", ERR, "\u2014", f"em dash: {DASH_FIX}"),
        # An en dash with no space either side is a range or a joined name
        # (10 to 20, Hartree and Fock), which typesetting allows.
        _rule(
            "dash",
            ERR,
            r"\s\u2013|\u2013\s",
            f"en dash used as punctuation: {DASH_FIX}",
        ),
        SPACED_HYPHEN,
    ),
    Format.LATEX: (
        _rule("dash", ERR, "\u2014|(?<!-)---(?!-)", f"em dash: {DASH_FIX}"),
        _rule(
            "dash",
            ERR,
            r"\s\u2013|\u2013\s|\s--(?!-)|(?<!-)--\s",
            f"en dash used as punctuation: {DASH_FIX}",
        ),
        SPACED_HYPHEN,
    ),
}
DASH_RULES[Format.MARKDOWN] = DASH_RULES[Format.PLAIN]

DECORATIVE_WORDS = (
    r"delv(?:e|es|ed|ing)|underscor(?:e|es|ed|ing)|showcas(?:e|es|ed|ing)|foster(?:s|ed|ing)?"
    r"|leverag(?:e|es|ed|ing)|harness(?:es|ed|ing)?|elucidat(?:e|es|ed|ing)|unveil(?:s|ed|ing)?"
    r"|bolster(?:s|ed|ing)?|garner(?:s|ed|ing)?|streamlin(?:e|es|ed|ing)|empower(?:s|ed|ing)?"
    r"|embark(?:s|ed|ing)?|boast(?:s|ed|ing)?|highlight(?:s|ed)?|utili[sz](?:e|es|ed|ing|ation)"
    r"|tapestry|testament|realms?|interplay|insights?|endeavou?rs?|intricac(?:y|ies)|avenues?"
    r"|pivotal|crucial(?:ly)?|intricate(?:ly)?|meticulous(?:ly)?|commendable|seamless(?:ly)?"
    r"|groundbreaking|transformative|multifaceted|invaluable|noteworthy|notabl[ey]|paramount"
    r"|vibrant|nuanced|unparalleled|unprecedented|remarkabl[ey]|profound(?:ly)?|vital"
    r"|comprehensive(?:ly)?|cutting-edge|game-?changing|holistic|synerg(?:y|ies)"
)
SIGNIFICANCE_VERBS = (
    r"highlighting|underscoring|emphasi[sz]ing|showcasing|signall?ing|marking"
    r"|paving the way|ensuring|contributing to|fostering|reinforcing|cementing"
    r"|solidifying|setting the stage|underlining|illustrating|demonstrating"
)
STOCK_PHRASES = (
    r"it(?: is|'s|\u2019s) (?:important|worth|crucial|essential)"
    r" (?:to note|noting|to mention|to remember)"
    r"|it (?:should|must) be noted"
    r"|play(?:s|ed|ing)? an? (?:crucial|key|vital|pivotal|significant|important|central"
    r"|essential|critical) role"
    r"|(?:serves?|served|serving) as|(?:stands?|stood) as an?\b|a testament to"
    r"|navigat\w* the complexit\w*|deep dive|in today(?:'s|\u2019s)|ever-evolving"
    r"|paradigm shift|despite these challenges|(?:has|have|had) emerged as"
    r"|not (?:just|only|merely|simply)\b[^.?!]{1,80}?\bbut\b"
    r"|(?:it(?:'s|\u2019s)|it is|this is) not \w+(?: \w+){0,3},"
    r" (?:it(?:'s|\u2019s)|but)"
    r"|in conclusion|in summary|to summari[sz]e|to sum up"
    r"|while specific details are limited|based on (?:the )?available information"
    r"|(?:studies|research) (?:has |have )?(?:shows?|shown|suggests?)"
    r"|(?:experts|scientists|researchers) (?:argue|agree|say|believe)"
    r"|should not be confused with|does not by itself"
)
CONNECTIVE_OPENERS = (
    r"Additionally|Moreover|Furthermore|Notably|Importantly|Interestingly|Crucially"
    r"|Ultimately|Overall|In addition"
)
# Kept equal to verify.py's GAP_MARKER: the scripts cannot import each other.
GAP_MARKER = (
    r"\[(?:UNVERIFIED|CITATION NEEDED|CLAIM NOT CHECKED|DATA NEEDED)(?::[^\]]*)?\]"
)
US_WORDS = (
    r"colors?|colored|coloring|behaviors?|behavioral|favors?|favored|favorite|honors?"
    # Not gray: it is also the SI unit of absorbed dose.
    r"|neighbors?|neighboring|labors?|centers?|centered|centering|fibers?|aluminum"
    r"|vapors?|colorful|favorable|favorably"
    r"|modeling|modeled|labeled|labeling|traveled|traveling|canceled|canceling|signaling"
    r"|signaled|fueled|fueling|catalogs?|defense|skeptical|artifacts?"
)

# Where two matches cover the same words, the rule listed first wins, so the
# specific phrase rules come before the single-word vocabulary rule.
PROSE_RULES: tuple[PatternRule, ...] = (
    _rule(
        "emoji",
        ERR,
        "[\U0001f300-\U0001faff\U0001f1e6-\U0001f1ff\u2705\u2714\u2728\u274c\u2764"
        "\u26a1\u2b50]",
        "emoji in prose",
    ),
    _rule(
        "chatbot",
        ERR,
        # The trailing comma separates the chatbot's self-description from
        # "as an AI researcher" or "trained as a language model".
        r"\bI hope this helps\b|\bas an AI(?: language model)?,|\bas a (?:large )?"
        r"language model,|\bgreat question\b|\bcertainly!"
        r"|\bI(?:'d|\u2019d| would) be happy to help\b",
        "chatbot phrase '{hit}': delete it",
        flags=NOCASE,
    ),
    _rule(
        "significance-clause",
        WARN,
        rf",\s+(?P<hit>(?:{SIGNIFICANCE_VERBS})\b)",
        "trailing clause '{hit}' claims significance: end on the fact, or give the"
        " consequence its own sentence",
        flags=NOCASE,
    ),
    _rule(
        "stock-phrase",
        WARN,
        rf"\b(?:{STOCK_PHRASES})\b",
        "stock phrase '{hit}': state the point directly",
        flags=NOCASE,
    ),
    _rule(
        "vocabulary",
        WARN,
        rf"\b(?:{DECORATIVE_WORDS})\b",
        "decorative word '{hit}': say the specific thing instead",
        flags=NOCASE,
    ),
    _rule(
        "connective-opener",
        WARN,
        rf"(?:^|[.!?][\"'\u201d\u2019)\]]?\s+)(?P<hit>{CONNECTIVE_OPENERS}),",
        "sentence opens with '{hit}': use the specific logical link, or none",
    ),
    _rule(
        "hedge-stack",
        WARN,
        r"\b(?:may|might|could|can) (?:potentially|possibly|perhaps|conceivably)\b"
        r"|\b(?:potentially|possibly) (?:may|might|could)\b",
        "stacked hedge '{hit}': hedge once, where the uncertainty is",
        flags=NOCASE,
    ),
    _rule(
        "us-spelling",
        WARN,
        # Words built on size, prize and seize are spelt with z in UK English too.
        r"\b(?!(?:re|over|under|down|up|out)?(?:si|pri|sei|capsi|mai|bai|assi)z)"
        r"\w*(?:iz|yz)(?:e|es|ed|er|ers|ing|ation|ations|ational|able|ability)\b"
        rf"|\b(?:{US_WORDS})\b",
        "US spelling '{hit}': use the UK form",
        flags=NOCASE,
    ),
    _rule(
        "unresolved-marker",
        WARN,
        GAP_MARKER,
        "unresolved marker '{hit}': verify the source or cut the claim",
        flags=NOCASE,
    ),
)
MARKDOWN_RULES: tuple[PatternRule, ...] = (
    _rule(
        "bold-in-prose",
        WARN,
        r"\*\*[^*]+\*\*|__[^_]+__",
        "bold in running prose: drop it, or italicise a term at its definition",
    ),
)

# The `.` inside these is not a sentence end.
ABBREVIATION = re.compile(
    r"\b(?:e\.g|i\.e|et al|etc|cf|vs|approx|Figs?|Eqs?|Refs?|Secs?|Ch|Dr|Prof"
    r"|Mrs?|Ms|No|Vol|pp|St)\."
    # A lone capital is an initial (R. P. Feynman) unless a number precedes it (2 W.).
    r"|(?<!\d\s)\b[A-Z]\.(?=\s+[A-Z])"
)
SENTENCE_BREAK = re.compile(
    r"(?<=[.!?])[\"'\u201d\u2019)\]]*\s+(?=[\"'\u201c\u2018(\[]?[A-Z0-9])"
)
WORD = re.compile(r"[A-Za-z0-9][\w'\u2019-]*")

# Integers this small are list positions, counts and ordinals far more often
# than invented results, so they are not traced back to the inputs.
SMALL_INTEGER_LIMIT = 10
# The skill stamps markers and logs with the date it checked a source, so
# ISO dates are written at run time and cannot come from the inputs.
ISO_DATE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
NUMBER = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
THOUSANDS = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?")

# Two or more capitals as a whole word; a plural s counts as the singular, so
# GPUs is GPU. CO2, MHz and PhD are not whole-word capitals and never match.
CAPITALISED_TERM = re.compile(r"(?P<open>\()?\b(?P<term>[A-Z]{2,})s?\b(?P<close>\))?")
EXEMPT_ABBREVIATIONS = frozenset({"UK", "US", "CPU", "GPU", "DNA"})
# Only I, V and X: DC, CD and MC are abbreviations far more often than numbers.
ROMAN_NUMERAL = re.compile(r"X{0,3}(?:IX|IV|V?I{0,3})")
# A gap marker's capitals are the skill's own vocabulary, not abbreviations.
GAP_MARKER_SPAN = re.compile(GAP_MARKER, re.IGNORECASE)
PROTECTED_DOT = "\x00"

# Zero-width space, non-joiner and joiner, word joiner, byte-order mark,
# narrow no-break space and soft hyphen.
INVISIBLE = frozenset("\u200b\u200c\u200d\u2060\ufeff\u202f\u00ad")
RANGES_FILE = Path(__file__).resolve().parent.parent / "style_ranges.json"
REGISTERS = (
    "report",
    "labbook",
    "essay",
    "explainer",
    "message",
    "application",
    "post",
    "decision",
    "research",
)
# Below this many words a rate per word means little, so style is not scored.
STYLE_MIN_WORDS = 150
# A heading or line that opens a reference list, numbered or not.
REFERENCE_LIST = re.compile(
    r"(?:(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+)?"
    r"(?:references|bibliography|sources|works cited|reference list)"
    r"(?:\s+and\s+further\s+reading)?",
    re.IGNORECASE,
)
LATEX_BIBLIOGRAPHY = re.compile(
    r"\\(?:begin\{thebibliography\}|printbibliography\b|bibliography\{)"
)
# Closed-class words that carry the relations between content words. The list
# is fixed, so a score never depends on a tagger's version. Discourse adverbs
# such as however, therefore and thus are left out: generated text overuses
# them, and a meter that counted them would reward the habit.
FUNCTION_WORDS = frozenset(
    """
    a an the this that these those each every either neither some any no all both
    few many much more most less least several such what which whose another other
    i me my mine myself we us our ours ourselves you your yours yourself yourselves
    he him his himself she her hers herself it its itself they them their theirs
    themselves one who whom someone something anyone anything nobody nothing
    everyone everything
    about above across after against along amid among around as at before behind
    below beneath beside between beyond by despite down during except for from in
    inside into like near of off on onto out outside over past per since than
    through throughout till to toward towards under underneath unlike until up upon
    via with within without
    and but or nor so yet because although though while whereas if unless whether
    once whereby
    be is am are was were been being have has had having do does did doing will
    would shall should can could may might must ought
    not there here then when where why how
    it's that's there's don't doesn't didn't isn't aren't wasn't weren't can't
    couldn't won't wouldn't shouldn't i'm we're they're you're
    """.split()  # noqa: SIM905 - one word per line would run to 180 lines
)


def split_sentences(text: str) -> list[str]:
    protected = ABBREVIATION.sub(
        lambda m: m.group(0).replace(".", PROTECTED_DOT), text.strip()
    )
    if not protected:
        return []
    return [
        part.replace(PROTECTED_DOT, ".")
        for part in SENTENCE_BREAK.split(protected)
        if part.strip()
    ]


def _blank_keeping_lines(match: re.Match[str]) -> str:
    """Replace a span with nothing but its newlines, so line numbers survive."""
    return "\n" * match.group(0).count("\n") or " "


LATEX_BLOCK = re.compile(
    r"\\begin\{(equation|align|alignat|flalign|gather|multline|eqnarray|displaymath"
    r"|math|tabular|tabularx|tikzpicture|verbatim|lstlisting|minted)\*?\}.*?\\end\{\1\*?\}"
    # A display opens with \[ but a line break with spacing is \\[6pt].
    r"|(?<!\\)\\\[.*?\\\]|\$\$.*?\$\$",
    re.DOTALL,
)
LATEX_COMMENT = re.compile(r"(?<!\\)%.*")
# Inline maths may wrap onto the next line of the source.
LATEX_INLINE_MATHS = re.compile(r"(?<!\\)\$[^$]*(?<!\\)\$|\\\(.*?\\\)", re.DOTALL)
LATEX_DROPPED_COMMAND = re.compile(
    r"\\(?:cite\w*|ref|eqref|autoref|[cC]ref|label|includegraphics|url|input|include|bibliography"
    r"|bibliographystyle|usepackage|documentclass|begin|end|[hv]space)\*?(?:\[[^\]]*\])*\{[^}]*\}"
)
LATEX_HEADING = re.compile(
    r"^\s*\\(?:part|chapter|(?:sub){0,2}section|paragraph)\*?\{([^{}]*)\}"
)
LATEX_ITEM = re.compile(r"^\s*\\item\b(?:\[[^\]]*\])?")
LATEX_COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?")

MARKDOWN_FENCE = re.compile(r"^\s*(```|~~~).*?^\s*\1[^\n]*$", re.DOTALL | re.MULTILINE)
MARKDOWN_INLINE_CODE = re.compile(r"`[^`\n]*`")
MARKDOWN_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
MARKDOWN_MATHS = re.compile(r"\$\$.*?\$\$|(?<!\\)\$[^$\n]+?(?<!\\)\$", re.DOTALL)
MARKDOWN_LINK_TARGET = re.compile(r"\]\([^)\s]*\)")
URL = re.compile(r"https?://\S+")
MARKDOWN_HEADING = re.compile(r"^\s*#{1,6}\s+")
MARKDOWN_SKIPPED_LINE = re.compile(r"^\s*(?:\||(?:-{3,}|\*{3,}|_{3,})\s*$)")
LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
QUOTE_MARKER = re.compile(r"^\s*>\s?")


def _latex_line(number: int, raw: str) -> ProseLine:
    if heading := LATEX_HEADING.match(raw):
        return ProseLine(number, heading.group(1), "heading")
    kind: LineKind = "item" if LATEX_ITEM.match(raw) else "text"
    line = LATEX_DROPPED_COMMAND.sub(" ", LATEX_ITEM.sub("", raw))
    line = LATEX_COMMAND.sub("", line).replace("~", " ").replace("\\%", "%")
    return ProseLine(number, re.sub(r"[{}]", "", line).strip(), kind)


def _markdown_line(number: int, raw: str) -> ProseLine:
    line = MARKDOWN_LINK_TARGET.sub("]", MARKDOWN_INLINE_CODE.sub(" ", raw))
    if MARKDOWN_SKIPPED_LINE.match(line):
        return ProseLine(number, "", "text")
    if MARKDOWN_HEADING.match(line):
        return ProseLine(number, MARKDOWN_HEADING.sub("", line).strip(), "heading")
    return _plain_line(number, QUOTE_MARKER.sub("", line))


def _plain_line(number: int, raw: str) -> ProseLine:
    kind: LineKind = "item" if LIST_MARKER.match(raw) else "text"
    return ProseLine(number, URL.sub(" ", LIST_MARKER.sub("", raw)).strip(), kind)


def _strip_spans(text: str, *patterns: re.Pattern[str]) -> str:
    for pattern in patterns:
        text = pattern.sub(_blank_keeping_lines, text)
    return text


def prose_lines(text: str, fmt: Format) -> list[ProseLine]:
    """Every line of the draft with markup removed, numbered from 1."""
    if fmt is Format.LATEX:
        # Comments go first, so a $ inside one cannot pair with a later $.
        text = _strip_spans(text, LATEX_COMMENT, LATEX_BLOCK, LATEX_INLINE_MATHS)
        to_prose = _latex_line
    elif fmt is Format.MARKDOWN:
        text = _strip_spans(text, MARKDOWN_FENCE, MARKDOWN_COMMENT, MARKDOWN_MATHS)
        to_prose = _markdown_line
    else:
        to_prose = _plain_line
    return [
        to_prose(number, raw) for number, raw in enumerate(text.splitlines(), start=1)
    ]


def paragraphs(lines: list[ProseLine]) -> list[Paragraph]:
    groups: list[list[ProseLine]] = []
    previous_blank = True
    for line in lines:
        if not line.text:
            previous_blank = True
            continue
        if previous_blank or line.kind != "text" or groups[-1][-1].kind == "heading":
            groups.append([])
        groups[-1].append(line)
        previous_blank = False
    return [Paragraph(tuple(group)) for group in groups]


def _pattern_issues(
    paragraph: Paragraph, rules: tuple[PatternRule, ...]
) -> list[Issue]:
    """One issue per span of text: a match inside an earlier, wider or
    higher-ranked match is the same fault reported twice, so it is dropped."""
    text = paragraph.text
    starts = paragraph.line_starts()
    found = []
    for rank, rule in enumerate(rules):
        group: str | int = "hit" if "hit" in rule.pattern.groupindex else 0
        for match in rule.pattern.finditer(text):
            hit = match.group(group)
            found.append((match.start(group), -match.end(group), rank, rule, hit))
    issues = []
    covered_until = -1
    for start, negative_end, _, rule, hit in sorted(found, key=lambda f: f[:3]):
        if -negative_end <= covered_until:
            continue
        covered_until = -negative_end
        line = paragraph.lines[bisect_right(starts, start) - 1].number
        message = rule.message.format(hit=hit.strip())
        issues.append(Issue(line, rule.name, rule.severity, message))
    return issues


def _spread(sentences: list[str]) -> tuple[float, float]:
    """Mean words per sentence, and standard deviation as a fraction of the mean."""
    lengths = [len(WORD.findall(sentence)) for sentence in sentences]
    mean = statistics.fmean(lengths)
    return mean, (statistics.pstdev(lengths) / mean if mean else 0.0)


def _rhythm_issue(paragraph: Paragraph) -> Issue | None:
    sentences = split_sentences(paragraph.text)
    if len(sentences) < PARAGRAPH_RHYTHM_MIN_SENTENCES:
        return None
    mean, spread = _spread(sentences)
    if spread >= PARAGRAPH_RHYTHM_MIN_SPREAD:
        return None
    message = (
        f"{len(sentences)} sentences of about {mean:.0f} words each"
        f" (spread {spread:.2f}): let length follow the content"
    )
    return Issue(paragraph.lines[0].number, "rhythm", WARN, message)


def _document_rhythm_issue(
    body: list[Paragraph], min_spread: float = DOCUMENT_RHYTHM_MIN_SPREAD
) -> Issue | None:
    sentences = [
        sentence for paragraph in body for sentence in split_sentences(paragraph.text)
    ]
    if len(sentences) < DOCUMENT_RHYTHM_MIN_SENTENCES:
        return None
    mean, spread = _spread(sentences)
    if spread >= min_spread:
        return None
    message = (
        f"sentence length barely varies across {len(sentences)} sentences "
        f"(mean {mean:.0f} words, spread {spread:.2f}, below {min_spread:.2f};"
        " let length follow the content)"
    )
    return Issue(body[0].lines[0].number, "document-rhythm", WARN, message)


@dataclass(frozen=True, slots=True)
class Style:
    words: int
    sentences: int
    function_words: float  # per cent of words
    spread: float  # standard deviation of sentence length over its mean


def style(body: list[Paragraph], min_words: int = STYLE_MIN_WORDS) -> Style | None:
    """The function-word share and sentence-length spread of a draft's running
    prose (`running_text`), or None below `min_words` words, where a rate means
    little."""
    texts = running_text(body)
    words = [word.lower() for text in texts for word in WORD.findall(text)]
    if not words or len(words) < min_words:
        return None
    sentences = [sentence for text in texts for sentence in split_sentences(text)]
    function_words = sum(
        word.replace("\u2019", "'") in FUNCTION_WORDS for word in words
    )
    return Style(
        words=len(words),
        sentences=len(sentences),
        function_words=100 * function_words / len(words),
        spread=_spread(sentences)[1],
    )


def running_text(body: list[Paragraph]) -> list[str]:
    """The prose paragraphs `style` measures: list items are often fragments
    and gap markers are notes to the student, so both are left out."""
    return [
        GAP_MARKER_SPAN.sub(" ", paragraph.text)
        for paragraph in body
        if paragraph.lines[0].kind == "text"
    ]


def prose_body(text: str, fmt: Format) -> list[Paragraph]:
    """A draft's paragraphs without headings, ending where a reference list
    begins."""
    if fmt is Format.LATEX and (end := LATEX_BIBLIOGRAPHY.search(text)):
        text = text[: end.start()]
    body = []
    for paragraph in paragraphs(prose_lines(text, fmt)):
        if REFERENCE_LIST.fullmatch(paragraph.text.strip("*_: ")):
            break
        if not paragraph.is_heading:
            body.append(paragraph)
    return body


def text_style(
    text: str, fmt: Format, min_words: int = STYLE_MIN_WORDS
) -> Style | None:
    """`style` of a whole draft's running prose."""
    return style(prose_body(text, fmt), min_words)


@dataclass(frozen=True, slots=True)
class StyleFloor:
    """A register's human 25th percentiles."""

    function_words: float
    spread: float


def style_floor(register: str, path: Path | None = None) -> StyleFloor | str:
    """The register's floors from `path`, by default the skill's ranges file,
    or why the meter is silent for it."""
    path = path or RANGES_FILE
    try:
        ranges = json.loads(path.read_text(encoding="utf-8"))
        figures = ranges["registers"].get(register)
        if figures is None:
            return str(ranges["silent"].get(register, "no human range"))
        return StyleFloor(
            float(figures["function_words"][0]), float(figures["spread"][0])
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ) as err:
        return f"cannot read {path.name}: {err}"


def style_issues(text: str, fmt: Format, floor: StyleFloor) -> list[Issue] | str:
    """The function-word and rhythm warnings against `floor`, measured on the
    running prose as the human ranges were, or why the draft is not scored."""
    found = text_style(text, fmt)
    if found is None:
        return f"under {STYLE_MIN_WORDS} words of running prose, so style is not scored"
    first = next(
        line.number
        for line in prose_lines(text, fmt)
        if line.text and line.kind == "text"
    )
    issues = []
    if found.function_words < floor.function_words:
        message = (
            f"function words are {found.function_words:.1f}% of the prose, below"
            f" {floor.function_words:.1f}%, where three quarters of human texts of"
            " this kind sit: spell relations out in words (how sensitive the fit is"
            " to each parameter, not the fit's parameter sensitivity); never pad to"
            " move it"
        )
        issues.append(Issue(first, "function-words", WARN, message))
    if found.spread < floor.spread:
        message = (
            f"sentence length spread is {found.spread:.2f} in the prose, below"
            f" {floor.spread:.2f}, where three quarters of human texts of this kind"
            " sit: let length follow the content; never split or join sentences"
            " to move it"
        )
        issues.append(Issue(first, "document-rhythm", WARN, message))
    return issues


def _abbreviations(body: list[Paragraph]) -> Iterator[tuple[str, int, bool]]:
    """Each checked abbreviation in reading order, with its line and whether it
    is a definition: alone in brackets after its expansion, as in
    "graphics processing unit (GPU)"."""
    for paragraph in body:
        starts = paragraph.line_starts()
        # Blanked rather than removed, so offsets still map to lines.
        text = GAP_MARKER_SPAN.sub(lambda m: " " * len(m.group(0)), paragraph.text)
        for match in CAPITALISED_TERM.finditer(text):
            term = match.group("term")
            if term in EXEMPT_ABBREVIATIONS or ROMAN_NUMERAL.fullmatch(term):
                continue
            line = paragraph.lines[bisect_right(starts, match.start("term")) - 1]
            is_definition = bool(match.group("open") and match.group("close"))
            yield term, line.number, is_definition


def _abbreviation_issues(body: list[Paragraph]) -> list[Issue]:
    first_use: dict[str, int] = {}
    defined_on: dict[str, int] = {}
    found: list[tuple[int, str]] = []
    for term, line, is_definition in _abbreviations(body):
        if not is_definition:
            first_use.setdefault(term, line)
        elif term in defined_on:
            found.append(
                (
                    line,
                    f"'{term}' is already defined on line {defined_on[term]}:"
                    " use the abbreviation alone",
                )
            )
        else:
            defined_on[term] = line
            if term in first_use:
                found.append(
                    (
                        first_use[term],
                        f"'{term}' is used before its definition on line {line}:"
                        " define it at first use",
                    )
                )
    found += [
        (
            line,
            f"'{term}' is never defined: spell it out at first use, with the"
            " abbreviation in brackets",
        )
        for term, line in first_use.items()
        if term not in defined_on
    ]
    return [Issue(line, "abbreviation", WARN, message) for line, message in found]


def _invisible_issues(text: str) -> list[Issue]:
    """An error for each invisible character; a byte-order mark opening the
    file is the encoding's, not the text's, so it is spared."""
    return [
        Issue(
            number, "invisible", ERR, f"invisible character U+{ord(hit):04X}: delete it"
        )
        for number, line in enumerate(text.splitlines(), start=1)
        for offset, hit in enumerate(line)
        if hit in INVISIBLE and not (number == 1 and offset == 0 and hit == "\ufeff")
    ]


def find_issues(
    text: str, fmt: Format, min_spread: float = DOCUMENT_RHYTHM_MIN_SPREAD
) -> list[Issue]:
    """All issues in a draft, ordered by line, with the document rhythm warning
    below `min_spread`. Pure: reads nothing, writes nothing."""
    rules = (
        DASH_RULES[fmt]
        + PROSE_RULES
        + (MARKDOWN_RULES if fmt is Format.MARKDOWN else ())
    )
    all_paragraphs = paragraphs(prose_lines(text, fmt))
    body = [paragraph for paragraph in all_paragraphs if not paragraph.is_heading]
    issues = [
        issue
        for paragraph in all_paragraphs
        for issue in _pattern_issues(paragraph, rules)
    ]
    issues += [issue for paragraph in body if (issue := _rhythm_issue(paragraph))]
    issues += _abbreviation_issues(body)
    issues += _invisible_issues(text)
    if document_issue := _document_rhythm_issue(body, min_spread):
        issues.append(document_issue)
    return sorted(issues, key=lambda issue: issue.line)


def word_limit_issue(text: str, fmt: Format, limit: int) -> Issue | None:
    """An error on the line where the prose passes `limit` words, if it does."""
    lines = prose_lines(text, fmt)
    running = list(accumulate(len(WORD.findall(line.text)) for line in lines))
    if not running or running[-1] <= limit:
        return None
    passed_on = lines[bisect_right(running, limit)].number
    message = f"{running[-1]} words of prose against a limit of {limit}; cut to fit"
    return Issue(passed_on, "word-limit", ERR, message)


def _traceable_numbers(text: str) -> Iterator[str]:
    for match in NUMBER.finditer(ISO_DATE.sub(" ", text)):
        number = match.group()
        if THOUSANDS.fullmatch(number):
            number = number.replace(",", "")
        if not (number.isdigit() and int(number) <= SMALL_INTEGER_LIMIT):
            yield number


def _without_markup(line: str, fmt: Format) -> str:
    """The line without cite keys, labels, file names, options or URLs; maths stays."""
    if fmt is Format.LATEX:
        line = LATEX_COMMAND.sub(" ", LATEX_DROPPED_COMMAND.sub(" ", line))
    elif fmt is Format.MARKDOWN:
        line = MARKDOWN_LINK_TARGET.sub("]", line)
    return URL.sub(" ", line)


def unsourced_number_issues(text: str, fmt: Format, inputs_text: str) -> list[Issue]:
    """A warning for each number in the draft, maths included, no input contains."""
    known = set(_traceable_numbers(inputs_text))
    unsourced = dict.fromkeys(
        (line, number)
        for line, raw in enumerate(text.splitlines(), start=1)
        for number in _traceable_numbers(_without_markup(raw, fmt))
        if number not in known
    )
    return [
        Issue(line, "number-source", WARN, f"{number} appears in none of the inputs")
        for line, number in unsourced
    ]


def outline(text: str, fmt: Format) -> list[tuple[int, str]]:
    """The first sentence of each body paragraph, with the line it starts on."""
    return [
        (paragraph.lines[0].number, split_sentences(paragraph.text)[0])
        for paragraph in paragraphs(prose_lines(text, fmt))
        if not paragraph.is_heading
    ]


def format_for(path: str) -> Format:
    suffix = Path(path).suffix.lower()
    return {
        ".md": Format.MARKDOWN,
        ".markdown": Format.MARKDOWN,
        ".tex": Format.LATEX,
    }.get(suffix, Format.PLAIN)


def read_capped(path: str) -> str:
    """The text of the draft or an input file; `-` reads standard input."""
    if path == "-":
        text = sys.stdin.read(MAX_DRAFT_CHARACTERS + 1)
    else:
        with Path(path).open(encoding="utf-8") as handle:
            text = handle.read(MAX_DRAFT_CHARACTERS + 1)
    if len(text) > MAX_DRAFT_CHARACTERS:
        raise ValueError(f"over {MAX_DRAFT_CHARACTERS} characters; check it in parts")
    return text


def _positive_int(value: str) -> int:
    if not (value.isascii() and value.isdigit() and int(value) > 0):
        message = f"expected a whole number above 0, got {value}"
        raise argparse.ArgumentTypeError(message)
    return int(value)


def _parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Flag the measurable signs of machine-written prose."
    )
    parser.add_argument("path", help="the draft to check, or - for standard input")
    parser.add_argument(
        "--format",
        choices=[fmt.value for fmt in Format],
        help="override the format the extension implies",
    )
    parser.add_argument(
        "--outline",
        action="store_true",
        help="print each body paragraph's first sentence instead of checking",
    )
    parser.add_argument(
        "--max-words",
        type=_positive_int,
        metavar="N",
        help="report an error when the prose runs past N words",
    )
    parser.add_argument(
        "--register",
        choices=REGISTERS,
        help="measure the style against human writing of this kind",
    )
    parser.add_argument(
        "--inputs",
        nargs="+",
        metavar="FILE",
        help="warn on each number in the draft that none of these files contains",
    )
    args = parser.parse_args(argv)
    if args.outline and (args.max_words or args.inputs or args.register):
        parser.error("--outline runs no checks: drop --max-words, --inputs, --register")
    if "-" in (args.inputs or ()):
        parser.error("--inputs takes files; standard input is only for the draft")
    return args


def _issues(
    text: str, fmt: Format, args: argparse.Namespace, inputs: list[str]
) -> tuple[list[Issue], str | None]:
    """The draft's issues, and a note when the style meter does not score it."""
    note = None
    issues: list[Issue] = []
    if args.register:
        floor = style_floor(args.register)
        if isinstance(floor, str):
            note = f"{args.register} is not measured: {floor}"
        else:
            found = style_issues(text, fmt, floor)
            if isinstance(found, str):
                note = found
            else:
                issues += found
    # The register's rhythm floor replaces the generic one when it was measured.
    measured = {issue.rule for issue in issues}
    issues += [
        issue
        for issue in find_issues(text, fmt)
        if not (issue.rule == "document-rhythm" and "document-rhythm" in measured)
    ]
    if args.max_words and (over := word_limit_issue(text, fmt, args.max_words)):
        issues.append(over)
    if inputs:
        issues += unsourced_number_issues(text, fmt, "\n".join(inputs))
    return sorted(issues, key=lambda issue: issue.line), note


def main(argv: list[str] | None = None) -> int:
    args = _parse_arguments(argv)
    texts = []
    for path in [args.path, *(args.inputs or ())]:
        try:
            texts.append(read_capped(path))
        except (OSError, UnicodeDecodeError, ValueError) as err:
            print(f"cannot read {path}: {err}", file=sys.stderr)
            return 2
    text, *inputs = texts

    # A console on a legacy code page cannot print every character a draft may contain.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
    name = "<stdin>" if args.path == "-" else args.path
    fmt = Format(args.format) if args.format else format_for(args.path)
    if args.outline:
        for line, sentence in outline(text, fmt):
            print(f"{name}:{line}: {sentence}")
        return 0
    issues, note = _issues(text, fmt, args, inputs)
    for issue in issues:
        print(f"{name}:{issue.line}: {issue.severity} [{issue.rule}] {issue.message}")
    if note:
        print(f"{name}: note [style] {note}")
    return 1 if any(issue.severity is Severity.ERROR for issue in issues) else 0


if __name__ == "__main__":
    sys.exit(main())
