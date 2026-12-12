"""Score drafts and human texts with Fast-DetectGPT, for evals only.

Usage:
    detect.py BAWE_DIR DIR [DIR ...] [--model M] [--arm A] [--scoring-model NAME]
              [--per-set N] [--max-tokens N]

Fast-DetectGPT (Bao et al., ICLR 2024) asks how much more predictable each
token of a text is to a language model than the tokens the model would itself
sample there. Its analytic criterion, with one model as both scorer and
sampler, is

    (sum of log p(token) - sum of E[log p]) / sqrt(sum of Var[log p])

over the text's tokens, where the expectation and variance are taken over
the model's own next-token distribution. Machine text scores high.

The script draws two sets of N texts (default 50) from BAWE's physical
sciences methodology recounts and research reports by first-language English
writers: alternate texts in file order go to calibration and to held-out. The
threshold is the calibration score at the 95th percentile, so at most 5% of
calibration texts lie above it (4% of 50, since no text lies above its own
score), and the report prints the share; the held-out flagged share is the
false-positive rate. It then scores each draft's running prose, as
check.py's style function reads it, and prints the median score and the
share flagged per case. A score is evidence, not a target: the skill never
runs this.

Needs the detect dependency group: uv run --group detect python evals/detect.py
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

# check.py ships with the skill and cannot import from evals, so evals reach it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "writing" / "scripts"))
from check import Format, prose_body, running_text, style
from style import (
    REGISTER_GENRES,
    Draft,
    bawe_texts,
    body_paragraphs,
    draft_format,
    drafts,
    genre_families,
)

# The per-token figures a model gives: log p of the actual token, and the mean
# and variance of log p under the model's own next-token distribution.
TokenStatistics = tuple[float, float, float]
Scorer = Callable[[str], list[TokenStatistics]]
FALSE_POSITIVE_TARGET = 0.05
DEFAULT_SCORING_MODEL = "EleutherAI/gpt-neo-1.3B"


def criterion(statistics_: Sequence[TokenStatistics]) -> float:
    """Fast-DetectGPT's analytic sampling discrepancy."""
    observed = sum(s[0] for s in statistics_)
    expected = sum(s[1] for s in statistics_)
    variance = sum(s[2] for s in statistics_)
    return (observed - expected) / math.sqrt(variance)


def threshold(
    scores: list[float], false_positives: float = FALSE_POSITIVE_TARGET
) -> float:
    """The score above which `false_positives` of these human texts lie."""
    ordered = sorted(scores)
    return ordered[
        min(len(ordered) - 1, math.ceil((1 - false_positives) * len(ordered)) - 1)
    ]


def flagged(scores: list[float], cut: float) -> float:
    return sum(score > cut for score in scores) / len(scores)


def running_prose(text: str, fmt: Format) -> str | None:
    """The draft's running prose as the style meter reads it, or None when it is
    too short to score."""
    body = prose_body(text, fmt)
    if style(body) is None:
        return None
    return "\n\n".join(running_text(body))


def human_sets(root: Path, per_set: int) -> tuple[list[str], list[str]]:
    """Calibration and held-out BAWE texts, alternate texts in file order."""
    genres = REGISTER_GENRES["report"]
    texts = []
    for meta, body in bawe_texts(root):
        families = genre_families(meta.get("genre family", ""))
        if meta.get("disciplinary group") == "PS" and families and families <= genres:
            prose = body_paragraphs(body)
            if style(prose) is not None:
                texts.append("\n\n".join(running_text(prose)))
    calibration, held_out = texts[0::2][:per_set], texts[1::2][:per_set]
    if len(held_out) < per_set:
        raise ValueError(f"only {len(held_out)} held-out texts, fewer than {per_set}")
    return calibration, held_out


def report(
    scorer: Scorer, calibration: list[str], held_out: list[str], found: list[Draft]
) -> list[str]:
    def score(text: str) -> float:
        return criterion(scorer(text))

    calibration_scores = [score(t) for t in calibration]
    cut = threshold(calibration_scores)
    held_out_scores = [score(t) for t in held_out]
    lines = [
        f"human calibration: {len(calibration)} texts, median"
        f" {statistics.median(calibration_scores):.2f}, threshold {cut:.2f},"
        f" flagged {flagged(calibration_scores, cut):.0%}",
        f"human held-out: {len(held_out)} texts, median"
        f" {statistics.median(held_out_scores):.2f},"
        f" false-positive rate {flagged(held_out_scores, cut):.0%}",
    ]
    by_case: dict[str, list[float]] = {}
    for draft in found:
        text = draft.path.read_text(encoding="utf-8")
        if (prose := running_prose(text, draft_format(text))) is not None:
            by_case.setdefault(draft.case, []).append(score(prose))
    every = [s for scores in by_case.values() for s in scores]
    if every:
        lines.append(
            f"drafts: {len(every)}, median {statistics.median(every):.2f},"
            f" flagged {flagged(every, cut):.0%}"
        )
    for case, scores in sorted(by_case.items()):
        lines.append(
            f"  {case}: {len(scores)} drafts, median {statistics.median(scores):.2f},"
            f" flagged {flagged(scores, cut):.0%}"
        )
    return lines


def model_scorer(
    name: str, max_tokens: int
) -> Scorer:  # pragma: no cover - loads torch and a model; criterion is tested
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(name)
    # Typed as Any: transformers' model classes are only partly annotated.
    model: Any = AutoModelForCausalLM.from_pretrained(name)
    model.eval()

    def scorer(text: str) -> list[TokenStatistics]:
        ids = tokenizer(text, return_tensors="pt").input_ids[:, :max_tokens]
        with torch.no_grad():
            logits = model(ids).logits[0, :-1]
        labels = ids[0, 1:]
        log_probs = torch.log_softmax(logits.float(), dim=-1)
        probs = log_probs.exp()
        observed = log_probs.gather(-1, labels.unsqueeze(-1)).squeeze(-1)
        mean = (probs * log_probs).sum(-1)
        variance = (probs * log_probs.square()).sum(-1) - mean.square()
        return list(
            zip(observed.tolist(), mean.tolist(), variance.tolist(), strict=True)
        )

    return scorer


def main(argv: list[str] | None = None, scorer: Scorer | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bawe", type=Path)
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--model", default="opus")
    parser.add_argument("--arm", default="with_skill")
    parser.add_argument("--scoring-model", default=DEFAULT_SCORING_MODEL)
    parser.add_argument("--per-set", type=int, default=50)
    parser.add_argument("--max-tokens", type=int, default=512)
    args = parser.parse_args(argv)
    try:
        calibration, held_out = human_sets(args.bawe, args.per_set)
    except (OSError, ValueError) as error:
        print(f"detect.py: {error}", file=sys.stderr)
        return 2
    found = drafts(args.dirs, args.model, args.arm)
    if not found:
        print(
            f"no {args.arm} drafts for {args.model} in the given folders",
            file=sys.stderr,
        )
        return 2
    scorer = scorer or model_scorer(args.scoring_model, args.max_tokens)
    started = time.perf_counter()
    lines = report(scorer, calibration, held_out, found)
    print(f"scoring model {args.scoring_model}, up to {args.max_tokens} tokens a text")
    print("\n".join(lines))
    print(f"{time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":  # pragma: no cover - entry point only
    sys.exit(main())
