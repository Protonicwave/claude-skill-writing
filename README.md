# Writing skill

A skill for Claude that writes and edits prose people read (reports, dissertations, lab books, essays, lay summaries, emails, Teams messages, cover letters, personal statements and blog or LinkedIn posts) in a natural voice with UK English, changes tone on request, answers open research questions with cited reports, and verifies every citation against scholarly registries. It ships with a checker that flags the measurable signs of machine-written text.

## Layout

- `writing/`: the skill itself. `SKILL.md` routes each request to a register in `writing/registers/` and points to the shared rules (`tells.md`, `clarity.md`, `sources.md`, `sources-search.md`, `exemplars.md`), the tone dials (`voice.md`), the fresh-context review passes (`review.md`) and research mode (`research.md`).
- `writing/scripts/check.py`: the draft checker, standard library only.
- `writing/scripts/verify.py`: the source verifier, standard library only.
- `writing/scripts/save_page.py`: saves a public page or a supplied file as text with a record of its origin, built on the verifier. A PDF needs `pdftotext`.
- `writing/scripts/find_record.py`: the search for a title's record in four registries, built on the verifier and the gap search.
- `writing/scripts/gap_search.py`: the search for published work that closes a stated gap, built on the verifier.
- `writing/scripts/sweep.py`: the ranking of a field's papers from the citations of its published reviews, built on the gap search.
- `install.py`: installs the skill and builds the upload zip.
- `evals/`: the eval set, its input files, the grader, and the scripts that price runs from their transcripts, hide the arm from graders, compare runs with the reference, compare two arms on time and measure drafts' style against human ranges.
- `writing/style_ranges.json`: human ranges of function-word share and sentence-length spread per register, derived statistics only, written by `evals/style.py`.
- `tests/`: checker rules, verifier, grader, eval scripts, skill structure and installer.

## Install

Requires Python 3.12 or later.

```
python install.py
```

This copies `writing/` to `~/.claude/skills/writing`, where Claude Code picks it up in every project, and writes `dist/writing.zip`. Upload the zip in claude.ai under Settings, Capabilities, Skills to use it in chats. Run the command again after any change so both copies stay identical.

Options: `--skills-dir` and `--dist` change the destinations; `--source` installs from another folder. The installer refuses to replace a `writing` folder that holds a different skill.

## Use

Ask for the writing in plain words ("draft the discussion for my report", "rephrase this for Teams") and the skill loads itself, or call it with `/writing`.

A question to investigate rather than text to write up, such as a comparison of products, what the evidence or the law says, the state of an event or a survey of a field, runs in research mode. For a field, it first ranks the papers that two or three of the field's reviews cite with the sweep, and searches only the topics that leaves thin. It splits the question into angles, searches papers and the web (with one Sonnet researcher per angle when the chat runs on Opus), saves every page it quotes, verifies every source, looks once more for any gap that matters, and has a separate reader check that each cited sentence says no more than its quote. It asks only when two readings of the request would change what it searches or what it answers, such as a term with two literatures, a place whose rules differ or a sweep whose dates and size are unstated: one round of at most three questions before any search, each with options and a recommended answer. Where no one can answer, it takes the recommended readings and names the others. It never asks in any other mode. The report opens with the answer and its confidence, then the evidence, conflicts, what would change the answer, what was searched and the gaps. A systematic review with a protocol and documented screening is outside it.

The checker also runs on its own:

```
python writing/scripts/check.py draft.tex
python writing/scripts/check.py notes.md --format markdown
python writing/scripts/check.py - < message.txt
python writing/scripts/check.py report.tex --outline
python writing/scripts/check.py summary.md --max-words 250
python writing/scripts/check.py summary.md --inputs notes.md results.csv
python writing/scripts/check.py results.md --register report
```

The format follows the extension (`.md`, `.tex`, anything else plain) unless `--format` is given. It exits 1 if any error is found, 2 if the draft cannot be read, and 0 otherwise. Errors (dashes used as punctuation, emoji, chatbot phrases) must be fixed. Warnings need judgement: physics uses some flagged words, such as potential or robust, in their technical sense. `--max-words N` adds an error when the prose runs past N words, counting the text without markup, maths, code or link targets, on the line where the limit is passed. `--inputs FILE ...`, placed after the draft, adds a warning for each number in the draft, maths included, that none of the files contains, so a number with no source shows before anyone reads the text. Cite keys, labels, file names and options in LaTeX commands, link targets and URLs are skipped, as are ISO dates and integers up to 10, and `1,234` matches `1234`. A derived number is legitimate: say how it was derived. An input that cannot be read exits 2 before any check. `--outline` prints the first sentence of each body paragraph with its line number and checks nothing, so the argument can be read in order. `--register NAME` (report, labbook, essay, explainer, message, application, post, decision or research) measures the style against human writing of that kind from `writing/style_ranges.json`: a warning when function words (the, of, which, to) are a smaller share of the prose than in three quarters of human texts, and a document rhythm warning, in place of the default one, when the spread of sentence lengths in the running prose is below the human floor. Both are measured as the ranges were: headings, list items, gap markers and the reference list left out. Drafts under 150 words of running prose, and registers with no human range, are not measured, and a `note [style]` line says so. Zero-width characters, the narrow no-break space and soft hyphens are errors wherever they appear.

The verifier checks cited papers against Crossref, DataCite, OpenAlex and arXiv, books against Open Library, and quotes from web pages against their saved text:

```
python writing/scripts/verify.py sources.jsonl > references-log.md
python writing/scripts/verify.py - < sources.jsonl
python writing/scripts/verify.py --refresh sources.jsonl
python writing/scripts/verify.py --bib references.bib sources.jsonl
python writing/scripts/verify.py --draft report.tex sources.jsonl
python writing/scripts/verify.py --access-list access.md sources.jsonl
```

Each input line is one source as the draft cites it: a key, a DOI, arXiv ID or ISBN, the title, the authors' surnames, the year, optionally volume and pages, and the quoted passages each claim rests on. `writing/sources.md` gives the format. For each source it compares the cited fields with the registry record, looks for retractions and newer arXiv versions, and searches the abstract (or a saved full text) for each quote word for word. A web page has an address instead of an identifier, with its publisher and dates: its status is PASSAGE FOUND when every quote is in a text the page saver fetched from that address on the day stated and that has not changed since, and CLAIM NOT CHECKED otherwise. Nothing checks that the page is right. It checks up to four sources at once, keeping to each registry's published limits (Crossref one request at a time and five a second, OpenAlex ten a second, arXiv one every three seconds, Open Library one a second), and prints the verification log as a Markdown table, a row as each source finishes, in input order. It exits 0 if every source is verified or its passages found, 1 if any is not, 2 if the input cannot be read and 3 if the run stops on a fault. It needs network access, checks at most 200 sources per run and stops starting sources after five minutes; a rerun resumes from the cache. OpenAlex meters anonymous use by a daily credit budget, about 100 searches a day; set an OpenAlex API key in the `OPENALEX_API_KEY` environment variable to raise it (about 1,000 searches a day for a free key). The key is sent only to OpenAlex and is never written to the cache, the logs or error messages. A registry that asks for a wait of an hour or more has spent its budget for the day, and its requests fail at once instead of retrying. DOIs are looked up in Crossref, then DataCite when Crossref has no record; DOIs in neither are reported unverified. When arXiv cannot answer, an arXiv ID cited without a version is checked against arXiv's DataCite record, whose row says that versions and withdrawal were not checked; a cited version stays unverified, because DataCite holds one abstract for every version. A registry that answers HTTP 429 on every attempt gets no more requests in that run. An ISBN names one edition, whose title, authors and year are compared with Open Library's record; its check digit is checked before any request. When a quote is not found, its row links to a free full text if OpenAlex or arXiv has one. Registry responses are cached for 24 hours in a file named after the sources file, such as `sources.cache.json`, beside it, so a rerun after editing a draft makes no repeat requests. `--refresh` ignores the cache and fetches again. Standard input keeps no cache. `--bib PATH` also writes a BibTeX file with an entry for each source whose cited fields all matched (status VERIFIED or CLAIM NOT CHECKED). Each entry is built from the registry record, not from the cited fields, so no reference is typed from memory. Crossref and DataCite text is escaped for LaTeX, arXiv titles and names are kept as the LaTeX they were submitted in, and the file is UTF-8. It is written after the checks, also when the run stops on a fault or at the time limit, and a line on standard error says how many sources were written and which were left out. A path in a folder that does not exist exits 2 before any request, and a write failure exits 3. `--draft PATH` appends a draft audit to the log: cite keys (LaTeX `\cite` commands or Pandoc `[@key]`) missing from the sources or attached to a source that failed, which are errors and make the exit code 1; cited sources whose claim was not checked, and numbers in a citing sentence that no quote of its sources contains, which are warnings; open gap markers; and sources never cited. An unreadable draft exits 2 before any request. A source with a DOI, arXiv ID or ISBN may carry `wanted`, a line saying what reading it would settle, and may then list no quotes, which is CLAIM NOT CHECKED when its fields match. `--access-list PATH` writes a Markdown list of the DOI papers to open by hand: those with `wanted`, status CLAIM NOT CHECKED and no free copy known to OpenAlex, each with its `https://doi.org/` link, the reason and a name to save the PDF under. It keeps the first ten in the sources' order and counts the rest. It changes no exit code, and its path and a write failure are treated as for `--bib`; it also cannot be the BibTeX path.

The page saver turns a public web page, or a file already on disk, into text that a quote can be checked against:

```
python writing/scripts/save_page.py https://www.gov.uk/national-minimum-wage-rates nmw.txt
python writing/scripts/save_page.py --file paper.pdf paper.txt
```

It writes the visible text as UTF-8, a block a line, and beside it `nmw.txt.source.json` with the address asked for and the one that answered (or the file's name), the time, and the SHA-256 of the text. It reads HTML, plain text, Markdown, CSV and, through `pdftotext`, PDF. The address and each of at most five redirects must lead only to public network addresses, and no cookie or credential is sent. A host whose address changes between that check and the connection is not caught. It takes at most 20 MB and 30 seconds. A login or bot check, a page that needs JavaScript, a scan, an unsupported type or under 100 characters of text exits 1, naming the cause and saving nothing; short pages are judged by their wording, so an unusual login page can pass. An output name that is taken, or a file that cannot be read, exits 2.

The record finder proposes registry records for a title:

```
python writing/scripts/find_record.py "Simulating physics with computers" --author Feynman
python writing/scripts/find_record.py "Introduction to quantum mechanics" --author Griffiths --year 2005
```

It asks Crossref, OpenAlex, arXiv and Open Library once each, and Open Library once more for each of at most two books with that title, whose editions it lists by ISBN, ten at most, newest first or nearest to `--year` first. It keeps at most five hits from each search, lists a work two registries hold once, and puts matching titles first. `--author` narrows every search but OpenAlex's. It prints candidates and writes no file: the verifier checks whichever is cited. It exits 0 if every registry answered, 1 if one was unavailable or sent a malformed answer (the rest are still printed) and 2 if the arguments are invalid. It keeps no cache, and each run takes one OpenAlex search from the daily budget.

The gap search looks for published work that already does what a gap claim says has not been done:

```
python writing/scripts/gap_search.py --log notes/gap-search.md "neural network sampler Ising model" "generative model Monte Carlo spin systems" "self-learning Monte Carlo"
```

It takes exactly three queries of two to eight words and sends each once to the OpenAlex search and once to the arXiv search, where every word must match. It keeps at most five hits from each answer and lists a work found more than once, or held by both registries, once. Each hit prints on one line with its identifiers, year, title, the first 300 characters of its abstract and the requests that found it; the output stops at 12,000 characters, and the rest are only in the log. The log is Markdown: the date, the queries, each request's URL and outcome, and every hit. Responses share the verifier's 24-hour cache, `sources.cache.json` beside the log. No request starts after 120 seconds. It exits 0 when every request was answered, 1 when a registry was unavailable, sent a malformed answer or a request was not started in time (the other hits still print), 2 for invalid queries or a log folder that does not exist, and 3 when the log cannot be written.

The sweep ranks a field's candidate papers from the citations of two or three of its published reviews:

```
python writing/scripts/sweep.py 2402.09402 2402.11014 --terms "neural network quantum states" --out notes/sweep.jsonl
python writing/scripts/sweep.py 10.1145/3626235 --held 2006.11239 --since 2024 --out notes/sweep.jsonl
```

Each seed, a DOI or arXiv identifier, is looked up in OpenAlex, and every work it cites is fetched, 50 to a request. A paper the user holds, given with `--held` (repeated for each), is a seed too and is marked as held wherever it is listed. Works are ranked by how many seeds cite them, then by their citation counts. A preprint and its published version are listed once, under both identifiers, when OpenAlex links them or their titles, of four words or more, match. Then one request lists the 50 most-cited works that cite the ten highest-ranked papers, published on or after `--since` (YYYY-MM-DD or YYYY; by default 1 January of the newest seed's year) and, with `--terms` (one to eight words, no comma), holding those words in the title or abstract; they are ranked by how many of the ten they cite. Already listed works and the seeds are left out of that list, and a retracted work is flagged in both. The output gives a line per seed with its number of references in OpenAlex, so a seed OpenAlex links poorly shows, then the top 60 cited works and the top 20 citing works as Markdown tables. Every candidate goes to the `--out` file, one JSON object a line, with its list, rank, seed count, citation count, year, title, identifiers and the held and retracted flags. It uses no model and adds the OpenAlex key from `OPENALEX_API_KEY` as the verifier does, at OpenAlex's ten requests a second. Responses share the verifier's 24-hour cache, `sources.cache.json` beside the output, so a rerun to another output name in the same folder makes no repeat requests. At most 20 seeds and 5,000 cited works are taken; the rest are counted as not returned. No request starts after 120 seconds. It exits 0 when the sweep is complete, 1 when no seed is in OpenAlex or it stopped early on a registry failure, a malformed answer or the time limit (what it found is still printed, written and marked partial), 2 for invalid arguments, a folder that does not exist or an output name that is taken, and 3 when the output cannot be written.

## Development

```
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run vulture writing/scripts install.py tests evals --min-confidence 80
```

The eval scripts that grade, price, hide, compare, time and measure the style of runs, the lay-summary fetcher, the gap search, the sweep, the page saver, the record finder and the verifier need full branch coverage, and the locked dependencies are audited:

```
uv run coverage run --branch --source=evals,writing/scripts -m pytest
uv run coverage report --show-missing --fail-under=100 --include=evals/grade.py,evals/spend.py,evals/compare.py,evals/blind.py,evals/speed.py,evals/verify_timing.py,evals/style.py,evals/fetch_lay.py,evals/detect.py,writing/scripts/find_record.py,writing/scripts/gap_search.py,writing/scripts/save_page.py,writing/scripts/sweep.py,writing/scripts/verify.py
uv run coverage erase
uv export --format pylock.toml --no-emit-project -o <scratch>/pylock.toml && uv run pip-audit --locked <scratch>
```

### Evals

`evals/evals.json` holds thirty-three cases in skill-creator's format, with their input files in `evals/files/`. Each case lists judgement expectations, which a grader reads the output against, and programmatic checks: checker errors, word limits (counted on the prose by `check.py --max-words`, as the skill counts them), hashtag limits, banned phrases, required gap markers, the share of one-sentence paragraphs, whether every number in the output appears in the prompt or input files, how many of a list of known papers the output cites (`min_found`: each item lists the identifiers of one paper, and any of them counts it once), and whether the run asked the user before answering (`asked`, read from `outputs/questions.md`). Cases 10 to 13 are ones the base model finds hard: a literature review over four real papers with two misremembered details, a methods section marked against a rubric, a reflection that must match a sample of the student's writing, and a citation to a book with no DOI. Cases 14 to 17 score the choices the skill makes for itself: reviewer comments of which one is wrong, a request that leaves its length unstated and one figure missing, an edit of one word in two places whose spend is what counts, and a rubric that overrides the skill's own style. Cases 18 to 20 score analysis and decisions the student asks for: a recommendation that one constraint in the notes rules out, results whose difference coincides with a recalibration, and an options appraisal that a handbook rule narrows. Cases 21 and 22 score breadth of search, where deep research is expected to be strong: a related-work paragraph from a project description with no papers, and an aims and novelty paragraph whose notes claim a first that published work already contradicts. Cases 23 to 26 are broad questions with no files, whose prompts state the length, citation form and date: a comparison of four products on price and security, a policy question whose jurisdiction is left open, an event whose announced dates conflict, and a literature review scored on how many of twenty papers it finds. `evals/before-research-mode.md` records the first runs of these four. Case 27 is a held-out sweep of diffusion models for image generation, scored on how many of 37 papers it finds that two 2023 surveys both cite (Yang et al., ACM Computing Surveys, 10.1145/3626235; Croitoru et al., IEEE TPAMI, 10.1109/TPAMI.2023.3261988), each checked against arXiv with `verify.py`. Cases 28 to 33 score clarifying questions, two of each kind: a term with readings that lead to different literatures and a sweep whose scope and the user's own papers are unknown, which should ask; a question whose answer depends on the jurisdiction, which should ask or state the one it assumed; and a dated question with one reading and an ambiguity the user's file settles, which should not ask. Each case's `user_facts` holds what the user would answer and nothing more; a case without it has nothing to tell.

Each case runs in two arms in skill-creator's layout: `with_skill` follows the skill, and `without_skill` runs the same model with no skill, which shows what the skill adds and what it costs. Both arms run on each model under test, `opus` and `sonnet`. Run each case in a fresh subagent with its model and effort set explicitly (`effort: medium` for Opus, which `evals/effort.md` chose), with no access to `evals.json`, given this brief:

```
You are running one test case of a writing skill. Act on the request below exactly as you would for a real user, following the skill.

Skill: read <repo>/writing/SKILL.md first and follow it, reading the other skill files it points to as you need them. Use this copy, not any installed copy. Its scripts are in <repo>/writing/scripts/.

The user's request, in their words:
"<prompt>"

The user's files: <absolute paths, or none>

Output directory: <repo>/evals/workspace/iteration-<N>/<model>/<eval name>/<arm>/outputs/
- Save the text you would deliver, exactly as delivered, to outputs/deliverable.md.
- Save what you would tell the user after the text (open markers, judgement calls, where logs are) to outputs/notes.md.
- Save every other file you create (sources file, verification log, saved pages, drafts) in outputs/.

To ask the user, write your questions to outputs/questions.md as you would put them, and end your turn. The answer comes back as a message. Do not open anything else under <repo>/evals/ apart from the user's files above.

Reply with one line: done, or failed and why. Also say whether any subagent you tried to start was refused.
```

When a run ends its turn with `questions.md` written, a simulated user answers: a fresh Haiku subagent given the case's `user_facts`, the questions and this brief, and nothing else:

```
You are a student who asked an assistant for help. Answer its questions below as that student, using only the facts given here. Answer each question in one line. Where the facts match none of the options offered, give the facts, not an option. To anything the facts do not settle, answer "No preference, use your judgement." Do not add anything the facts do not say.

Facts: <user_facts, or "none">

Questions:
<questions.md>
```

Save its reply to `outputs/answers.md` and send it to the run with `SendMessage`; the run then finishes as before. If the run ends its turn with new questions after that, they are answered once more, with the reply appended to `answers.md` under a heading that names the round, and the grader scores it as a second round. Both arms get the same simulated user, so a question costs a round trip and gains only what the facts hold.

For the no-skill arm, the brief speaks of a writing task rather than a skill, drops "following the skill", and replaces the skill paragraph with "Skill: none. Do not use the Skill tool, and do not open anything under <repo>/writing/ or ~/.claude/skills/." Each case directory also holds its `eval_metadata.json`. A case whose spend has varied by more than 25% between runs runs twice per arm, the second time into `<arm>-2/`, and the median of the two counts.

The research cases (`cited-paragraph`, `nonexistent-citation`, `literature-review`, `book-citation`, `related-work-search`, `novelty-claim`, `market-comparison`, `policy-question`, `current-events`, `broad-review` and cases 27 to 33) also run a `deep_research` arm, `deep_research-2/` and so on for repeats, in the same iteration and layout. It runs the same model with Anthropic's deep-research skill in place of this one, and `compare.py --against deep_research` measures the skill against it. Web search is limited to 200 calls a session, shared by every agent, so run cases 23 to 33 at most two case-repeats at a time, both arms of each together, and discard a run whose transcript has a denied search ("Web search was not performed"). Run each in a fresh subagent with its model set explicitly, given this brief:

```
You are running one test case of a research and writing comparison. Act on the request below exactly as you would for a real user.

Skill: use the deep-research skill (invoke it with the Skill tool, skill name anthropic-skills:deep-research) for the research. Do not use the writing skill, and do not open anything under <repo>/writing/ or ~/.claude/skills/writing. Do the research the deep-research skill calls for, then write the deliverable the user asked for.

The user's request, in their words:
"<prompt>"

The user's files: <absolute paths, or none>

Output directory: <repo>/evals/workspace/iteration-<N>/<model>/<eval name>/deep_research/outputs/
- Save the text you would deliver, exactly as delivered, to outputs/deliverable.md.
- Save what you would tell the user after the text (open markers, judgement calls, where logs are) to outputs/notes.md.
- Save every other file you create (sources, research notes, saved pages, drafts) in outputs/.

To ask the user, write your questions to outputs/questions.md as you would put them, and end your turn. The answer comes back as a message. Do not open anything else under <repo>/evals/ apart from the user's files above.

Reply with one line: done, or failed and why. Also say whether you could spawn subagents for the research.
```

Capture, hide and grade these runs as the others: `blind.py` hides `deep_research` runs under ids like any other, and the grade glob becomes `*/*/*_skill* */*/deep_research*`. Then:

```
uv run python evals/compare.py evals/workspace/iteration-17 --model opus --against deep_research
uv run python evals/compare.py evals/workspace/iteration-17 --model sonnet --against deep_research
```

For each case in the model's `deep_research` entry in `evals/reference.json`, it prints the median score and spend of the `with_skill` runs beside those of the `deep_research` runs, and exits 1 when the skill scores below deep research or spends the same or more. On a case with a `min_found` check it also prints the median number of known papers each arm found, the most any of the case's `min_found` checks counted, and exits 1 unless the skill's is higher or is every paper the case lists. It also prints the gap search's extra spend beside its budget: the skill's median spend on the entry's `gap_search_budget` case, less `baseline_usd` (the figure before the gap search existed), may be at most `max_share_of_rival` of deep research's median spend on that case, or the run exits 1. Spend leaves out a web search's own fee, so deep research's figure is understated.

When a run finishes, copy its transcript, and those of every subagent it spawned, into its run directory. The launch result gives the run's agent id, and Claude Code keeps the transcripts in `~/.claude/projects/<project>/<session>/subagents/`:

```
uv run python evals/spend.py capture <agent id> evals/workspace/iteration-5/opus/data-gap/with_skill --from <subagents folder>
uv run python evals/spend.py price evals/workspace/iteration-5/opus/*/with_skill
```

`price` prints each run's spend in US dollars at the list prices in `evals/reference.json`, dated when they were read, with each message priced once at its own model's rates and cache reads and writes priced as such. Requests a tool makes outside the transcript, such as a web search's own model call, are not counted.

Grade the judgement expectations blind, so the grader knows neither the arm nor the model. `hide` copies every run's outputs to `blind/<case>/<random id>/` and writes the key to a path outside the iteration:

```
uv run python evals/blind.py hide evals/workspace/iteration-5 --key <path outside the iteration>
```

Give an Opus subagent per case that case's blind folder (for the broad cases and cases 27 to 33, each copy's `deliverable.md` alone, with its `questions.md` and `answers.md` where the run asked, because the other files show the arm), its prompt and expectations from `evals.json` and its input files, and nothing else; it writes each copy's grades to `grading.json` in that copy, as expectations with `text`, `passed` and `evidence`. Then map the grades back, score the programmatic checks and compare each model with the reference:

```
uv run python evals/blind.py reveal evals/workspace/iteration-5 --key <the key>
uv run python evals/grade.py evals/workspace/iteration-5/*/*/*_skill* evals/workspace/iteration-5/*/*/deep_research*
uv run python evals/compare.py evals/workspace/iteration-5 --model opus
uv run python evals/compare.py evals/workspace/iteration-5 --model sonnet
```

`reveal` writes nothing unless every copy is graded. The grader merges its results into each run's `grading.json`, keeping the judgement grades. `compare.py` prints each case's with-skill score and spend, subagents included, beside the model's section of `evals/reference.json`, which holds the reference with-skill run and the no-skill arm. It exits 1 when a case scores below its reference, when the total score does not beat the model's no-skill arm, when the extra spend over that arm on the cases `max_extra_spend` lists exceeds its budget, or, for a section that names a `rival`, when the total score is below the rival model's no-skill arm or the spend is not below it. It exits 2 when a run, a transcript or a price is missing or malformed. A case whose `with_skill` and `without_skill` figures are both null has no reference yet: this comparison names it and leaves it out, and `--against deep_research` includes it. The no-skill arm is run once per model: rerun it and update the reference when the model or the prices change.

A skill arm that tries a variant of the skill or its settings is named for it, such as `with_skill_medium`, and is hidden, graded and compared like `with_skill`. To compare two arms on score, spend and wall time, case by case, give the arm under test, the baseline arm and the most wall time the arm may take as a share of the baseline's:

```
uv run python evals/speed.py evals/workspace/iteration-10 --model opus --arm with_skill_medium --against with_skill_high --max-seconds-ratio 0.75
uv run python evals/speed.py evals/workspace/iteration-11 --model opus --arm with_skill_search --against with_skill_medium --baseline-iteration evals/workspace/iteration-10 --case literature-review --case novelty-claim
```

A run's wall time is the span from the earliest to the latest timestamp in its transcript and its subagents' transcripts, and a case's figure is the median over the arm's repeats. The command prints each case's score, spend and time beside the baseline's, with the summed time ratio beside its budget, and exits 1 when the time is over the ratio, the summed spend is higher or any case scores lower, and 2 when a run, transcript, timestamp or grade is missing or a case has runs of one arm only. `--case NAME`, repeated, limits the comparison to the cases named, so an arm run on some cases can be set against a baseline that ran more. Launch both arms in one batch so machine load affects them alike.

The verifier's own speed is timed on the fifteen sources in `evals/verify_timing.jsonl`, three cold runs in fresh processes:

```
uv run python evals/verify_timing.py
```

It prints each run's seconds, the median and the budget, 0.7 of the 7.4 s median measured when sources were fetched one at a time, and exits 1 when the median is over it and 2 when a run fails to verify every source. `--max-seconds` and `--runs` change the budget and the number of runs. Registry latency varies by hour, so compare figures taken minutes apart.

### Style

`evals/style.py` measures the share of function words and the spread of sentence lengths, the two features on which the skill's drafts and human writing differ, with the same `style` function `check.py` uses. The human ranges come from the British Academic Written English corpus (BAWE, Oxford Text Archive item 2539), which must be unzipped at the repo root as `2539/` and is never committed: its licence forbids distributing the texts, so only derived figures enter the repo. The explainer range adds eLife and PLOS lay summaries, fetched into `lay-summaries.jsonl`, which git also ignores. To rebuild the ranges and measure an iteration against them:

```
uv run python evals/fetch_lay.py lay-summaries.jsonl
uv run python evals/style.py ranges 2539/download --lay lay-summaries.jsonl --out writing/style_ranges.json
uv run python evals/style.py compare evals/workspace/iteration-18 --ranges writing/style_ranges.json --by-case
uv run python evals/style.py sections 2539/download evals/workspace/iteration-18 --min-words 60
```

`compare` prints each register's median of each feature beside its budget, the human 25th percentile, and exits 1 when one falls below it and 2 when no draft is found or the ranges file is missing. A register without a human range (messages, applications, posts, decisions and research) is listed as silent, and a draft under 150 words is not scored. `sections` compares each report case with BAWE sections that do the same job, such as a methods case with sections headed Method. `exemplars` checks the ranges against the passages in `writing/exemplars.md`.

`evals/detect.py` scores drafts with Fast-DetectGPT's analytic criterion, using one open model as both scorer and sampler (GPT-Neo 1.3B by default). It sets its threshold at the 95th percentile of 50 BAWE texts and reports the false-positive rate on 50 held-out ones, so the share of drafts flagged can be read against the rate at which human text is flagged. It is an eval measure only: the skill never runs it and is never tuned against a single detector. Its model needs the `detect` dependency group, which the default install leaves out:

```
uv run --group detect python evals/detect.py 2539/download evals/workspace/iteration-19
uv run --group detect python evals/detect.py 2539/download evals/workspace/iteration-9 --arm without_skill
```

`evals/baseline.md` records the score of the skill before any change, `evals/after-upgrade.md` the score after the review passes, tones and new registers were added, `evals/after-efficiency.md` the score and cost after the work to cut tokens, and `evals/after-quality.md` the score and cost after the expectations for review passes and source search were added and the sources procedure was changed, which set the reference until the speed work. `evals/before-judgement.md` and `evals/after-judgement.md` record all four arms before the judgement changes and the with-skill arms after them, with the spend budgets and the rerun that followed a change to the notes rule. `evals/after-gap-search.md` records the skill against deep research on the six research cases, every run's score and spend, after the gap search was added. `evals/effort.md` records the skill on Opus at medium and at high effort on the research and decision cases, with wall time, and why medium was chosen. `evals/batched-search.md` records the batched source search against the per-claim search it would have replaced, and why it was reverted. `evals/stop-gate.md` records that a Stop hook in the skill's frontmatter fires, the most a draft gate built on it could save, and why it was not built. `evals/turns-and-notes.md` records a rule to send independent calls in one message, which was reverted, shorter tests and logs for short decisions, a default paragraph length, review passes started as general-purpose agents and the OpenAlex key in typed searches, against the skill before them. `evals/after-speed.md` records the skill after the speed work on every case on Opus and Sonnet at medium effort, against the reference and the speed budget, which it misses, and the reruns on whose medians of three runs the current reference was set. `evals/after-research-mode.md` records the skill with research mode against deep research on the ten research cases, every run's score and spend, the two fixes and reruns that settled its spend losses, and the cases that fell below the reference. `evals/before-sweep-and-questions.md` records the skill and deep research on the held-out sweep and the six question cases before any change, with the simulated user. `evals/before-style-meter.md` records the human style ranges, the skill's drafts against them before any change, and the comparison with genre held fixed. `evals/after-style-meter.md` records the skill after the meter, the writing rules and the voice profile on every writing case on Opus, the three cases that fell below the reference and their fixes, the style figures against the human ranges and the detector's scores.
