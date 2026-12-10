# Style meter, before any change to the skill

Measured on 10 December 2026, before the meter or any rule was added. The function-word gap between the skill's drafts and human writing survives genre matching, so the meter goes ahead on both features. In the report register the skill's median draft has 40.7% function words, against a human 25th percentile of 43.0 and a median of 45.4. Its sentence-length spread, 0.53, is already above the human median of 0.49. Flat rhythm is a problem only in lay summaries, newsletter posts and one revision case.

No eval was run. Every figure comes from drafts already saved in `evals/workspace` and from the corpora below.

## How the features are measured

`check.py` gained a `style` function, and `evals/style.py` uses it for human texts and drafts alike, so the ranges and the linter's meter measure the same thing.

- Function words: the share of words in a fixed list of 198 closed-class words (articles, pronouns, prepositions, conjunctions, auxiliaries, modals, and a few adverbs such as not, there and when). Discourse adverbs such as however, therefore and thus are left out, because generated text overuses them and a meter that counted them would reward the habit.
- Sentence-length spread: the standard deviation of sentence length divided by its mean, over all sentences in the text, using `check.py`'s sentence splitter.
- Both are computed on running prose only. Headings, list items, tables, figures, footnotes, quotations, maths, code, gap markers and a draft's reference list are left out. Texts under 150 words are not scored.

These choices differ from the 10 December check, which used 20 function words, kept list items and reference lists, and split sentences on full stops alone. Its percentages are therefore not comparable with these. Two changes matter:

- List items in BAWE are often fragments, such as a list of variables or apparatus. Counting them as sentences raised the human report spread from 0.49 to 0.53. Leaving them out on both sides is the fairer comparison.
- Several drafts end with a reference list, and BAWE keeps its bibliographies outside the text body. Some deliverables are LaTeX saved under a `.md` name, so `style.py` reads a draft as LaTeX when it uses `\cite` or similar commands, and `\cite{...}` is not counted as words. Cutting the lists and reading LaTeX as LaTeX moved literature-review from 39.7% to 41.6% and related-work-search from 33.2% to 35.9%. With its list kept, book-citation scored 31.4%; without it, the paragraph is under 60 words.

## Human ranges

`writing/style_ranges.json`, built by `style.py ranges`. Each BAWE range uses texts by writers whose first language is English, from physics and computer science when those give at least 30 texts and otherwise from the whole physical sciences group.

| Register | Texts | Function words, % (25th, 50th, 75th) | Spread (25th, 50th, 75th) |
|---|---|---|---|
| report and lab book | 139: BAWE physical sciences, methodology recounts and research reports | 43.0, 45.4, 47.5 | 0.43, 0.49, 0.55 |
| essay | 31: BAWE physics and computer science, essays and critiques | 47.7, 48.5, 50.1 | 0.41, 0.45, 0.49 |
| explainer | 162: BAWE physical sciences explanations (42), eLife digests (60), PLOS Computational Biology author summaries (60) | 41.4, 43.8, 46.4 | 0.28, 0.34, 0.40 |

Physics and computer science give only 27 methodology recounts and research reports, so the report range is widened. On those 27 alone, function words run higher (25th percentile 46.3), so the wider range is the more lenient one.

The lay summaries are licensed CC BY. `evals/fetch_lay.py` takes the first 60 of at least 150 words from each journal, published 2015 to 2019, so none postdates AI tools. They are saved to `lay-summaries.jsonl` at the repo root, which git ignores. Their rhythm is even: a median spread of 0.31 for eLife and 0.32 for PLOS, against 0.44 for BAWE explanations. Edited lay summaries vary sentence length little, so the explainer floor for spread is 0.28.

Messages, applications, posts, decisions and research reports have no range. The first three have no counterpart in BAWE. Decisions (options appraisals and recommendation emails) and research mode were not matched to any BAWE genre, so they are silent too.

### Checked against the exemplars

`style.py exemplars` scores the 19 quoted passages in `writing/exemplars.md`, published human prose from Turing, Shannon, Feynman and others. Pooled, they have 53.0% function words and a spread of 0.50. On function words, 17 of 19 passages sit at or above the report floor of 43.0, 19 of 19 at or above the explainer floor, and 16 of 19 at or above the essay floor. Most exemplars fall inside or above the ranges, so the ranges are not set wrong.

## Baseline from saved drafts

`style.py compare`, Opus, with the skill: iterations 9 and 15, and iteration 18, which is the skill as merged in PR #10. Without the skill: iterations 5 and 9.

| Arm | Drafts scored | Report function words | Report spread | Explainer function words | Explainer spread |
|---|---|---|---|---|---|
| Skill, iterations 9 and 15 | 22 of 38 | 40.4 (16) | 0.56 | 42.3 (2) | 0.25 |
| Skill, iteration 18 | 41 of 53 | 41.2 (7) | 0.46 | 42.6 (1) | 0.40 |
| Skill, all three | 63 of 91 | 40.7 (23) | 0.53 | 42.6 (3) | 0.27 |
| No skill, iterations 5 and 9 | 19 of 29 | 38.7 (14) | 0.55 | 41.4 (1) | 0.36 |
| Budget (human 25th percentile) | | 43.0 | 0.43 | 41.4 | 0.28 |

Figures are medians, with the number of drafts in brackets. The skill fails the report function-word budget in every set, and the explainer spread budget on the older lay summaries. It passes the rest. No essay or lab-book draft reaches 150 words: the only lab-book case, voice-match, writes a shorter entry.

Per case, with the skill (all three iterations):

| Case | Register | Drafts | Function words, % | Spread |
|---|---|---|---|---|
| related-work-search | report | 4 | 35.9 | 0.52 |
| data-gap | report | 3 | 38.6 | 0.58 |
| results-confound | report | 1 | 39.8 | 0.53 |
| novelty-claim | report | 4 | 40.7 | 0.52 |
| literature-review | report | 4 | 41.6 | 0.59 |
| lay-summary-limit | explainer | 3 | 42.6 | 0.27 |
| rubric-methods | report | 3 | 44.0 | 0.45 |
| cited-paragraph | report | 4 | 44.6 | 0.52 |
| newsletter-defaults | post (silent) | 5 | 44.8 | 0.33 |
| cover-letter | application (silent) | 3 | 45.4 | 0.59 |

The research cases, which are silent, sit lowest of all: 32 to 43% function words, median about 36%.

## Genre matched, case by case

`style.py sections` compares each report case with the sections of BAWE physical sciences texts that do the same job, found from the section heading: a methods case with sections headed Method, Procedure or Experimental, a results case with Results, and so on. A heading that names two jobs ("Results and discussion") is left out. Paragraph-length cases are short, so drafts are scored here from 60 words; human sections keep the 150-word minimum.

| Case | Section | Skill, % (drafts) | No skill, % (drafts) | Human median (middle half) | Skill spread | Human spread median (middle half) |
|---|---|---|---|---|---|---|
| related-work-search | background (62) | 35.9 (4) | 32.5 (3) | 45.9 (44.5 to 47.9) | 0.52 | 0.50 (0.41 to 0.61) |
| data-gap | results (53) | 38.6 (3) | 40.5 (1) | 44.7 (42.1 to 48.0) | 0.58 | 0.47 (0.37 to 0.55) |
| results-confound | discussion (101) | 39.8 (1) | 48.0 (1) | 46.6 (43.8 to 49.7) | 0.53 | 0.43 (0.37 to 0.50) |
| reviewer-comments | results (53) | 40.2 (3) | 38.5 (1) | 44.7 (42.1 to 48.0) | 0.20 | 0.47 (0.37 to 0.55) |
| novelty-claim | introduction (123) | 40.7 (4) | 39.7 (3) | 46.4 (43.5 to 48.6) | 0.52 | 0.42 (0.37 to 0.50) |
| literature-review | background (62) | 41.6 (4) | 29.3 (2) | 45.9 (44.5 to 47.9) | 0.59 | 0.50 (0.41 to 0.61) |
| rubric-methods | method (99) | 44.0 (3) | 40.7 (2) | 44.8 (41.6 to 48.3) | 0.45 | 0.43 (0.37 to 0.50) |
| cited-paragraph | discussion (101) | 44.6 (4) | 38.7 (2) | 46.6 (43.8 to 49.7) | 0.52 | 0.43 (0.37 to 0.50) |
| trivial-edit | conclusion (87) | 46.0 (1) | 46.0 (1) | 47.0 (44.9 to 50.5) | 0.30 | 0.36 (0.30 to 0.43) |
| rubric-conflict | summary (56) | 48.7 (2) | 49.4 (1) | 44.7 (42.1 to 48.8) | 0.51 | 0.34 (0.28 to 0.41) |

Human section counts are in brackets in the second column. Book-citation, nonexistent-citation and rewrite-student-text have no draft of 60 words or more.

With genre held fixed, six of the ten skill cases sit below the human 25th percentile for their section, by 2 to 9 points. The methods and discussion paragraphs sit inside the human range, and the executive summary sits at its top. Trivial-edit changes one phrase of the student's text, so it measures the student, not the skill. The gap is therefore not an artefact of genre, so the meter keeps the function-word feature.

The 10 December check put the methods case at 30.0% against a human 36.2%. With this list and with list items left out, the methods case is at 44.0% against a section median of 44.8, inside the human range. The gap sits in results, introductions, background and related work, not in methods.

On rhythm, the skill's report drafts vary sentence length more than human sections, not less. The flat cases are reviewer-comments (0.20), the older lay summaries (0.25) and the newsletter post (0.33). Rhythm guidance should aim at those three, not at reports in general.

## For the meter and the final run

- The meter reads `writing/style_ranges.json`. The report floor for function words is 43.0, which the skill's median draft misses by 2.3 points. The rhythm floor for reports, 0.43, sits above the linter's current document threshold of 0.35, so the threshold rises for reports. The explainer floor, 0.28, sits below it, because edited lay summaries are even in rhythm. The meter should take the higher of the two, so the lay-summary case keeps its present protection.
- The meter scores only drafts of 150 words or more, so in the final run the report budget rests on about seven drafts: data-gap, literature-review, novelty-claim, related-work-search, results-confound, rubric-methods and cited-paragraph. Lay-summary-limit, with three runs, is the only explainer case.
- Research mode's drafts have the lowest function-word share of all, about 36%, and have no range. This work leaves `research.md` alone, so this is recorded, not acted on.

## Reproducing

```
uv run python evals/fetch_lay.py lay-summaries.jsonl
uv run python evals/style.py ranges 2539/download --lay lay-summaries.jsonl --out writing/style_ranges.json
uv run python evals/style.py exemplars writing/exemplars.md --ranges writing/style_ranges.json
uv run python evals/style.py compare evals/workspace/iteration-9 evals/workspace/iteration-15 evals/workspace/iteration-18 --ranges writing/style_ranges.json --by-case
uv run python evals/style.py compare evals/workspace/iteration-5 evals/workspace/iteration-9 --arm without_skill --ranges writing/style_ranges.json --by-case
uv run python evals/style.py sections 2539/download evals/workspace/iteration-9 evals/workspace/iteration-15 evals/workspace/iteration-18 --min-words 60
uv run python evals/style.py sections 2539/download evals/workspace/iteration-5 evals/workspace/iteration-9 --arm without_skill --min-words 60
```

`compare` exits 1 when a register's median falls below its floor, so the first `compare` exits 1 today.

The data in this study come from the British Academic Written English (BAWE) corpus, which was developed at the Universities of Warwick, Reading and Oxford Brookes under the directorship of Hilary Nesi and Sheena Gardner (formerly of the Centre for Applied Linguistics [previously called CELTE], Warwick), Paul Thompson (Department of Applied Linguistics, Reading) and Paul Wickens (Westminster Institute of Education, Oxford Brookes), with funding from the ESRC (RES-000-23-0800).
