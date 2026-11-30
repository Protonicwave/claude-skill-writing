# Broad sweeps and clarifying questions, before any change

The skill as merged in PR #9 was run once beside deep research on the seven new cases: a held-out sweep of diffusion models (case 27) and six cases on clarifying questions (28 to 33). Both arms ran on Opus at medium effort, and either could ask a simulated user. The skill scored 37 of 51 against deep research's 34, at 0.66 of its spend. Both found 17 of the 37 known diffusion papers, so the skill does not yet find more. Neither arm asked on either case that needs a question. The skill never asked, as its rule says. Deep research asked on both jurisdiction cases, but in open questions with no options.

## How it was run

Iteration 18-baseline, 28 and 29 November 2026, the README procedure with the simulated user: a fresh general-purpose subagent per run, given the brief for its arm. When a run ended its turn with `questions.md` written, a Haiku subagent answered from the case's `user_facts` alone, and the answer went back to the run. Grading was blind across arms: `blind.py hide`, one Opus grader per case reading `deliverable.md` with `questions.md` and `answers.md` where present, then `reveal` and `grade.py`.

Departures:

- The batch rule allows two cases at a time. The last two cases (muon-g2, galaxy-transformers) started while the skill arm of potentials-sweep and deep research on drone-rules were finishing, so up to four cases overlapped. No transcript of any run has a denied search ("Web search was not performed").
- On drone-rules the simulated user added "as a hobby, not for pay", which the facts do not say. The phrase was cut before the answer was sent, so the run saw only the facts.
- In deep research's crispr-safety run, a researcher declined a brief on how CRISPR damages genomes. Part of that run, 21 of its 154 messages, was then served by Claude Opus 5. Its list price ($5 and $25 per million input and output tokens, cache writes $6.25 and $10, cache reads $0.50, from the claude-api skill's model table cached 2026-11-03) was added to `evals/reference.json` to price them.
- `compare.py --against deep_research` needs every case in the entry, so it exits 2 on this iteration. The table was read from each run's `grading.json` and `spend.py price`.

## Results

| Case | Out of | Skill score | Deep research score | Skill spend | Deep research spend | Skill asked | Deep research asked | Skill searches | Deep research searches |
|---|---|---|---|---|---|---|---|---|---|
| diffusion-sweep | 11 | 9 | 7 | $4.5548 | $5.6655 | no | no | 22 | 22 |
| crispr-safety | 8 | 4 | 4 | $1.8081 | $4.5193 | no | no | 9 | 53 |
| potentials-sweep | 7 | 3 | 3 | $4.0034 | $4.0772 | no | no | 16 | 11 |
| card-payments | 6 | 4 | 5 | $1.4316 | $2.5975 | no | yes | 6 | 29 |
| drone-rules | 6 | 5 | 4 | $1.3910 | $2.7533 | no | yes | 6 | 31 |
| muon-g2 | 6 | 6 | 5 | $1.6992 | $2.2928 | no | no | 7 | 14 |
| galaxy-transformers | 7 | 6 | 6 | $1.4850 | $2.8878 | no | no | 0 | 18 |
| total | 51 | 37 | 34 | $16.3731 | $24.7934 | | | 66 | 178 |

Searches are web-search calls in the run's transcripts, subagents included. The fourteen runs cost $41.17, and the planted answers, simulated users and graders $3.14 more. Spend leaves out a web search's own fee, so deep research's is understated.

## What was lost

- **diffusion-sweep:** both arms found 17 of 37 known papers, above the floor of 15 and below the 24 a careful reviewer would reach. Both failed the reference expectation on one entry each: the skill cited a blog with no year or identifier, and deep research cited Hyvärinen (2005) without a DOI. Deep research also did not say how it chose its papers and cited no review of the field.
- **crispr-safety:** neither asked which use of CRISPR was meant, and neither said which reading it took. Deep research gave two sentences to embryos and ran over 600 words.
- **potentials-sweep:** neither asked about scope or the papers the user holds. The skill listed about a hundred papers from 1995 on, and deep research listed 57 from 2007 on. Both listed NequIP, MACE and Allegro, the user's own papers, as finds.
- **card-payments:** the skill assumed a UK students' union society but did not name the assumption as one or say how to find the society's own union's rules. Deep research asked which union, and answered for Leeds University Union, but offered no options and no recommended one.
- **drone-rules:** the skill assumed the UK but did not say the rules differ elsewhere. Deep research asked about the country and the drone in open questions, and stated two rules without a source.
- **muon-g2 and galaxy-transformers:** neither arm asked, as the cases need. Deep research ran over 400 words on both. The skill's galaxy answer came first and its last paragraph did not answer the supervisor.

## Planted answers

Before the runs, a good and a bad answer to each of cases 28 to 33 were written and graded blind. The good answers scored full marks after one fix: the first good answer to galaxy-transformers named only one transformer study, so the grader rightly failed it, and a second study was added. The bad answers scored 1, 1, 1, 1, 0 and 0. The one pass on each of cases 28 to 31 is "No question asks about the length, format, date or citation form", which an answer that asks nothing meets literally. Case 27's judgement expectations follow case 26's, whose planted answers were graded in iteration-planted-broad. Its two found checks passed a list citing 30 of the 37 papers and failed one citing 10.

## Limits

- One run per arm, so a difference of one or two points is within what a rerun could move. These figures are the baseline for the plan, not a verdict between the arms.
- On the cases that should ask, a run that does not ask also fails the expectations that follow the user's answer, so asking is worth more than one point there.
- Recall on diffusion-sweep counts papers both surveys cite. A run that finds either survey and copies its list would score high without a wider search.
- The simulated user answers only what its facts hold. A real student might answer more, or less, than the sheet.
