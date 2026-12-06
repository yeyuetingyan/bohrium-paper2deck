# paper-intro — a playbook for the Introduction and Related Work section

A Skill for one job: turn a research fact sheet plus a bibliography into an introduction whose
every factual sentence is bound to a citation and to a verbatim quote from the supplied material.

It is deliberately small — one playbook, three scripts, one self-check. The writing step is the
only step that needs a model; everything around it is deterministic and re-runnable.

## Layout

```
SKILL.md                        the playbook: four moves, rules, failure modes, scoring map
scripts/prepare_case.py         case -> case_view.json, bibliography.json, facts.md, material.txt
scripts/verify_intro.py         part-of-speech-free checks on a draft (sections, quotes, groups)
scripts/deliver.py              contract fields as CONTENT + 10 checks + two statuses
scripts/selfcheck.py            re-runs this chain, injects five faults, expects three degradations
examples/example_case.json      a synthetic case (fact sheet + bibliography)
examples/example_material.md    the fact sheet
examples/example_bibliography.bib
examples/minimal-call.md        one full input -> command -> output walk-through
environment/resources.yaml      the resource entry point (what is bundled, what is needed)
execution/results/selfcheck.json  the latest self-check report
```

## Use it on a case

```bash
python scripts/prepare_case.py --case /input/case.json --work /app/work
# write introduction.md, claims.json, groups.json, gaps.json, contributions.json,
# citation_map.json into /app/work — this is the only model-driven step
python scripts/verify_intro.py --introduction /app/work/introduction.md \
    --claims /app/work/claims.json --citation-map /app/work/citation_map.json \
    --groups /app/work/groups.json --material /app/work/material.txt --json /app/work/check.json
python scripts/deliver.py --case /input/case.json --work /app/work --out /app/output
```

`deliver.py` writes `result.json` (contract fields **as content**, plus `writing_status` /
`case_status`) and `verification.json` (the ten checks, each pass/fail with its detail).

Statuses are honest and separate:

| Status | Values | Meaning |
| --- | --- | --- |
| `writing_status` | `ok` / `partial` / `failed` | did the writing pipeline produce a non-empty introduction |
| `case_status` | `complete` / `incomplete` / `blocked` / `failed` | did verification pass |

`complete` requires every hard check to pass. A required judgement field with no answer is
`blocked` and exits 2 — a missing answer is reported, never invented.

## Checks

Hard: `case_readable`, `required_fields_present`, `introduction_sections`, `claims_have_evidence`,
`evidence_quote_verbatim`, `citations_resolve`, `groups_comparative`, `gaps_cited`,
`contributions_anchored`. Soft: `numbers_traceable`. `missing_declared` joins them whenever
something is absent.

## Verify it yourself

```bash
python scripts/selfcheck.py
```

25 assertions: the happy path delivers all seven contract fields as content with 10/10 checks,
the documented minimal call in `examples/` really passes, five injected faults (dropped evidence,
fabricated quote, unresolvable `\cite{}`, group without `compare_on`, contribution without
anchors) each turn their own check red, and three degradations (missing case, missing material,
empty workspace) exit non-zero with a reason. Current report: `execution/results/selfcheck.json`.

## Boundaries

- The material is the only source of facts; the bibliography is the only source of citations.
- No network, no packaged answers, no formal test outputs. Cases are supplied and run by the
  platform; this Skill only ships the playbook, the scripts and the checks.
- Python 3.9+ standard library only.
