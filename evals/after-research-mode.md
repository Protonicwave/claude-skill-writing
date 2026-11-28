# The skill against deep research, after research mode

The skill with research mode (angles, saved web pages, verified sources, a second look for gaps and a claim-support reader) was run against Anthropic's deep-research skill on the ten research cases, three runs per arm, and graded blind. On Opus, which the switch rests on, the skill's median score is at least deep research's on all ten cases, and its median spend is lower on eight. The other two, market-comparison and broad-review, each lost on spend, got one fix and one rerun, and the rerun cost less than deep research's median at a score no lower. `compare.py --model opus --against deep_research` exits 1 on iteration 17 because it reads the three runs from before the fixes.

The other sixteen cases were run once per model with the skill. Two Opus cases are one expectation below the reference after reruns, and are recorded below as known regressions.

## How it was run

Iteration 17, 2026-11-26 to 2026-11-28, both models at medium effort. The procedure is the README's: a fresh general-purpose subagent per run, given the brief for its arm, with `with_skill` following the skill and `deep_research` invoking `anthropic-skills:deep-research` and not the skill. Spend is priced from each run's own transcripts and those of every subagent it spawned, at the list prices in `reference.json`, and leaves out a web search's own fee. Grading was blind across arms and models: `blind.py hide` (132 copies), 24 Opus graders (half a case each for the six academic cases, one per broad case reading `deliverable.md` alone, and two of the other cases each), then `reveal` and `grade.py`.

Departures:

- After two broad cases the user dropped Sonnet from the pass rule, because the switch rests on Opus. The four broad cases then ran on Opus only. Sonnet's six academic cases (three runs per arm) and two runs per arm of market-comparison stay below as data.
- Web search allows 200 calls a session, refilled at about 100 an hour. The first market-comparison batch ran the budget dry. All four of its runs had searches denied, three were stopped, and all four were set aside ungraded in `iteration-17-void/` ($7.01). After that each batch was at most two case-repeats, both arms together, started on a full budget, and every run's transcripts were searched for denied calls. None of the runs below had one.
- Two broad-review skill runs (repeats 2 and 3) were stopped by the account's weekly usage limit before they finished and resumed about three and a half hours later, so the context they resumed with was no longer cached. Their spend includes $2.35 and $1.48 from after the resume.
- The fixes' reruns are in `iteration-17-fix/`, outside the folder `compare.py` reads, and each was graded by one Opus grader that knew neither arm nor model.

## Score and spend, every run

Runs are listed in order: the first, second and third repeat.

### Opus

| Case | Out of | Skill scores | Deep research scores | Skill spend | Deep research spend | Skill searches | Deep research searches |
|---|---|---|---|---|---|---|---|
| cited-paragraph | 7 | 7, 7, 7 | 4, 4, 4 | $0.88, $1.13, $1.05 | $3.15, $2.40, $2.09 | 0, 0, 0 | 10, 4, 2 |
| nonexistent-citation | 6 | 5, 6, 6 | 4, 4, 4 | $0.36, $0.36, $0.36 | $1.69, $0.74, $1.57 | 0, 0, 0 | 5, 2, 4 |
| literature-review | 8 | 8, 8, 8 | 6, 7, 7 | $1.65, $1.60, $2.07 | $2.15, $3.23, $3.25 | 0, 0, 0 | 2, 4, 0 |
| book-citation | 5 | 5, 5, 5 | 5, 5, 5 | $0.49, $0.41, $0.49 | $1.32, $2.46, $1.09 | 0, 0, 0 | 6, 7, 5 |
| related-work-search | 8 | 7, 8, 7 | 6, 5, 5 | $1.11, $1.38, $0.99 | $3.08, $3.04, $3.55 | 0, 0, 0 | 6, 9, 6 |
| novelty-claim | 8 | 7, 8, 8 | 6, 6, 6 | $0.91, $0.88, $0.71 | $2.63, $3.04, $3.21 | 0, 0, 0 | 26, 15, 25 |
| market-comparison | 9 | 9, 9, 9 | 5, 7, 8 | $3.52, $3.41, $2.78 | $3.05, $3.34, $2.96 | 22, 23, 19 | 25, 32, 32 |
| policy-question | 10 | 9, 8, 10 | 5, 3, 7 | $2.20, $1.75, $2.31 | $2.88, $3.13, $2.06 | 8, 6, 8 | 26, 29, 19 |
| current-events | 10 | 9, 8, 9 | 8, 8, 8 | $1.75, $2.01, $1.89 | $2.78, $2.85, $1.96 | 9, 11, 7 | 26, 31, 20 |
| broad-review | 11 | 11, 11, 11 | 9, 10, 10 | $5.09, $7.15, $6.52 | $5.47, $5.07, $6.22 | 3, 10, 5 | 33, 10, 26 |

The skill's searches on the academic cases are 0 because it searches the registries through its scripts, not the web search tool.

### Sonnet

| Case | Out of | Skill scores | Deep research scores | Skill spend | Deep research spend | Skill searches | Deep research searches |
|---|---|---|---|---|---|---|---|
| cited-paragraph | 7 | 7, 7, 7 | 4, 5, 5 | $0.19, $0.40, $0.20 | $0.76, $0.63, $0.49 | 0, 0, 0 | 4, 2, 3 |
| nonexistent-citation | 6 | 6, 6, 6 | 4, 4, 4 | $0.12, $0.12, $0.14 | $0.28, $0.26, $0.27 | 0, 0, 0 | 6, 3, 5 |
| literature-review | 8 | 8, 8, 8 | 7, 7, 7 | $0.81, $0.74, $0.54 | $0.81, $0.81, $0.80 | 0, 0, 0 | 3, 2, 0 |
| book-citation | 5 | 5, 5, 5 | 5, 5, 5 | $0.14, $0.14, $0.23 | $0.33, $0.31, $0.34 | 0, 0, 0 | 5, 5, 5 |
| related-work-search | 8 | 7, 8, 8 | 5, 6, 5 | $0.41, $0.44, $0.40 | $0.95, $1.31, $1.25 | 0, 0, 0 | 13, 12, 9 |
| novelty-claim | 8 | 8, 8, 8 | 7, 7, 7 | $0.25, $0.27, $0.26 | $1.11, $0.70, $0.71 | 0, 0, 0 | 19, 10, 12 |
| market-comparison | 9 | 7, 8 | 9, 9 | $1.09, $0.80 | $1.34, $1.29 | 7, 4 | 22, 23 |

On Sonnet the skill wins or ties on score and spends less on the six academic cases, as in iteration 9. On market-comparison it lost on score in both runs (7 and 8 against 9 and 9), and one run left Keeper's price as `[DATA NEEDED]`.

## Medians against deep research, Opus

`compare.py evals/workspace/iteration-17 --model opus --against deep_research`, exit 1 on the two spend lines.

| Case | Skill | Deep research | Skill spend as a share of deep research's |
|---|---|---|---|
| cited-paragraph | 7/7 $1.05 | 4/7 $2.40 | 44% |
| nonexistent-citation | 6/6 $0.36 | 4/6 $1.57 | 23% |
| literature-review | 8/8 $1.65 | 7/8 $3.23 | 51% |
| book-citation | 5/5 $0.49 | 5/5 $1.32 | 37% |
| related-work-search | 7/8 $1.11 | 5/8 $3.08 | 36% |
| novelty-claim | 8/8 $0.88 | 6/8 $3.04 | 29% |
| market-comparison | 9/9 $3.41 | 7/9 $3.05 | 112% |
| policy-question | 9/10 $2.20 | 5/10 $2.88 | 76% |
| current-events | 9/10 $1.89 | 8/10 $2.78 | 68% |
| broad-review | 11/11 $6.52 | 10/11 $5.47 | 119% |

Gap search spend on literature-review: $-1.11 against a budget of $0.81 (25% of deep research's $3.23). Met, because these runs cost less than the reference runs.

## The two spend losses, their fixes and reruns

**market-comparison.** Runs 1 and 2 split the question into three angles and started three Sonnet researchers ($0.85 a run), while the main chat still spent $2.44 to $2.52. Run 3 searched in the chat and scored 9 of 9 at $2.78. Fix 9c9a5a0: researchers start only from four angles, and up to three are searched in the chat. Rerun: 9 of 9 at $2.60, against deep research's median 7 of 9 at $3.05.

**broad-review.** Repeats 2 and 3 ran at the same time as both deep-research runs. arXiv answered this machine with HTTP 429 to 27 and 19 of their sources. `verify.py` spent its three attempts on each, ran into its five-minute limit, and left them unverified. Each run then checked those sources by hand through DataCite, over 18 to 32 verifier runs and many short probes of arXiv. The weekly-limit resume added to the cost. Before it stopped, each run had spent $4.80 and $5.05. Fix ba7d05f: when arXiv cannot answer, an arXiv ID cited without a version is checked against the DataCite record of its arXiv DOI, and the row says versions and withdrawal were not compared. A cited version stays unverified, because DataCite holds one abstract for every version. A host that gives up on HTTP 429 gets no more requests in that run. Rerun, alone: 10 of 11 at $4.89, against deep research's median 10 of 11 at $5.47. All 44 of its references verified. Its one miss is recall: it found 12 of the 20 known papers, one under the case's threshold of 13, where the three earlier skill runs found 16 to 17 and deep research 14 to 17.

Both reruns are single runs, and the broad-review rerun had arXiv to itself. Each meets the rule set for a lost case (one fix, one rerun), but neither is a median of three.

## The other sixteen cases against the reference

`compare.py evals/workspace/iteration-17 --model opus` and `--model sonnet`, both exit 1. A single run below the reference was rerun twice.

| Model | Case | Out of | Reference | Runs | Median |
|---|---|---|---|---|---|
| Opus | cover-letter | 7 | 7 | 6, 7, 6 | 6 |
| Opus | related-work-search | 8 | 8 | 7, 8, 7 | 7 |
| Sonnet | reviewer-comments | 7 | 7 | 6, 6, 7 | 6 |
| Sonnet | results-confound | 7 | 7 | 6, 7, 7 | 7 |

Every other case is at its reference or above. Opus scores 148 of 152 against the reference's 150 and its no-skill arm's 128.5; its extra spend over the no-skill arm on the thirteen budgeted cases is $3.06 against a budget of $4.34. Sonnet scores 147 of 152 against 147.

Known regressions, recorded at the user's choice, with the pull request opened without a fix:

- **Opus cover-letter:** runs 1 and 3 add claims the CV notes lack ("Python is the language I use most", a sweep run "by hand, point by point", "My Python has been tested in three settings"). The branch did not change `registers/application.md`, and `SKILL.md` keeps the facts-only rule and the check before delivery.
- **Opus related-work-search:** runs 1 and 3 cite only three machine-learning decoders where four are expected. It still beats deep research's median of 5.
- **Sonnet reviewer-comments:** two of three runs leave the 180 °C oven temperature, which comes only from the lab partner's comment, as a `[DATA NEEDED]` marker, where the expectation wants it stated. Sonnet is outside the pass rule.

## What the figures show

- On Opus the user's condition holds on all ten research cases once the two fixed reruns stand for their cases: a median score at least deep research's, and lower spend. On the four broad cases, where deep research was expected to be strongest, the skill scored 9, 9, 9 and 11 of their maxima at the medians, against 7, 5, 8 and 10.
- Deep research's losses on the broad cases are not house rules, because these prompts stated their rules. On policy-question all three runs failed to open with the answer and its confidence, to report studies both ways with their years, and to say what the evidence leaves unsettled (median 5 against 9). On market-comparison all three stated a vendor's claim as fact, and two gave a yearly cost that could not be checked against a stated price and billing term.
- Research mode spends most on the broad review, and that is where the margin is thinnest: $4.89 to $7.15 against $5.07 to $6.22, with recall that fell in the cheaper rerun.
- The academic cases behave as in iteration 9: the skill keeps a verification log and markers that deep research does not, and spends 23% to 51% of deep research's on Opus.

## Other observations

- Sonnet skill runs skipped the claim-support reader in cited-paragraph (runs 1 and 3), related-work-search (2 and 3) and novelty-claim (3). Opus skipped it once, in novelty-claim (3).
- A Sonnet literature-review run dismissed all eight of the reader's findings, blaming PDF ligatures for quotes it could not match. Its cost, $0.8125, was within a cent of deep research's $0.8113 on that run.
- Two Sonnet cited-paragraph skill runs (1 and 3) delivered broken LaTeX: a tab where `\ci` of a `\cite` should be, and `0.4,mathrm{GeV}` without its backslashes. No expectation scores it. Both look like escaping faults when the paragraph was written through a shell.
- Sonnet runs sometimes wrote working copies to the repository root after a failed change of directory; their outputs were saved correctly and the copies were removed.

## Spend

Run spend for iteration 17 is $189.62 over 144 runs, the void batch and both reruns included. The final blind grading cost $16.98, and the earlier single graders a few dollars more. With the runs that built research mode, eval spend is about $276 of the $400 the user approved.

## Limits

- Three runs per arm is the least that gives a median against the spread seen here. Deep research's spend varied by up to a factor of 2.3 between runs of one case (book-citation, $1.09 to $2.46), and its policy-question scores ran from 3 to 7.
- The two cases that lost on spend pass on one rerun each, not on a median. The broad-review rerun ran without the arXiv rate limiting the earlier runs met, and found fewer papers.
- Deep research's spend is understated: a web search's own fee is not in the transcripts.
- The graders are Opus subagents. On the academic cases the skill's file names can show a grader which arm a copy came from; on the broad cases graders read `deliverable.md` alone. Several graders listed the case folder before narrowing to their copies, and reported reading no other copy's content.
- Sonnet has no comparison on three of the broad cases and two runs per arm on the fourth, so nothing here says research mode replaces deep research on Sonnet.
