# Contract Redline Diff & Change Summary

Clause-aware comparison of two contract versions. It aligns clauses even when the
counterparty moves or renumbers them, produces a word-level redline, pulls out
changed numbers (amounts, dates, notice periods, liability caps), scores each
change against a playbook of risky edits, and writes an HTML redline report, a
JSON change log and PNG charts.

> **Not legal advice.** This is a review aid that points a qualified reviewer to
> what changed. It does not interpret the contract or replace legal review.

## Client problem (fictional)

*Harrowgate & Pell Legal Ops* (a fictional client) gets revised MSAs and NDAs
back from counterparties. Plain text diffs fall apart as soon as a clause is
moved, because every later clause looks "changed" after renumbering. Reviewers
then read both versions side by side and can miss a small change such as
"greater of" becoming "lesser of", or 45 days becoming 15.

## Solution

1. **Parser**: splits `.txt` / `.md` / `.docx` into numbered clauses
   (`1.`, `2.1`, `Clause 7.`, `Section 3`, `## 4.`), with heading detection and
   a preamble.
2. **Clause alignment**: TF-IDF cosine (word 1-2 grams, numbers masked so changed
   amounts do not break matching) plus a heading-match bonus, solved globally with
   the **Hungarian algorithm** (`scipy.optimize.linear_sum_assignment`). Pairs below
   a similarity threshold become *added* / *deleted* clauses.
3. **Move detection**: longest increasing subsequence over the matched old
   positions. Clauses outside it are *moved*. Renumbering alone is not a change.
4. **Word-level redline**: `difflib` over word/punctuation tokens. Ops rebuild
   both versions exactly (this is tested).
5. **Numeric extraction**: money (USD/EUR/GBP/$/€/£, `k`/`million`), percentages,
   durations (`forty-five (45) days`, `6 months`, `48 hours`, business days),
   dates (`1 March 2026`, `March 1, 2026`, ISO). Durations are compared in days.
6. **Change classes**: `added`, `deleted`, `modified` (flagged `moved=True` when
   it also moved), `moved` (moved only, same wording), `unchanged`.
7. **Materiality playbook**: 21 rules, e.g. liability cap reduced, payment terms
   shortened/lengthened, fees increased, auto-renewal added, governing law changed,
   termination notice reduced, confidentiality term reduced, indemnity/insurance
   removed, residuals clause added, warranty weakened. Each rule names the party at
   risk (`customer`, `provider`, `either`). Rules that hurt the *other* side are
   down-weighted (x0.3) for the chosen `--perspective`. The score (0-100) is a base
   per change type plus a change-ratio term, numeric changes and rule weights.
   Levels: low / medium (>=15) / high (>=35) / critical (>=60).
8. **Summary**: a deterministic offline generator (template-based, no network).
   It also includes an **optional LLM adapter** (`redline/llm_adapter.py`): an
   injectable `completion_fn` with automatic fallback to the offline summary, and an
   env-configured HTTP client for a chat-completions style endpoint.
   **The HTTP client is untested against any real API.**
9. **Outputs**: HTML redline report, JSON change log, change chart PNG, rendered
   redline PNG. Access is through a CLI and a FastAPI service.

## Architecture

```
 old.(md|txt|docx)   new.(md|txt|docx)
        │                    │
        ▼                    ▼
   parser.py  ── clauses ──► align.py (TF-IDF + Hungarian, LIS moves)
                                  │ aligned pairs
                                  ▼
                 classify.py ── diff.py (word redline)
                      │      └─ numeric.py (money/dates/durations/%)
                      ▼
                 playbook.py (21 rules, perspective weighting, score 0-100)
                      ▼
                 summary.py (offline)   [llm_adapter.py optional, untested HTTP]
                      ▼
      report.py (HTML + JSON)   charts.py (PNG)   cli.py   api.py (FastAPI)
```

## How to run

Python 3.13. From the project root:

```bash
python3 -m pip install -r requirements.txt      # python-docx only needed for .docx
python3 -m pytest -q                            # run tests
python3 -m redline.cli demo                     # MSA + NDA samples -> outputs/
python3 -m redline.cli compare data/msa_v1.docx data/msa_v2.docx --out outputs/msa_docx
python3 -m redline.cli compare old.txt new.txt --perspective provider --threshold 0.3
python3 -m redline.cli playbook                 # list rules as JSON
python3 scripts/evaluate_alignment.py           # alignment accuracy -> outputs/alignment_eval.json
python3 scripts/make_docx_samples.py            # rebuild the .docx samples
```

API (needs an ASGI server such as `uvicorn`, which is not bundled; tests use FastAPI's `TestClient`):

```bash
uvicorn redline.api:app --port 8000
# GET  /health   GET /playbook
# POST /compare        {"old_text": "...", "new_text": "...", "perspective": "customer"}  -> JSON change log
# POST /compare/html   same body -> HTML redline
```

## Sample data

`data/` holds synthetic contracts that I wrote for this demo. All parties are fictional.

| File | Contents |
|---|---|
| `msa_v1.md` / `msa_v2.md` (+ `.docx`) | 16-clause MSA. v2 moves Data Protection from §12 to §7 (renumbering 7-12), deletes Insurance, adds Non-Solicitation and changes fees, payment days, liability cap, renewal, governing law, notice periods |
| `nda_v1.txt` / `nda_v2.txt` | 10-clause mutual NDA. v2 moves Term from §7 to §5, deletes Remedies, adds Residuals, narrows definitions and changes durations and governing law |
| `expected_alignment.json` | hand-labelled ground-truth clause mapping, used by tests and evaluation |

## Measured demo results

These numbers come from running `python3 -m redline.cli demo` and
`python3 scripts/evaluate_alignment.py` on this machine.

| Pair | Clauses (old/new) | Changed | Modified / Added / Deleted | Critical / High / Medium | Rule hits | Numeric changes |
|---|---|---|---|---|---|---|
| MSA v1→v2 | 17 / 17 | 10 | 8 / 1 / 1 | 3 / 6 / 1 | 13 | 13 |
| NDA v1→v2 | 11 / 11 | 8 | 6 / 1 / 1 | 0 / 4 / 4 | 7 | 3 |

- **Alignment vs hand-labelled ground truth**: MSA 17/17 and NDA 11/11 clause pairs
  correct, including the moved clauses (MSA §12→§7, NDA §7→§5).
- **Synthetic stress test** (50 seeded variants of the MSA: a 3-clause block
  shuffled, all clauses renumbered, about 35% reworded with numbers changed, one
  deleted, one unrelated clause inserted): Hungarian TF-IDF alignment accuracy
  **1.00 mean (min 1.00)** vs **0.54** for a naive match-by-clause-number baseline.
  Mean alignment time is about 3.5 ms per pair.
- **Top MSA changes (customer perspective)**: §4 Fees and Payment 78.5 (payment
  45→15 days, USD 120,000→132,000, "in advance"), §3 Term 74.4 (auto-renewal added,
  start date moved), §9→§10 Limitation of Liability 64.9 (USD 500,000→250,000,
  12→6 months look-back, "greater"→"lesser").
- **End-to-end time**: about 22 ms (MSA) and 9 ms (NDA) to compare and score, without rendering.

Outputs in `outputs/`: `msa_changes.png`, `msa_redline.png`, `nda_changes.png`,
`nda_redline.png`, `msa_redline.html`, `nda_redline.html`, `msa_changes.json`,
`nda_changes.json`, `alignment_eval.json`.

## What is tested / not tested

**Tested (110 pytest tests, all passing):**
- clause parsing: numbering styles, headings, preamble/title handling, CRLF, and `.docx` parity with markdown (skipped if python-docx is missing)
- numeric extraction for money, durations (word + digit forms, hours, business days), dates in 3 formats and percentages, plus old/new pairing logic
- word diff: exact reconstruction of both versions, change ratios and word counts
- alignment on reorder, renumber, add and delete, the threshold, empty inputs and LIS move detection
- every playbook rule used by the samples, perspective weighting, the score cap and levels
- the expected flags on both sample pairs, ground-truth alignment and the absence of selected false positives
- deterministic offline summary and HTML escaping (no script injection)
- number highlighting, JSON round-trip and exact diff reconstruction from the JSON
- valid PNG files from the chart and the redline renderer
- CLI (`compare`, `demo`, `playbook`, missing file, perspectives)
- FastAPI endpoints, including input validation (422 on bad perspective, empty text, out-of-range threshold)
- LLM adapter prompt building, a fake completion function and fallback on error

**Not tested / limitations:**
- The **real LLM HTTP call** (`http_completion_fn_from_env`) has never been run against an API.
- Running the API under a live `uvicorn` server; only the in-process `TestClient` was used.
- Real-world contracts. All evaluation data is synthetic. The stress test perturbs a
  single MSA, so 100% accuracy there does not mean 100% on messy real documents
  such as tables, schedules, unnumbered or nested legal numbering (`(a)`, `(i)`),
  scanned PDFs or tracked-changes `.docx`.
- Playbook weights are hand-set heuristics, not calibrated against lawyer judgments.
  Rules are keyword and number based and can miss rephrased risks.
- Clause splits and merges (one clause becoming two) are reported as modified plus added, not as a split.
- Durations treat a month as 30 days and a year as 365 days for comparison.

## Project layout

```
redline/     parser, numeric, align, diff, classify, playbook, summary,
             llm_adapter, report, charts, pipeline, evaluate, docx_io, cli, api
data/        synthetic MSA + NDA (two versions each) and ground truth
scripts/     evaluate_alignment.py, make_docx_samples.py
tests/       pytest suite
outputs/     demo outputs produced by running the code
```
