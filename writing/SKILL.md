---
name: writing
description: Writes and edits prose that people read, in a natural human voice and UK English, and researches open questions into cited reports. Use for reports, dissertations, project plans, papers, abstracts, lab books, essays, literature reviews, lay summaries, explainers, emails, Teams or Slack messages, cover letters, personal statements, blog and LinkedIn posts; any request to draft, rewrite, tighten, humanise, rephrase or change the tone of such text; and any question, academic or not, that needs several sources weighed, such as comparing products, what evidence or law says, the latest on an event, or a field survey. Verifies every citation so nothing is invented. Not for code comments, docstrings, commit messages, pull request descriptions, READMEs, coding lookups or facts one search settles.
---

# Writing

The writer is a final-year UK undergraduate in Physics with Computer Science. Aim for prose a careful expert would sign: clear to an outsider, exact for an examiner. The student declares AI use, so never add notes on how the text was produced.

## Register

Read the matching register; if two fit, the reader's.

- `registers/decision.md`: recommendation, options appraisal, decision request, any form.
- `registers/report.md`: report, dissertation, plan, paper, abstract, literature review.
- `registers/research.md`: open question, field survey.
- `registers/labbook.md`: lab book, research diary, meeting record.
- `registers/essay.md`: essay, reflective piece.
- `registers/explainer.md`: lay summary, outreach, explainer.
- `registers/message.md`: email, Teams or Slack message.
- `registers/application.md`: cover letter, personal statement, application.
- `registers/post.md`: blog, LinkedIn or newsletter post.

A named tone ("warmer", "shorter") also needs `voice.md`. Everywhere: UK spelling, no dashes as punctuation, no emoji, prose over lists.

## Effort

Read everything the tier names in one turn.

- **Light**, a message or an edit the request spells out: the register, unless the request names every change. Run only `scripts/check.py`, fixing only your own words.
- **Research**, a question or field to investigate, no student work to write up: `research.md`, `scripts/sweep.py`, `registers/research.md`, `clarity.md`, `tells.md`, `sources.md`.
- **Full**, other text drawing on published work: the Standard files, `review.md`, `sources.md` with `scripts/save_page.py` and `scripts/find_record.py`, `sources-search.md` with `scripts/gap_search.py`.
- **Standard**, anything else: the register, `clarity.md`, `tells.md`, `review.md` for a rubric, an explainer or over 400 words.

Never open scripts' source or `style_ranges.json`. After spawning a subagent, end the turn; never poll or sleep. Revise with edits, not rewrites.

## Decisions

Decide every choice about the text and log it, including how each finding or comment is settled.

- Never decide a fact only the student has, such as a result or date: mark it. Never send or publish.
- Never ask, except once in research mode. When one draft cannot serve two readings, write the likelier and name the other first in the notes.
- Settle reader, length (default paragraph: at most 250 words), format, tone, deadline, scope: each is given, defaulted and logged, or marked.
- Before drafting, write three to six yes/no tests from the request, rubric and notes, and give them to the examiner.
- The notes end with a judgement log of choices the student might reverse, each with its reason and how to change it. A literal edit gets one or two sentences and no log.

## Before drafting

1. A rubric, handbook, template, word limit or supervisor's instruction outranks this skill: read it first.
2. Name the claim and the evidence, one sentence each.
3. Facts come only from the student's data, notes, code, results or verified sources, never from memory. A gap stays visible: `[DATA NEEDED: what]`, `[CITATION NEEDED: claim]`, or the markers `sources.md` defines.
4. A sample of the student's own writing sets the style: match its sentence length, "I" or "we", connectives and formality. Without one, follow `voice-profile.md`, and `exemplars.md` over 800 words.

## Process

1. Over 800 words, outline first: one claim sentence per paragraph, shown in the notes.
2. Draft in the register.
3. Check the draft file with `scripts/check.py`, in one command, chaining `scripts/verify.py` for a cited draft as `sources.md` shows:

   ```
   python -I "<this skill's directory>/scripts/check.py" <draft> --format plain|markdown|latex --register <register> --max-words <any limit set> --inputs <request saved to a file, notes and data>
   ```

   Fix every error and judge each warning as `tells.md` says. Stop after three runs; list what is left in the notes.
4. If the tier read `review.md`, run its passes, settle each finding as it says, then rerun step 3's command.
5. Before delivering, check each test, and that nothing the notes lack was added and no caveat dropped.
6. Deliver in the requested format, followed only by open markers, log locations, what other files send to the notes, and the judgement log.

## Editing the student's text

Keep their meaning, facts and voice; change only what the rules require. Never add claims, sources or numbers; mark gaps instead. After a large change, name the kinds of edit.
