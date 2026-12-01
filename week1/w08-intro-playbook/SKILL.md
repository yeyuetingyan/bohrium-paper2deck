---
name: paper-intro
description: Write a publication-ready Introduction plus Related Work (background, related-work taxonomy, gaps, contributions) from a fact sheet and a bibliography, where every claim is bound to a citation and a verbatim source quote. Use when a case supplies research material and asks for an introduction, a related-work section, a gap statement or a contribution list, or when an existing draft must be audited for unresolved citations, rewritten quotes, outside facts, ungrouped references or unanchored claims.
---

# Introduction and Related Work — the expert pass

Four moves, always in this order: **background → related work as a taxonomy → gap derived
from that taxonomy → contributions that answer the gap**. A reader who can only see the
four headings should already be able to state the paper's argument.

The failure this playbook exists to prevent is the *tour*: a paragraph per paper, adjectives
instead of comparisons, and a contribution list that describes intentions. Weak models write
tours. This file is how you stop.

## Read the case before writing a word

| Where | What to take from it |
| --- | --- |
| `/input/case.json` | `task`, `audience`, `genre`, `language`, `format_constraints`, and every key of `output_contract` |
| the material (`material_path`, `material_text`, or a `material.*` file beside the case) | the only facts you may state: numbers, conditions, mechanisms, limitations |
| the bibliography | the only works you may cite, by key |

Then run the chain. Every step is deterministic except step 3, which is the writing:

```bash
python scripts/prepare_case.py --case /input/case.json --work /app/work   # 1 facts + bib
# 2 write: introduction.md, claims.json, groups.json, gaps.json,
#          contributions.json, citation_map.json          (in /app/work)
python scripts/verify_intro.py --introduction /app/work/introduction.md \
    --claims /app/work/claims.json --citation-map /app/work/citation_map.json \
    --groups /app/work/groups.json --material /app/work/material.txt --json /app/work/check.json
python scripts/deliver.py --case /input/case.json --work /app/work --out /app/output
```

`prepare_case.py` writes `material.txt` (raw, this is the corpus a quote is checked against),
`facts.md` (the same text with line numbers, to read and quote from), `bibliography.json` and
`case_view.json`. Read `facts.md`; quote from it; never work from memory.

## Move 1 — Background (3–6 sentences)

- Open on the **problem**, not on the field's popularity. Banned opener: *"In recent years, X
  has attracted extensive attention."*
- Every sentence carries a fact from the material or a citation to a work in the bibliography.
  A sentence you cannot source is deleted, not softened.
- Keep the numbers verbatim: if the material says `21.4% PCE at a hysteresis index of 0.03`,
  write that, not "about 21%".
- Close the paragraph on the specific capability that is missing. Move 3 will name it properly.

## Move 2 — Related work as a taxonomy, not a list

This is where most of the "rigour" score lives.

- Group by **mechanism, assumption or constraint** — never by year, venue, country or author.
- Two to five groups. Each group is a JSON object with:

| Field | Rule |
| --- | --- |
| `dimension` | the one thing that varies across members ("film growth route", "passivation chemistry") |
| `compare_on` | the axes members are compared on ("grain size, film uniformity, efficiency at matched coating conditions") |
| `members` | 1–3 bibliography keys; one paper is a legitimate group when it is alone on that dimension |
| `summary` | one sentence: what the members **share**, where they **differ**, and what **none of them does** |

- Preferred sentence shape: *"Members agree on A; they differ on B; none of them addresses C."*
- Banned: a paragraph per paper. If two consecutive sentences both start with an author name,
  you are writing a tour.
- Six groups with two members each beat two groups with six.

## Move 3 — Gaps, derived and cited

A gap is a statement about what the cited family **cannot** do, with the works that show the
limit attached to it. Each gap object carries `from_refs` (the keys it is derived from) and
`how_filled` (what this work does about it).

- Banned without evidence: *"no work has studied X"*, *"to the best of our knowledge"*,
  *"remains an open challenge"*.
- The gap must be visible from Move 2's taxonomies: a gap that no group's summary points at
  belongs to a group you have not written yet.
- One gap, one capability. "Lacks both stability and scalability" is two gaps.

## Move 4 — Contributions, one per gap

- Write an **outcome**, not an intention: what was shown, measured, built or ruled out.
  Weak: *"We propose a framework for…"*. Strong: *"The optimized device reaches 23.5% PCE with
  a hysteresis index of 0.03, measured at the same coating conditions as [7]."*
- Every contribution carries `anchors`: section / figure / table / result references with the
  quote that shows it. No anchor, not yet a contribution.
- Numbers in a contribution must appear verbatim in the material. Do not compute, round or
  convert units on your own.
- The count of contributions equals the count of gaps. If you have three contributions and one
  gap, two of them are claims the paper has not earned.

## Evidence, citation and style rules

| Rule | How it is checked |
| --- | --- |
| Every claim has `evidence[].quote` copied from the material | `claims_have_evidence`, `evidence_quote_verbatim` |
| Quotes are verbatim (whitespace, case and punctuation may differ) | `evidence_quote_verbatim` |
| Every in-text marker resolves to a `citation_map` key | `citations_resolve` |
| Cite only the supplied bibliography; no new works | `citations_resolve` |
| Numbers come from the material, years from the bibliography | `numbers_traceable` |
| Hedge honestly: `may`, `is consistent with`, `in this sample` — never upgrade to `proves`, `always`, `clearly` | review checklist |
| One term, one spelling, throughout; an acronym is defined at first use | review checklist |
| Sections in the contract's order; if the case fixes headings, use those headings verbatim | `introduction_sections` |
| Language, tense and register follow `case.language` and `genre`; background in the present, cited work in the present/present perfect, own work in the present | review checklist |

## What the grader rewards, and where it comes from

| Score area | What it means here |
| --- | --- |
| Task completion / correctness (40) | the four sections are present, in order, and every factual sentence traces to the material |
| Gain over a base agent (25) | comparisons a base agent does not make: groups with dimensions, gaps derived from them, contributions with anchors — plus this playbook's check results as evidence |
| Innovation (15) | the taxonomy itself: a dimension nobody else used, or a gap that is falsifiable |
| Reliability (10) | honest statuses, declared missing information, reproducible checks |
| Ecosystem (10) | the rules above are reusable by another author with another paper |

If a sentence does not serve one of these rows, it is decoration. Cut it.

## Failure modes

| Symptom | Action |
| --- | --- |
| An in-text key is not in `citation_map` | add the work to `citation_map` from the bibliography, or delete the sentence |
| A quote cannot be found in the material | fix the quote from `facts.md`; if the fact is not there, delete the claim and record it as missing |
| `deliver.py` reports `citations_resolve` | you cited a work outside the bibliography: remove it or replace it with a supplied key (`[1,2]` markers are numeric and always resolve; `\cite{key}` and `@key` must exist) |
| `deliver.py` reports `evidence_quote_verbatim` | the quote was paraphrased or came from `facts.md`'s line numbers: re-copy it from `material.txt` |
| `deliver.py` reports `groups_comparative` | a group is missing `dimension`, `compare_on` or `members` |
| `gaps_cited` fails | the gap has no `from_refs`: attach the group members it is derived from |
| `contributions_anchored` fails | the contribution has no anchor: add the section/result reference, or move it into the background |
| `numbers_traceable` fails | a number was computed or invented: copy it verbatim from the material, or drop it |
| The material is thin | write fewer contributions, mark `case_status` honestly, and list what is missing |
| A judgement field of the contract has no answer | deliver `missing_information` with the reason; `deliver.py` reports `blocked` and exits 2 rather than inventing an answer |

## Delivery: content, not file names, and two statuses

`deliver.py` puts the contract fields into `result.json` as **content** — the introduction text,
the claim rows, the group objects, the metadata — never as `"introduction.md"`. Contract keys
are read as data, not matched by name: an unknown key is normalized (`related_work` → the groups
artifact, `self_review` → the review artifact) and anything with no artifact behind it is
reported, not silently filled with `null`.

| Status | Meaning |
| --- | --- |
| `writing_status` | did the writing pipeline run: `ok` / `partial` / `failed` |
| `case_status` | did verification pass: `complete` / `incomplete` / `blocked` / `failed` |

`complete` is written only when every hard check passes. A required judgement field with no
answer is `blocked`, not `complete`.

## Budget and boundaries

- 64 model requests, 900 s, ≤16 384 tokens per response. The chain above costs three script runs;
  spend the rest on the writing.
- Submit no prepared answers and no formal test outputs: cases are run by the platform against
  the material it supplies.
- Never invent a case, a citation or a number; never let a file name stand in for a result.
- `scripts/selfcheck.py` re-runs this whole chain on `examples/` — 25 assertions: the happy
  path, the documented minimal call, five injected faults that must turn their own check red,
  and three degradations that must exit non-zero:

  ```bash
  python scripts/selfcheck.py                       # prints checks_passed/checks_total
  ```

  Its report is `execution/results/selfcheck.json`; a fresh run overwrites it.
