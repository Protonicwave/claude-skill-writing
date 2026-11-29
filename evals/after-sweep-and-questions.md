# Broad sweeps and clarifying questions, against deep research

With the sweep and the single round of questions, the skill beat deep research on all eight new entry cases. Medians of three Opus runs per arm: 56 of 62 against 45, at 0.40 of deep research's spend. On the two field reviews it found more known papers: 16 against 15 on case 26 after one fix, and 21 against 18 on the held-out case 27. It asked on all four cases that need a question, in at least one run of each, always in one round of two or three questions with options. It never asked on the two clear cases. It met the reference on every other case once two single-run falls were rerun. It still loses current-events to deep research, before and after one fix, so deep research stays for questions about the current state of an event.

## How it was run

Iteration 18, 28 and 29 November 2026, the README procedure with the simulated user. Both arms ran on Opus at medium effort, three repeats each on cases 26 to 33 (48 runs). The skill ran once on the other 25 cases. A run that ended its turn with `questions.md` written was answered by a Haiku subagent from the case's `user_facts` alone, and the answer went back to the run. Grading was blind across arms: `blind.py hide`, 19 Opus graders, each reading `deliverable.md` with `questions.md` and `answers.md` for the broad and question cases, then `reveal` and `grade.py`.

Departures:

- Batches held at most two case-repeats, both arms together, and moved to a fresh session when its web searches neared 200. No transcript has a denied search.
- Simulated answers were read before sending. Six added option text or inferences their facts lack, and were put back to the facts by hand: card-payments (both arms, repeat 1), drone-rules (both arms, repeat 1, and deep research, repeat 3) and potentials-sweep (skill, repeat 3). Policy-question has no facts, so its one question got "No preference, use your judgement".
- `answers.md` was missing from seven runs that asked. It was written from the message each run received, taken from its transcript, before the runs were hidden.
- Deep research's crispr-safety repeat 3 had one researcher stopped by a safety classifier and finished by a continuation agent. The skill's crispr-safety repeat 3 spent $5.15, most of it rewriting the 8 of 13 sentences its claim reader failed.
- `compare.py --against deep_research` needs a deep research run for every case. The comparison used `iteration-18-arms/`: the eight new cases from this iteration, and for the nine older research cases the skill's single run here beside iteration 17's three deep research runs, which iteration 17's graders scored.

## Results

| Case | Out of | Skill score | Deep research score | Skill spend | Deep research spend | Skill asked | Deep research asked |
|---|---|---|---|---|---|---|---|
| broad-review | 11 | 11 | 10 | $3.14 | $6.81 | 0 of 3 | 0 of 3 |
| diffusion-sweep | 11 | 10 | 8 | $2.44 | $6.06 | 0 of 3 | 0 of 3 |
| crispr-safety | 8 | 5 | 4 | $2.16 | $5.79 | 1 of 3 | 0 of 3 |
| potentials-sweep | 7 | 6 | 3 | $2.08 | $5.98 | 3 of 3 | 0 of 3 |
| card-payments | 6 | 6 | 5 | $1.38 | $2.87 | 3 of 3 | 3 of 3 |
| drone-rules | 6 | 6 | 5 | $1.50 | $2.80 | 2 of 3 | 3 of 3 |
| muon-g2 | 6 | 6 | 5 | $1.51 | $3.03 | 0 of 3 | 0 of 3 |
| galaxy-transformers | 7 | 6 | 5 | $1.59 | $3.14 | 0 of 3 | 0 of 3 |
| total | 62 | 56 | 45 | $15.80 | $36.48 | | |

Scores and spends are medians of three runs. Known papers found, medians: broad-review 15 against 15 (runs 15, 17, 15 against 15, 16, 14), and 16 on the fixed rerun; diffusion-sweep 21 against 18 (20, 21, 21 against 18, 18, 17). The skill made 0 to 15 web searches a run, and deep research 17 to 70.

Against the plan's budget:

- Cases 26 and 27: more papers found, at least the score, less spend. Case 27 passes as run. Case 26 tied on papers and passes on its one fixed rerun (16 found, 11 of 11, $3.30), as a fixed rerun did in iteration 17.
- Cases 28 to 33: at least deep research's score on each, 35 against 27 over the six, and less spend on each. Passes.
- Every other case at or above `reference.json`: 151 of 152 against the reference's 150, $11.10 against $10.88, and $3.02 extra spend over no skill on 13 cases against a budget of $4.34. Linkedin-post (8 of 9) and newsletter-defaults (5 of 6) each fell one point in their single run, and both reruns of each scored full marks.
- Against deep research on the nine older research cases, the skill scored at least as much on eight, at lower spend on all nine. Current-events lost 7 of 10 against 8.

## Lost cases and fixes

- **broad-review, papers found.** Every paper the three skill runs missed was in their own sweep list, cited by both seed reviews. The review chose by rank within each topic and dropped the rest at the length limit. Fix (2549c0e): a candidate every seed cites is a key paper, cited where its topic is discussed or listed with its identifier in a closing list within the length. The rerun cited all 31 such papers, found 16 and stayed within 2,500 words.
- **current-events, score.** The run gave the April target for Artemis III, late 2027, as current, and missed the mid-2027 target of October 2026. Fix (cb9bf1b): search for the newest statement of each date the answer gives. The rerun found the October date but scored 6 of 10. It no longer said the Artemis IV lander was unchosen, named no uncrewed landing test, and still did not say Artemis III had been meant to land. The fix was reverted (16ce34f). Deep research stays for this kind of request.

## How the questions went

- The skill asked on potentials-sweep every time (three questions: size and form, focus, papers held), followed the answers, and kept the user's three papers apart from the finds. Deep research never asked and listed 79 to about 130 papers each time, the user's own among them.
- On the two jurisdiction cases both arms usually asked. The skill offered options each time and marked a recommended one on every question in four of its five rounds; in the fifth only the first question had one. Deep research asked open questions with no options in all six runs, once five of them, so it failed the asking expectation each time. The skill's one silent drone-rules run took the UK reading but did not say the rules differ elsewhere.
- On crispr-safety only one run in six asked, the skill's third. It asked which use was meant and scored 7 of 8. The others took the medical reading unasked.
- Neither arm asked on muon-g2 or galaxy-transformers, as those cases need. Policy-question, an older case, asked which nation the school is in, which its expectations do not require. The answer was "No preference", and the run went on to score full marks.

## Spend

This iteration's runs cost $181.85: $162.27 for the 48 entry-case runs, the sixteen non-research single runs and the simulated users, $13.15 for the nine research single runs, $1.26 for the four reference reruns and $5.17 for the two fixed reruns. Graders cost $7.87. With phases 1 to 4 the plan spent about $254 of its $300 cap. Spend leaves out each web search's own fee, so deep research's figures are understated.

## Limits

- Three runs per arm on the entry cases, one on the rest. A one-point difference on a single run is within what a rerun moves, as linkedin-post and newsletter-defaults showed.
- The nine older research cases compare a single skill run graded in this iteration with deep research runs graded in iteration 17 by other graders.
- Case 26 passes on a fixed rerun, one run, after its three runs tied. The fix was not tested on case 27, where the skill already won.
- The simulated user answers only from its facts, and six of its answers needed correcting by hand. A real student might answer more, or less.
