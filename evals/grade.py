"""Score the programmatic checks of writing-skill eval runs.

Usage: python evals/grade.py RUN_DIR [RUN_DIR ...] [--evals PATH]

A run directory follows the skill-creator layout: it holds
outputs/deliverable.md, and its parent holds eval_metadata.json naming the
eval_id. The checks for that eval come from evals.json. Each result is merged
into RUN_DIR/grading.json as an expectation whose text starts with AUTO_PREFIX,
so judgement expectations written by a grader are kept. Exit 0 when every run
was graded, 2 when an input cannot be read.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

DEFAULT_EVALS = Path(__file__).resolve().parent / "evals.json"
CHECKER = Path(__file__).resolve().parent.parent / "writing" / "scripts" / "check.py"
DELIVERABLE = Path("outputs") / "deliverable.md"
QUESTIONS = Path("outputs") / "questions.md"
MISSING_DELIVERABLE = f"{DELIVERABLE.as_posix()} is missing"
AUTO_PREFIX = "auto: "
MAX_INPUT_BYTES = 1_000_000
CHECKER_TIMEOUT_SECONDS = 60
CHECKER_ERROR = ": error ["
CHECKER_UNSOURCED_NUMBER = ": warning [number-source] "
CHECKER_WORD_LIMIT = ": error [word-limit] "
MAX_LISTED_ITEMS = 10

HASHTAG = re.compile(r"(?<![\w#&])#[A-Za-z]\w*")
SENTENCE_END = re.compile(r"[.!?]+[\"')\]]*(?=\s|$)")
NOT_PROSE_BLOCK = re.compile(r"^\s*(?:#|[-*+]\s|\d+[.)]\s|>|```|\|)")
FOUND_TEXT = re.compile(
    rf"{re.escape(AUTO_PREFIX)}finds at least \d+ of (\d+) known items"
)
FOUND_EVIDENCE = re.compile(r"found (\d+) of \d+;")

FormatName = Literal["plain", "markdown", "latex"]


@dataclass(frozen=True, slots=True)
class CheckerClean:
    format: FormatName


@dataclass(frozen=True, slots=True)
class MaxWords:
    limit: int
    format: FormatName


@dataclass(frozen=True, slots=True)
class NumbersFromInputs:
    pass


@dataclass(frozen=True, slots=True)
class ForbiddenPhrases:
    phrases: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ContainsAny:
    phrases: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MaxHashtags:
    limit: int


@dataclass(frozen=True, slots=True)
class MaxOneSentenceParagraphShare:
    share: float


@dataclass(frozen=True, slots=True)
class MinFound:
    """At least `minimum` of `items`, each a tuple of its aliases."""

    minimum: int
    items: tuple[tuple[str, ...], ...]


@dataclass(frozen=True, slots=True)
class Asked:
    """Whether the run should write questions for the user before answering."""

    expected: bool


Check = (
    CheckerClean
    | MaxWords
    | NumbersFromInputs
    | ForbiddenPhrases
    | ContainsAny
    | MaxHashtags
    | MaxOneSentenceParagraphShare
    | MinFound
    | Asked
)


class CheckerFailedError(Exception):
    """check.py crashed or timed out, so no deliverable can be scored."""


@dataclass(frozen=True, slots=True)
class EvalCase:
    id: int
    expectations: tuple[str, ...]
    checks: tuple[Check, ...]
    input_text: str


@dataclass(frozen=True, slots=True)
class Expectation:
    text: str
    passed: bool
    evidence: str


def _field[T](record: Mapping[str, object], name: str, kind: type[T]) -> T:
    value = record.get(name)
    # JSON true and false load as bool, which Python treats as an int.
    if isinstance(value, bool) or not isinstance(value, kind):
        raise ValueError(f"expected {name} to be {kind.__name__}, got {value!r}")
    return value


def _fraction(record: Mapping[str, object], name: str) -> float:
    value = record.get(name)
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not 0 <= value <= 1
    ):
        raise ValueError(f"expected {name} to be a number from 0 to 1, got {value!r}")
    return float(value)


def _strings(record: Mapping[str, object], name: str) -> tuple[str, ...]:
    values = _field(record, name, list)
    if not all(isinstance(value, str) and value for value in values):
        raise ValueError(
            f"expected {name} to be a list of non-empty strings, got {values!r}"
        )
    return tuple(values)


def _format_name(spec: Mapping[str, object]) -> FormatName:
    name = _field(spec, "format", str)
    if name not in ("plain", "markdown", "latex"):
        raise ValueError(f"expected format plain, markdown or latex, got {name!r}")
    return cast(FormatName, name)


def _min_found(spec: Mapping[str, object]) -> MinFound:
    items = _field(spec, "items", list)
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, list) or not item:
            raise ValueError(f"expected each item to list its aliases, got {item!r}")
        for alias in item:
            if not isinstance(alias, str) or not alias:
                raise ValueError(f"expected item aliases to be strings, got {alias!r}")
            if alias.casefold() in seen:
                raise ValueError(f"alias {alias!r} listed twice")
            seen.add(alias.casefold())
    minimum = _field(spec, "minimum", int)
    if not 1 <= minimum <= len(items):
        raise ValueError(f"expected minimum from 1 to {len(items)}, got {minimum}")
    return MinFound(minimum, tuple(tuple(item) for item in items))


def _asked(spec: Mapping[str, object]) -> Asked:
    expected = spec.get("expected")
    if not isinstance(expected, bool):
        raise ValueError(f"expected expected to be true or false, got {expected!r}")
    return Asked(expected)


CHECK_PARSERS: dict[str, Callable[[Mapping[str, object]], Check]] = {
    "checker_clean": lambda spec: CheckerClean(_format_name(spec)),
    "max_words": lambda spec: MaxWords(_field(spec, "limit", int), _format_name(spec)),
    "numbers_from_inputs": lambda spec: NumbersFromInputs(),
    "forbidden_phrases": lambda spec: ForbiddenPhrases(_strings(spec, "phrases")),
    "contains_any": lambda spec: ContainsAny(_strings(spec, "phrases")),
    "max_hashtags": lambda spec: MaxHashtags(_field(spec, "limit", int)),
    "max_one_sentence_paragraph_share": lambda spec: MaxOneSentenceParagraphShare(
        _fraction(spec, "share")
    ),
    "min_found": _min_found,
    "asked": _asked,
}


def _parse_check(spec: object) -> Check:
    if not isinstance(spec, dict):
        raise ValueError(f"expected a check object, got {spec!r}")
    kind = spec.get("kind")
    parser = CHECK_PARSERS.get(kind) if isinstance(kind, str) else None
    if parser is None:
        raise ValueError(f"unknown check kind {kind!r}")
    return parser(spec)


def read_capped_text(path: Path) -> str:
    """The UTF-8 text of an eval file; ValueError when it is over MAX_INPUT_BYTES."""
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise ValueError(f"{path} is larger than {MAX_INPUT_BYTES} bytes")
    return path.read_text(encoding="utf-8")


def _parse_case(record: object, files_root: Path) -> EvalCase:
    if not isinstance(record, dict):
        raise ValueError(f"expected an eval object, got {record!r}")
    prompt = _field(record, "prompt", str)
    _field(record, "expected_output", str)
    texts = [prompt]
    for name in _strings(record, "files"):
        path = files_root / name
        if not path.is_file():
            raise ValueError(f"input file {path} does not exist")
        texts.append(read_capped_text(path))
    return EvalCase(
        id=_field(record, "id", int),
        expectations=_strings(record, "expectations"),
        checks=tuple(_parse_check(spec) for spec in _field(record, "checks", list)),
        input_text="\n".join(texts),
    )


def load_cases(path: Path) -> dict[int, EvalCase]:
    """Parse evals.json into cases by id; raise ValueError on any malformed field."""
    document = json.loads(read_capped_text(path))
    if not isinstance(document, dict):
        raise ValueError(f"expected {path} to hold a JSON object")
    _field(document, "skill_name", str)
    cases: dict[int, EvalCase] = {}
    for record in _field(document, "evals", list):
        parsed = _parse_case(record, path.parent)
        if parsed.id in cases:
            raise ValueError(f"duplicate eval id {parsed.id}")
        cases[parsed.id] = parsed
    return cases


def _is_one_sentence(block: str) -> bool:
    return len(SENTENCE_END.findall(block.strip())) <= 1


def _prose_blocks(text: str) -> list[str]:
    blocks = (block.strip() for block in re.split(r"\n\s*\n", text))
    return [block for block in blocks if block and not NOT_PROSE_BLOCK.match(block)]


def _phrases_found(phrases: tuple[str, ...], text: str) -> list[str]:
    lowered = text.casefold()
    return [phrase for phrase in phrases if phrase.casefold() in lowered]


def _is_cited(aliases: tuple[str, ...], text: str) -> bool:
    """Whether any alias appears as a whole identifier, arXiv version allowed."""
    # Underscores are Markdown emphasis here, so they do not extend an identifier.
    # A ".", "/" or "-" followed by a letter or digit continues a longer DOI, such
    # as a paper's within its proceedings'; one followed by anything else ends it.
    return any(
        re.search(
            rf"(?<![^\W_]){re.escape(alias)}(?:v\d+)?(?![^\W_]|[./-][^\W_])",
            text,
            re.IGNORECASE,
        )
        for alias in aliases
    )


def _checker_output(deliverable: str, *options: str) -> list[str]:
    # UTF-8 mode, because check.py reads standard input in the console's code page.
    try:
        completed = subprocess.run(  # noqa: S603  fixed interpreter and script, no shell
            [sys.executable, "-I", "-X", "utf8", str(CHECKER), "-", *options],
            input=deliverable,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=CHECKER_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise CheckerFailedError(
            f"check.py took longer than {CHECKER_TIMEOUT_SECONDS} s"
        ) from err
    if completed.returncode not in (0, 1):
        raise CheckerFailedError(
            f"check.py exited {completed.returncode}: {completed.stderr}"
        )
    return completed.stdout.splitlines()


def _checker_errors(deliverable: str, fmt: FormatName) -> list[str]:
    lines = _checker_output(deliverable, "--format", fmt)
    return [line for line in lines if CHECKER_ERROR in line]


def _word_limit_error(deliverable: str, fmt: FormatName, limit: int) -> str | None:
    lines = _checker_output(deliverable, "--format", fmt, "--max-words", str(limit))
    over = [line for line in lines if CHECKER_WORD_LIMIT in line]
    return over[0].split(CHECKER_WORD_LIMIT, 1)[1].strip() if over else None


def _unsourced_numbers(deliverable: str, input_text: str) -> list[str]:
    with tempfile.TemporaryDirectory() as scratch:
        inputs = Path(scratch) / "inputs.txt"
        inputs.write_text(input_text, encoding="utf-8")
        lines = _checker_output(deliverable, "--inputs", str(inputs))
    return sorted(
        {
            line.split(CHECKER_UNSOURCED_NUMBER, 1)[1].split()[0]
            for line in lines
            if CHECKER_UNSOURCED_NUMBER in line
        }
    )


def _listed(items: list[str]) -> str:
    return ", ".join(items[:MAX_LISTED_ITEMS]) or "none"


def _describe(check: Check) -> str:
    """The expectation text a check is reported under, AUTO_PREFIX included."""
    match check:
        case CheckerClean(fmt):
            description = f"check.py ({fmt}) reports no errors"
        case MaxWords(limit, _):
            description = f"at most {limit} words"
        case NumbersFromInputs():
            description = "every number appears in the prompt or input files"
        case ForbiddenPhrases(phrases):
            description = f"avoids: {'; '.join(phrases)}"
        case ContainsAny(phrases):
            description = f"contains one of: {'; '.join(phrases)}"
        case MaxHashtags(limit):
            description = f"at most {limit} hashtags"
        case MaxOneSentenceParagraphShare(share):
            description = f"at most {share:.0%} of prose paragraphs are one sentence"
        case MinFound(minimum, items):
            description = f"finds at least {minimum} of {len(items)} known items"
        case Asked(expected):  # pragma: no branch: mypy checks exhaustiveness
            description = (
                "asks the user before answering"
                if expected
                else "answers without asking the user"
            )
    return f"{AUTO_PREFIX}{description}"


def _short_paragraph_verdict(share: float, deliverable: str) -> tuple[bool, str]:
    blocks = _prose_blocks(deliverable)
    single = sum(_is_one_sentence(block) for block in blocks)
    measured = single / len(blocks) if blocks else 0.0
    return (
        measured <= share,
        f"{single} of {len(blocks)} prose paragraphs are one sentence",
    )


def _found_verdict(check: MinFound, deliverable: str) -> tuple[bool, str]:
    missed = [item[0] for item in check.items if not _is_cited(item, deliverable)]
    found = len(check.items) - len(missed)
    return (
        found >= check.minimum,
        f"found {found} of {len(check.items)}; missed: {'; '.join(missed) or 'none'}",
    )


def _verdict(
    check: Check, deliverable: str, input_text: str, *, questions_written: bool
) -> tuple[bool, str]:
    match check:
        case CheckerClean(fmt):
            errors = _checker_errors(deliverable, fmt)
            verdict = not errors, _listed(errors)
        case MaxWords(limit, fmt):
            over = _word_limit_error(deliverable, fmt, limit)
            verdict = over is None, over or f"within {limit} words of prose"
        case NumbersFromInputs():
            unsourced = _unsourced_numbers(deliverable, input_text)
            verdict = (
                not unsourced,
                f"not in prompt or input files: {_listed(unsourced)}",
            )
        case ForbiddenPhrases(phrases):
            found = _phrases_found(phrases, deliverable)
            verdict = not found, f"found: {_listed(found)}"
        case ContainsAny(phrases):
            found = _phrases_found(phrases, deliverable)
            verdict = bool(found), f"found: {_listed(found)}"
        case MaxHashtags(limit):
            tags = HASHTAG.findall(deliverable)
            verdict = len(tags) <= limit, f"found: {_listed(tags)}"
        case MaxOneSentenceParagraphShare(share):
            verdict = _short_paragraph_verdict(share, deliverable)
        case MinFound():
            verdict = _found_verdict(check, deliverable)
        case Asked(expected):  # pragma: no branch: mypy checks exhaustiveness
            verdict = (
                questions_written is expected,
                "questions.md written" if questions_written else "no questions.md",
            )
    return verdict


def score(
    check: Check, deliverable: str, input_text: str, *, questions_written: bool = False
) -> Expectation:
    """Decide one check against the deliverable text and whether the run asked."""
    passed, evidence = _verdict(
        check, deliverable, input_text, questions_written=questions_written
    )
    return Expectation(_describe(check), passed, evidence)


def found_count(expectations: Iterable[object]) -> int | None:
    """The most known items any min_found check of a graded run found.

    None when the run has no min_found check; 0 for a run with no deliverable.
    ValueError when such a check's evidence is not what this module writes.
    """
    counts = []
    for entry in expectations:
        if not isinstance(entry, dict) or not FOUND_TEXT.fullmatch(
            str(entry.get("text"))
        ):
            continue
        evidence = str(entry.get("evidence"))
        found = FOUND_EVIDENCE.match(evidence)
        if found is None and evidence != MISSING_DELIVERABLE:
            raise ValueError(
                f"expected a found count in the evidence, got {evidence!r}"
            )
        counts.append(int(found.group(1)) if found else 0)
    return max(counts, default=None)


def known_count(expectations: Iterable[object]) -> int | None:
    """The most known items any min_found check of a graded run lists, or None."""
    counts = [
        int(known.group(1))
        for entry in expectations
        if isinstance(entry, dict)
        and (known := FOUND_TEXT.fullmatch(str(entry.get("text"))))
    ]
    return max(counts, default=None)


def _grade_run(run_dir: Path, cases: Mapping[int, EvalCase]) -> list[Expectation]:
    """Score every check of the run's eval; a missing deliverable fails them all."""
    metadata_path = run_dir.parent / "eval_metadata.json"
    metadata = json.loads(read_capped_text(metadata_path))
    if not isinstance(metadata, dict):
        raise ValueError(f"expected {metadata_path} to hold a JSON object")
    eval_id = _field(metadata, "eval_id", int)
    if eval_id not in cases:
        raise ValueError(
            f"eval_id {eval_id!r} in {run_dir.parent} is not in the eval set"
        )
    case = cases[eval_id]
    deliverable_path = run_dir / DELIVERABLE
    if not deliverable_path.is_file():
        return [
            Expectation(_describe(check), False, MISSING_DELIVERABLE)
            for check in case.checks
        ]
    deliverable = read_capped_text(deliverable_path)
    asked = (run_dir / QUESTIONS).is_file()
    return [
        score(check, deliverable, case.input_text, questions_written=asked)
        for check in case.checks
    ]


def _merged_grading(
    existing: dict[str, object], scored: list[Expectation]
) -> dict[str, object]:
    """Swap in the automatic expectations and recount the summary."""
    kept = [
        entry
        for entry in _field(existing, "expectations", list)
        if not (
            isinstance(entry, dict)
            and str(entry.get("text", "")).startswith(AUTO_PREFIX)
        )
    ]
    expectations = kept + [
        {"text": item.text, "passed": item.passed, "evidence": item.evidence}
        for item in scored
    ]
    passed = sum(
        1
        for entry in expectations
        if isinstance(entry, dict) and entry.get("passed") is True
    )
    total = len(expectations)
    summary = {
        "passed": passed,
        "failed": total - passed,
        "total": total,
        "pass_rate": round(passed / total, 2) if total else 0.0,
    }
    return {**existing, "expectations": expectations, "summary": summary}


def _existing_grading(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"expectations": []}
    existing = json.loads(read_capped_text(path))
    if not isinstance(existing, dict):
        raise ValueError(f"expected {path} to hold a JSON object")
    return existing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Score eval runs' programmatic checks."
    )
    parser.add_argument(
        "run_dirs", nargs="+", type=Path, help="run directories to grade"
    )
    parser.add_argument(
        "--evals", type=Path, default=DEFAULT_EVALS, help="the eval set"
    )
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.evals)
        for run_dir in args.run_dirs:
            grading_path = run_dir / "grading.json"
            grading = _merged_grading(
                _existing_grading(grading_path), _grade_run(run_dir, cases)
            )
            grading_path.write_text(
                json.dumps(grading, indent=2) + "\n", encoding="utf-8"
            )
            summary = cast(dict[str, int], grading["summary"])
            print(f"{run_dir}: {summary['passed']} of {summary['total']} passed")
    except (OSError, ValueError, CheckerFailedError) as err:
        print(f"cannot grade: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())  # pragma: no cover: entry point; main is tested directly
