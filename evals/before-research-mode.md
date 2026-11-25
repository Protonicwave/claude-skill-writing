# Score and spend on broad research, before research mode

The skill as it stood before research mode was run once per model on the four broad research cases (23 to 26), beside deep research on the same model. Opus with the skill scored 33 of 40 against deep research's 32, at 0.29 of its spend. Sonnet with the skill scored 29 against 33, at 0.71 of its spend, and was one point below deep research on all four cases. On Opus the skill won the policy question by two, lost the market comparison by one and tied the other two.

## How it was run

Iteration 16, 2026-11-25, both models at medium effort. The procedure is the README's: a fresh general-purpose subagent per run, given the brief for its arm. Grading was blind across arms and models: `blind.py hide`, one Opus subagent per case, then `reveal` and `grade.py`.

Departures:

- Each grader read `deliverable.md` alone. The other files in a blind folder, such as a verification log or a `research_notes` folder, show which arm wrote them.
- Web search allows 200 calls a session, shared by every agent, and refills at about 100 an hour. The first runs of current-events and broad-review were launched together and some had searches denied: both arms of current-events on both models, and deep research on broad-review on both models. All eight runs, including the two skill runs on broad-review that had none denied, were stopped or set aside ungraded ($9.34). Each case was rerun alone after a refill. Every run below had its transcripts searched for denied calls, and none was denied.
- `compare.py --against deep_research` needs all ten research cases, so it exits 2 on this iteration. The tables were read from each run's `grading.json` and from `spend.py price`.

## Results

| Model | Case | Out of | Skill score | Deep research score | Skill spend | Deep research spend | Skill searches | Deep research searches |
|---|---|---|---|---|---|---|---|---|
| Opus | market-comparison | 9 | 8 | 9 | $1.7310 | $5.5896 | 27 | 98 |
| Opus | policy-question | 10 | 7 | 5 | $1.9116 | $4.9865 | 18 | 87 |
| Opus | current-events | 10 | 9 | 9 | $1.3485 | $4.4094 | 24 | 83 |
| Opus | broad-review | 11 | 9 | 9 | $3.2316 | $13.4321 | 0 | 25 |
| Opus | total | 40 | 33 | 32 | $8.2227 | $28.4176 | 69 | 293 |
| Sonnet | market-comparison | 9 | 7 | 8 | $0.6596 | $1.1100 | 5 | 23 |
| Sonnet | policy-question | 10 | 6 | 7 | $1.0570 | $1.2768 | 3 | 30 |
| Sonnet | current-events | 10 | 6 | 7 | $0.6093 | $1.2010 | 9 | 28 |
| Sonnet | broad-review | 11 | 10 | 11 | $1.7523 | $2.1509 | 0 | 59 |
| Sonnet | total | 40 | 29 | 33 | $4.0782 | $5.7388 | 17 | 140 |

The sixteen runs cost $46.46, and $55.80 with the eight set aside. Grading is not included. Spend leaves out a web search's own fee, so deep research's is understated.

## What was lost

- **market-comparison:** Sonnet missed the February 2026 attacks by ETH Zurich and USI in both arms. The skill lost the sourcing expectation on both models: on Opus it stated vendors' claims as fact, and on Sonnet every security link went to a vendor.
- **policy-question:** three of the four runs named no other UK nation. On both models the skill did not explain why the studies disagree, and drew a claim its evidence did not support. Deep research on Opus named no study by author, institution or journal with its year, did not name the Act in its text, did not explain the disagreement, gave no confidence, and did not say what is unsettled.
- **current-events:** three of the four openings did not say that Artemis III, in 2027, will not land. The skill reported no conflicting date for Artemis III on either model. On Sonnet it also missed propellant transfer and any independent doubt. Deep research on Sonnet missed the uncrewed landing test and one announcement date.
- **broad-review:** recall was 16 of 20 for the skill and 18 for deep research on Opus, and 17 and 15 on Sonnet, all above both thresholds. Both Opus runs failed the word limit and did not say how the papers were chosen. The skill on Sonnet stated no disagreement between papers.

## Planted answers

Before the runs, a good and a bad answer to each case were written and graded. The bad answers scored nothing on every judgement expectation. Three wordings were loosened because they failed a good answer: which prices need a date (market-comparison), which legal statements need a link (policy-question), and what counts as doubt about the schedule (current-events). In the last grading the good answers scored full marks except on the policy question, with 8 of 9: expectation 7 (outcomes kept apart) was passed by two graders and failed by a third on the same text.

## Limits

- One run per arm, so a difference of one or two points is within what a rerun could move. These figures describe the starting point. They do not decide between the arms.
- The word limit on broad-review is counted by `check.py`, which splits identifiers into parts. The two Opus runs that failed it at 2,692 (skill) and 2,720 (deep research) words have 2,482 and 2,480 by `wc -w`, inside the limit the prompt states. The check applies to both arms, but it counts a reference list with long identifiers against its author.
- Policy-question expectation 7 depends on the grader, as the planted answer shows. Three of the four runs failed it.
- The broad-review papers are ones two published reviews both cite, so recall favours a run that finds either review.
- In deep research's Opus run of current-events, a script fetched pages with a browser user agent, one of them a page that had refused the fetch tool. By its own report that copy was deleted unread and is not cited.
