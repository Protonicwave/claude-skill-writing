"""Measure human and generated prose on the two features that separate them.

Usage:
    style.py ranges BAWE_DIR --out PATH [--lay FILE]
    style.py compare DIR [DIR ...] --ranges PATH [--model M] [--arm A] [--by-case]
    style.py sections BAWE_DIR DIR [DIR ...] [--model M] [--arm A]
    style.py exemplars PATH --ranges PATH

The features are the share of function words and the spread of sentence
lengths, both computed by check.py's `style`, so the ranges and the linter's
meter measure the same thing.

ranges reads the British Academic Written English corpus (BAWE, Oxford Text
Archive item 2539) from BAWE_DIR, the folder holding CORPUS_UTF-8, and writes
per register the 25th, 50th and 75th percentile of each feature over texts by
writers whose first language is English. A register takes the genre families
in REGISTER_GENRES from physics and computer science, or from the whole
physical sciences group when those give fewer than MIN_TEXTS texts. --lay
adds lay summaries to the explainer register: a JSON Lines file of objects
with "source" and "text", as fetch_lay.py writes. Only derived numbers are
written: the BAWE licence forbids distributing the texts.

compare reads every DIR/<model>/<case>/<arm>[-N]/outputs/deliverable.md, as
LaTeX if it uses LaTeX commands and as markdown otherwise, and prints, per
register with a range, the median of each feature beside its budget, the
human 25th percentile. It exits 1 when a median falls below its
budget, 2 when an input is missing or no draft is found, 0 otherwise.
--by-case adds each case's medians.

sections compares each writing case with sections of BAWE texts that do the
same job (a methods case with sections headed Method, and so on), from the
physical sciences group, so the comparison holds genre fixed on both sides.
--min-words lowers the length below which a draft is not scored, so the
paragraph-length cases can be seen; human sections keep the usual minimum.

exemplars scores the quoted passages of exemplars.md, which are too short to
score one by one under the usual minimum, and prints how many sit at or above
each register's 25th percentile for function words.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import statistics
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

# check.py ships with the skill and cannot import from evals, so evals reach it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "writing" / "scripts"))
from check import (
    STYLE_MIN_WORDS,
    Format,
    LineKind,
    Paragraph,
    ProseLine,
    Style,
    paragraphs,
    style,
    text_style,
)

MIN_TEXTS = 30
# Quartiles need two values.
MIN_POOL = 2
NARROW_DISCIPLINES = frozenset({"Physics", "Computer Science"})
WIDE_GROUP = "PS"
REGISTER_GENRES = {
    "report": frozenset({"Research report", "Methodology recount"}),
    "labbook": frozenset({"Research report", "Methodology recount"}),
    "essay": frozenset({"Essay", "Critique"}),
    "explainer": frozenset({"Explanation"}),
}
SILENT = {
    "message": "no human baseline: BAWE holds no emails or chat messages",
    "application": "no human baseline: BAWE holds no cover letters or statements",
    "post": "no human baseline: BAWE holds no blog, LinkedIn or newsletter posts",
    "decision": "no human baseline yet: options appraisals were not matched in BAWE",
    "research": "no human baseline: research mode reports have no BAWE genre",
}
# Writing cases 1 to 22 by register, and research cases 23 to 33.
CASE_REGISTER = {
    "cited-paragraph": "report",
    "nonexistent-citation": "report",
    "data-gap": "report",
    "lay-summary-limit": "explainer",
    "rewrite-student-text": "report",
    "supervisor-email": "message",
    "tone-shift": "message",
    "cover-letter": "application",
    "linkedin-post": "post",
    "literature-review": "report",
    "rubric-methods": "report",
    "voice-match": "labbook",
    "book-citation": "report",
    "reviewer-comments": "report",
    "newsletter-defaults": "post",
    "trivial-edit": "report",
    "rubric-conflict": "report",
    "recommendation-email": "decision",
    "results-confound": "report",
    "options-appraisal": "decision",
    "related-work-search": "report",
    "novelty-claim": "report",
}
# The job each report case's draft does, named as the BAWE section heading
# that does the same job.
CASE_SECTION = {
    "cited-paragraph": "discussion",
    "results-confound": "discussion",
    "data-gap": "results",
    "reviewer-comments": "results",
    "rewrite-student-text": "results",
    "rubric-methods": "method",
    "rubric-conflict": "summary",
    "novelty-claim": "introduction",
    "nonexistent-citation": "introduction",
    "related-work-search": "background",
    "literature-review": "background",
    "book-citation": "background",
    "trivial-edit": "conclusion",
}
SECTION_HEADINGS = {
    "method": re.compile(r"method|procedure|experimental|apparatus", re.IGNORECASE),
    "results": re.compile(r"result", re.IGNORECASE),
    "discussion": re.compile(r"discussion|analysis|evaluation", re.IGNORECASE),
    "introduction": re.compile(r"introduction|\baims?\b|objective", re.IGNORECASE),
    "background": re.compile(r"background|theory|literature", re.IGNORECASE),
    "summary": re.compile(r"abstract|summary", re.IGNORECASE),
    "conclusion": re.compile(r"conclusion", re.IGNORECASE),
}

BODY = re.compile(r"<body>(.*?)</body>", re.DOTALL)
METADATA = re.compile(r'<p n="([^"]+)">([^<]*)</p>')
# Tables, figures and footnotes hold no running prose, and a quotation is
# another writer's words.
NOT_PROSE = re.compile(r"<(table|figure|note|quote)\b[^>]*?(?:/>|>.*?</\1>)", re.DOTALL)
BLOCK = re.compile(r"<(head|p|item)\b([^>]*?)(?:/>|>(.*?)</\1>)", re.DOTALL)
DIVISION = re.compile(r"<div1\b[^>]*>(.*?)</div1>", re.DOTALL)
TAG = re.compile(r"<[^>]+>")
QUOTED_LINE = re.compile(r"^>\s?(.*)$")
# Some deliverables are LaTeX saved under a .md name.
LATEX_COMMAND = re.compile(r"\\(?:cite|textit|emph|begin|section)\b")


@dataclass(frozen=True, slots=True)
class Text:
    discipline: str
    group: str
    genres: frozenset[str]
    style: Style


def quartiles(values: list[float]) -> list[float]:
    """The 25th, 50th and 75th percentiles of two or more values, rounded."""
    return [round(q, 3) for q in statistics.quantiles(values, n=4, method="inclusive")]


def bawe_lines(xml: str) -> list[ProseLine]:
    """The prose of a BAWE text's markup as check.py's lines: a heading per
    <head>, an item per list item or list-styled paragraph, a paragraph per <p>,
    each followed by a blank line."""
    lines: list[ProseLine] = []
    for match in BLOCK.finditer(NOT_PROSE.sub(" ", xml)):
        tag, attributes, inner = match.groups()
        text = re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", inner or ""))).strip()
        if tag == "head":
            kind: LineKind = "heading"
        elif tag == "item" or "rend=" in attributes:
            kind = "item"
        else:
            kind = "text"
        lines += [
            ProseLine(len(lines) + 1, text, kind),
            ProseLine(len(lines) + 2, "", "text"),
        ]
    return lines


def body_paragraphs(xml: str) -> list[Paragraph]:
    return [p for p in paragraphs(bawe_lines(xml)) if not p.is_heading]


def bawe_files(root: Path) -> list[Path]:
    files = sorted((root / "CORPUS_UTF-8").glob("*.xml"))
    if not files:
        raise FileNotFoundError(f"no BAWE texts in {root / 'CORPUS_UTF-8'}")
    return files


def metadata(xml: str) -> dict[str, str]:
    return {key: html.unescape(value) for key, value in METADATA.findall(xml)}


def genre_families(value: str) -> frozenset[str]:
    return frozenset(
        part.strip().capitalize() for part in value.split("+") if part.strip()
    )


def bawe_texts(root: Path) -> Iterator[tuple[dict[str, str], str]]:
    """Metadata and body of each text by a writer whose first language is English."""
    for path in bawe_files(root):
        xml = path.read_text(encoding="utf-8")
        meta = metadata(xml)
        body = BODY.search(xml)
        if meta.get("first language") == "English" and body:
            yield meta, body.group(1)


def scored_texts(root: Path) -> list[Text]:
    texts = []
    for meta, body in bawe_texts(root):
        if found := style(body_paragraphs(body)):
            texts.append(
                Text(
                    discipline=meta.get("discipline", ""),
                    group=meta.get("disciplinary group", ""),
                    genres=genre_families(meta.get("genre family", "")),
                    style=found,
                )
            )
    return texts


def register_texts(texts: list[Text], genres: frozenset[str]) -> tuple[list[Text], str]:
    """The texts in `genres` from physics and computer science, widened to the
    physical sciences group when those give fewer than MIN_TEXTS."""
    fitting = [t for t in texts if t.genres and t.genres <= genres]
    narrow = [t for t in fitting if t.discipline in NARROW_DISCIPLINES]
    if len(narrow) >= MIN_TEXTS:
        return narrow, "physics and computer science"
    wide = [t for t in fitting if t.group == WIDE_GROUP]
    return wide, "physical sciences group"


def read_lay(path: Path) -> list[tuple[str, Style]]:
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            if score := text_style(record["text"], Format.PLAIN):
                found.append((str(record["source"]), score))
    return found


def summary(styles: list[Style]) -> dict[str, object]:
    return {
        "texts": len(styles),
        "function_words": quartiles([s.function_words for s in styles]),
        "spread": quartiles([s.spread for s in styles]),
    }


def build_ranges(texts: list[Text], lay: list[tuple[str, Style]]) -> dict[str, object]:
    registers: dict[str, object] = {}
    for register, genres in REGISTER_GENRES.items():
        chosen, scope = register_texts(texts, genres)
        styles = [t.style for t in chosen]
        sources = [f"BAWE {scope}: {', '.join(sorted(genres))} ({len(chosen)} texts)"]
        if register == "explainer":
            for source in sorted({name for name, _ in lay}):
                count = sum(name == source for name, _ in lay)
                sources.append(f"{source} lay summaries ({count} texts)")
            styles += [score for _, score in lay]
        if len(styles) < MIN_TEXTS:
            raise ValueError(f"{register}: {len(styles)} texts, fewer than {MIN_TEXTS}")
        registers[register] = {"sources": sources, **summary(styles)}
    return {
        "about": (
            "Derived statistics only. Percentiles 25, 50 and 75 of each feature as"
            " computed by check.py's style function, over texts of at least the"
            " minimum length. BAWE: the data come from the British Academic Written"
            " English (BAWE) corpus, which was developed at the Universities of"
            " Warwick, Reading and Oxford Brookes under the directorship of Hilary"
            " Nesi and Sheena Gardner (formerly of the Centre for Applied Linguistics"
            " [previously called CELTE], Warwick), Paul Thompson (Department of"
            " Applied Linguistics, Reading) and Paul Wickens (Westminster Institute"
            " of Education, Oxford Brookes), with funding from the ESRC"
            " (RES-000-23-0800). Lay summaries: eLife digests and PLOS author"
            " summaries, CC BY."
        ),
        "registers": registers,
        "silent": SILENT,
    }


@dataclass(frozen=True, slots=True)
class Draft:
    case: str
    path: Path
    style: Style | None


def draft_format(text: str) -> Format:
    """Some deliverables are LaTeX saved under a .md name: read those as LaTeX."""
    return Format.LATEX if LATEX_COMMAND.search(text) else Format.MARKDOWN


def drafts(
    dirs: Iterable[Path], model: str, arm: str, min_words: int = STYLE_MIN_WORDS
) -> list[Draft]:
    run = re.compile(rf"{re.escape(arm)}(?:-\d+)?")
    found = []
    for root in dirs:
        for path in sorted(root.glob(f"{model}/*/*/outputs/deliverable.md")):
            if run.fullmatch(path.parent.parent.name):
                text = path.read_text(encoding="utf-8")
                score = text_style(text, draft_format(text), min_words)
                found.append(Draft(path.parent.parent.parent.name, path, score))
    return found


FEATURES = (("function words, %", "function_words"), ("sentence spread", "spread"))
# A register's quartiles of each feature, as the ranges file holds them.
Ranges = dict[str, dict[str, list[float]]]


def _feature(styles: list[Style], key: str) -> float:
    values: list[float] = [getattr(s, key) for s in styles]
    return statistics.median(values)


def _by(found: list[Draft], key: Callable[[Draft], str]) -> dict[str, list[Style]]:
    groups: dict[str, list[Style]] = defaultdict(list)
    for draft in found:
        if draft.style:
            groups[key(draft)].append(draft.style)
    return groups


def compare(
    found: list[Draft], ranges: Ranges, by_case: bool
) -> tuple[list[str], bool]:
    """Report lines, and whether every register's medians meet their budgets."""
    unscored = sum(draft.style is None for draft in found)
    lines = [f"{len(found)} drafts, {unscored} under the minimum length, not scored"]
    passed = True
    registers = _by(found, lambda draft: CASE_REGISTER.get(draft.case, "research"))
    for register, styles in sorted(registers.items()):
        if register not in ranges:
            lines.append(f"{register}: {len(styles)} drafts, silent")
            continue
        for label, key in FEATURES:
            low, middle, _ = ranges[register][key]
            value = _feature(styles, key)
            passed &= value >= low
            lines.append(
                f"{register}: {len(styles)} drafts, {label} median {value:.3g}"
                f" (budget at least {low:.3g}, human median {middle:.3g})"
                f" {'ok' if value >= low else 'BELOW'}"
            )
    if by_case:
        for case, styles in sorted(_by(found, lambda draft: draft.case).items()):
            lines.append(
                f"  {case}: {len(styles)} drafts,"
                f" function words {_feature(styles, 'function_words'):.1f}%,"
                f" spread {_feature(styles, 'spread'):.2f}"
            )
    return lines, passed


def sections(xml: str) -> Iterator[tuple[str, list[Paragraph]]]:
    """Each top-level division of a text whose heading names one job, with its body."""
    for division in DIVISION.finditer(xml):
        lines = bawe_lines(division.group(1))
        headings = [line.text for line in lines if line.kind == "heading"]
        if not headings:
            continue
        jobs = [
            job
            for job, pattern in SECTION_HEADINGS.items()
            if pattern.search(headings[0])
        ]
        if len(jobs) == 1:
            yield jobs[0], [p for p in paragraphs(lines) if not p.is_heading]


def section_styles(root: Path) -> dict[str, list[Style]]:
    found: dict[str, list[Style]] = defaultdict(list)
    for meta, text in bawe_texts(root):
        if meta.get("disciplinary group") == WIDE_GROUP:
            for job, body in sections(text):
                if score := style(body):
                    found[job].append(score)
    return found


def _range(values: list[float], digits: int) -> str:
    low, middle, high = quartiles(values)
    return f"{middle:.{digits}f} ({low:.{digits}f} to {high:.{digits}f})"


def section_report(human: dict[str, list[Style]], found: list[Draft]) -> list[str]:
    lines = []
    cases = _by(found, lambda draft: draft.case)
    for case, job in sorted(CASE_SECTION.items()):
        styles = cases.get(case, [])
        pool = human.get(job, [])
        heading = f"{case} ({job}): {len(styles)} drafts, {len(pool)} human sections"
        if not styles or len(pool) < MIN_POOL:
            lines.append(f"{heading}, not compared")
            continue
        words = _range([s.function_words for s in pool], 1)
        spread = _range([s.spread for s in pool], 2)
        lines.append(
            f"{heading}; function words {_feature(styles, 'function_words'):.1f}%"
            f" against human {words}; spread {_feature(styles, 'spread'):.2f}"
            f" against human {spread}"
        )
    return lines


def quoted_passages(text: str) -> list[str]:
    passages: list[list[str]] = [[]]
    for line in text.splitlines():
        if match := QUOTED_LINE.match(line):
            passages[-1].append(match.group(1))
        elif passages[-1]:
            passages.append([])
    return [" ".join(p) for p in passages if p]


def exemplar_report(text: str, ranges: Ranges) -> list[str]:
    passages = quoted_passages(text)
    scores = [s for p in passages if (s := text_style(p, Format.PLAIN, min_words=0))]
    pooled = text_style("\n\n".join(passages), Format.PLAIN, min_words=0)
    if pooled is None:
        return ["no quoted passages"]
    lines = [
        f"{len(scores)} passages, pooled: function words {pooled.function_words:.1f}%,"
        f" spread {pooled.spread:.2f}"
    ]
    for register, human in sorted(ranges.items()):
        low = human["function_words"][0]
        above = sum(s.function_words >= low for s in scores)
        lines.append(f"{register}: {above} of {len(scores)} at or above {low:.3g}%")
    return lines


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    ranges = commands.add_parser("ranges")
    ranges.add_argument("bawe", type=Path)
    ranges.add_argument("--out", type=Path, required=True)
    ranges.add_argument("--lay", type=Path)
    comparing = commands.add_parser("compare")
    comparing.add_argument("dirs", type=Path, nargs="+")
    comparing.add_argument("--ranges", type=Path, required=True)
    comparing.add_argument("--by-case", action="store_true")
    matched = commands.add_parser("sections")
    matched.add_argument("bawe", type=Path)
    matched.add_argument("dirs", type=Path, nargs="+")
    matched.add_argument("--min-words", type=int, default=STYLE_MIN_WORDS)
    for command in (comparing, matched):
        command.add_argument("--model", default="opus")
        command.add_argument("--arm", default="with_skill")
    exemplars = commands.add_parser("exemplars")
    exemplars.add_argument("path", type=Path)
    exemplars.add_argument("--ranges", type=Path, required=True)
    return parser.parse_args(argv)


def _registers(path: Path) -> Ranges:
    registers = json.loads(path.read_text(encoding="utf-8"))["registers"]
    return {
        name: {
            key: [float(v) for v in figures[key]]
            for key in ("function_words", "spread")
        }
        for name, figures in registers.items()
    }


def _run(args: argparse.Namespace) -> int:
    if args.command == "ranges":
        lay = read_lay(args.lay) if args.lay else []
        result = build_ranges(scored_texts(args.bawe), lay)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        for register, figures in result["registers"].items():  # type: ignore[attr-defined]
            print(f"{register}: {figures}")
        return 0
    if args.command == "exemplars":
        text = args.path.read_text(encoding="utf-8")
        print("\n".join(exemplar_report(text, _registers(args.ranges))))
        return 0
    min_words = getattr(args, "min_words", STYLE_MIN_WORDS)
    found = drafts(args.dirs, args.model, args.arm, min_words)
    if not found:
        print(
            f"no {args.arm} drafts for {args.model} in the given folders",
            file=sys.stderr,
        )
        return 2
    if args.command == "sections":
        print("\n".join(section_report(section_styles(args.bawe), found)))
        return 0
    lines, passed = compare(found, _registers(args.ranges), args.by_case)
    print("\n".join(lines))
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        return _run(args)
    except (OSError, ValueError, KeyError) as error:
        print(f"style.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover - entry point only
    sys.exit(main())
