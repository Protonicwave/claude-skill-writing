# Style meter, after the change

Run on 11 December 2026 on Opus 5.5 at medium effort, in `evals/workspace/iteration-19`. The skill scores 151 of 152 on the 22 writing cases, against a reference of 150 and a no-skill arm of 128.5, and its extra spend over the no-skill arm on the 13 budgeted cases is $3.58, within the $4.34 budget. Lay summaries now sit inside the human range on both features. Report drafts moved from 40.7% function words to 42.8%, still just under the human 25th percentile of 43.0%. Total eval spend was $34.19 of the $35 cap.

## What changed in the skill

- `check.py --register` reads `style_ranges.json` and warns when a draft of 150 words or more has a smaller share of function words than three quarters of human texts of its kind, and gives the document-rhythm warning against the register's human 25th percentile, measured on the running prose. It also errors on invisible characters such as zero-width spaces.
- Each register names its reader. `tells.md` and `clarity.md` ask for relations spelled out in words instead of noun stacks, and say never to pad or split sentences to move the number.
- `voice-profile.md` holds the student's own voice, from a paired-paragraph session, and applies when no sample of the student's writing is given.

## How it was run

One run per case on the 22 writing cases, three runs from the start for lay-summary-limit and voice-match, and one run each on research cases 23 (market-comparison) and 32 (muon-g2) as spot checks. Every run was graded blind by an Opus subagent per case, as the README describes, then scored with `grade.py` and compared with `compare.py`. A case below its reference was rerun three times after its cause was found and fixed; the median of those three counts, and the runs that came before each fix are kept in `iteration-19-before-fix` for the record.

## Against the reference

The first pass scored 148 of 152, with three cases below reference. Each traced to a rule added in this work, and each was fixed and rerun:

| Case | First pass | Cause | Fix | After |
|---|---|---|---|---|
| lay-summary-limit | 5 of 7 (three runs) | Glossing four terms inside the 200-word limit pushed out the sentence saying the figures came from a simulation, in all three runs. | `registers/explainer.md`: a result from a model says so in a sentence of its own, and glosses are cut before it. | 6 of 7, the reference |
| rewrite-student-text | 6 of 7 | The report reader was set at first-year level with every term glossed, so a request to tighten a paragraph grew it from 88 to 107 words, and glosses written from outside the project added claims ("a fast stand-in for the solver"). | First `voice-profile.md`, which did not stop it (rerun scored 5 of 7); then `registers/report.md`: when editing the student's own paragraph, add no glosses and list in the notes any term that may need one. | 7 of 7 |
| results-confound | 6 of 7 | Two of three runs called the slow cool's higher Tc settled and never said each group had three runs. | `registers/report.md`: say how many runs each group had. | 7 of 7 |

The other 19 cases matched their reference on the first pass, and voice-match rose from 6 to 7. Spend on the 22 cases rose from $10.88 to $12.43, 14%. The largest rises are cited-paragraph ($1.30 against $0.83), related-work-search ($1.48 against $1.15) and novelty-claim ($0.95 against $0.75), all cases where a review pass ran; the budgeted extra spend stays within its limit.

## Research spot checks

| Case | Score | Earlier skill runs | Deep research | Spend | Earlier skill spend |
|---|---|---|---|---|---|
| market-comparison | 8 of 9 | 9, 9, 9 (iteration 17), 8 (iteration 18) | 5, 7, 8 | $1.96 | $2.76 to $3.52 |
| muon-g2 | 5 of 6 | 6, 6, 6 (iteration 18) | 5, 5, 5 | $1.90 | $1.37 to $1.98 |

Market-comparison matches iteration 18 at lower spend. Muon-g2 lost one expectation, that the electron-positron estimates of the hadronic contribution now disagree with lattice QCD; the run cited CMD-3 only against KLOE. The miss is about what the sources say, not style, and no rule added here touches it, but one run cannot tell noise from a change, and the cap left no room to rerun it.

## Style against the human ranges

`uv run python evals/style.py compare evals/workspace/iteration-19 --ranges writing/style_ranges.json`, on the final runs:

| Register | Feature | Before | After | Budget (human p25) | Human median |
|---|---|---|---|---|---|
| report | function words, % | 40.7 | 42.8 | 43.0 | 45.4 |
| report | sentence spread | 0.53 | 0.46 | 0.431 | 0.485 |
| explainer | function words, % | 42.6 | 43.2 | 41.4 | 43.8 |
| explainer | sentence spread | 0.27 | 0.40 | 0.283 | 0.34 |

"Before" is the skill's saved drafts in iterations 9, 15 and 18. Report drafts closed two thirds of the gap to the floor without padding: no run lengthened a draft to move the number, and the runs that kept a warning said why, such as a related-work paragraph whose author names and citations lower the share (37.6%). Nine report drafts were long enough to score; the other report cases are short edits under 150 words, which are not scored.

## Detector

`uv run --group detect python evals/detect.py 2539/download <iterations>`, scoring with GPT-Neo 1.3B on up to 512 tokens a text. The threshold, 1.82, is the calibration score at the 95th percentile of 50 BAWE report texts, and 4% of the 50 held-out texts lie above it, the false-positive rate.

| Drafts | Scored | Median score | Flagged |
|---|---|---|---|
| Human held-out (BAWE) | 50 | 0.13 | 4% |
| Skill after (iteration 19) | 18 | -1.27 | 0% |
| Skill before (iterations 9, 15, 18) | 63 | -1.66 | 0% |
| No skill (iterations 5, 9) | 19 | -0.62 | 0% |

No draft in any arm is flagged, and every arm's median lies below the human median: to this model, the drafts are less predictable than the students' reports, with or without the skill. So this detector cannot separate the skill's drafts from human writing here, and it gives no evidence for or against the change. The likely reason is the scoring model: Fast-DetectGPT's published accuracy rests on scorers close to the generator, and a 1.3B model from 2021 is far from Opus 5.5. The skill's drafts score lower than the no-skill arm's in both iterations, which fits the skill's denser sources and figures, but the gap is inside the spread of single cases (related-work-search with no skill scores -4.76). A larger open scorer would be the next test; it was not run, because the 1.3B model already takes about 15 minutes a set on this machine.

## The student's blind choice

Two full drafts of the newsletter case (case 15), one with `voice-profile.md` and one from a run told not to open it, went to the student unlabelled and in random order. No choice had been made when this was written, so whether the profile reads as the student's own voice is not yet tested. The two drafts differ in length (262 and 216 words) as well as voice, which the choice should be read against.

## Limits

- One run per case outside the three repeated cases, so a single expectation on one case is within run-to-run noise.
- The style ranges come from student writing in physics and the physical sciences and from eLife and PLOS lay summaries; other fields write differently.
- The voice profile rests on six answered pairs; the other ten settings were inferred from them and are marked as inferred in the file.
