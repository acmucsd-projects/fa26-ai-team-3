# M5 Readability log (Laura)

Gold set: **not used** anywhere below. Data = M4's 20 PLABA baseline outputs (`results/baseline_log.csv`),
the PLABA test split (`data/plaba_test.csv`) and 3 MTSamples notes.
Reproduce everything (no model calls, a few seconds): `python week5/m5_week5_analysis.py`

## What I worked on this week

- Moved my notebook work into the package:
  - `eval_harness.py`: `strip_markdown`, `readability_report`, `load_glossary` + `glossary_jargon`, `real_numbers` + `numbers_kept`.
  - `agents/readability.py`: all prompt versions in one `PROMPTS` dict, `polish(draft, version=...)`, and `polish_structured()`.
- Scored medical jargon with the M2 glossary (50 terms).
- Made 5 figures (`results/figures/m5_*.png`).
- Wrote a readability-only report (`results/m5_readability_report.md`).
- Compared readability against M4's labelled error table.

## Prompt versions + structured output

All versions live in `PROMPTS = {"v1", "v2", "v3"}` in `agents/readability.py`. `polish()` stays the pipeline entry point, and **v1 is still the default**.

`polish_structured()` returns one record per call:

| Field | What it holds |
|---|---|
| `version` | which prompt version ran |
| `model` | which model ran it |
| `prompt` | the full prompt text |
| `skipped` | True if the draft was already readable and left untouched |
| `seconds` | time taken |
| `draft` / `output` | the text before and after |
| `before` / `after` | readability scores for each |
| `numbers_kept` | share of the draft's real numbers that survived |

This means every experiment is logged in the same shape. `skip_if_readable=True` measures first and leaves drafts already at FK ≤ 8 untouched.

## Why the v2 rules (short)

v1 only says "get to grade 8, keep every fact," so it never says *what* to cut. Each v2 rule targets a failure I saw in the baseline outputs and M4's notes:

| v2 rule | What I saw |
|---|---|
| Copy numbers exactly | "t.i.d." became "twice a day" |
| Add nothing | M4 logged 11 added claims |
| Short sentences | FK rewards them |
| No greeting or markdown | 85% of outputs opened with "Hi there!"; 100% used markdown |
| Don't make it longer | outputs were 1.3–2.4× the human rewrite |

## v1 vs v2 (+ v3): results and thoughts

| | Baseline | v1 | v2 | v3 |
|---|---|---|---|---|
| Mean FK | 8.84 | 7.79 | 7.45 | 7.59 |
| At grade 8 or below | 40% | 55% | 65% | 60% |
| Words (human ≈ 187) | 344 | 315 | 129 | 179 |
| Real numbers kept | — | 78% | 43% | 48% |

**v2** reads easiest and fixed the formatting, but it **summarized**: 129 words, and it lost real numbers (years, percentages, an odds ratio). The likely cause is the "don't make it longer" rule.

**v3** drops that rule. It lands at about the human length and keeps every number on gemma's shorter drafts, but still compresses qwen's long drafts.

**None of the three reaches the 80% target.** Readability gains came with fact loss. Next steps:
- polish long drafts in chunks
- check facts against the atoms with the Verifier

*(`numbers_kept` now also ignores markdown-styled list numbering, so the values are slightly higher than in last week's update.)*

## Is FK ≤ 8 realistic for PLABA?

**No.** Last week's 20 pairs: **0/20** expert rewrites reached grade 8. On the full PLABA test split (110 abstracts):

| | Mean FK | At grade 8 or below |
|---|---|---|
| Technical abstracts | 14.8 | 0% |
| Expert plain rewrites | 13.3 | **1%** |

Experts lower the grade by only about 1.5 levels. That's because they keep necessary terms and add explanations, which makes sentences longer, and FK counts length as difficulty.

On research abstracts, grade 8 mostly means deleting content. So I suggest:
1. keep FK ≤ 8 as the target for **clinical notes** (MTSamples outputs already score about grade 5–9)
2. for PLABA, report the **drop in grade vs. the source** and compare against the human rewrite, instead of a pass/fail at 8

## Readability, reported separately

These numbers are readability only, with no faithfulness mixed in (`results/m5_readability_report.md`):

| Version | Mean FK | Mean SMOG | At grade 8 or below | Mean words |
|---|---|---|---|---|
| Baseline | 8.84 | 11.30 | 40% | 344 |
| v1 | 7.79 | 10.55 | 55% | 315 |
| v2 | 7.45 | 10.20 | 65% | 129 |
| v3 | 7.59 | 10.40 | 60% | 179 |

What this shows:
- **Readability alone looks like steady progress**, but it can't tell good simplification from deletion. That's why it needs its own line in the results, next to (not merged with) faithfulness.
- **SMOG runs about 2.5 grades higher than FK** on the same text, so the pass rate depends on the formula. FK stays official; we report SMOG next to it.

## Medical jargon with the M2 glossary

`glossary_jargon()` counts M2 glossary terms in a text (the term **or any of its aliases**, e.g. "SUI", from Andrew's Dec 1 glossary update), and whether each one is explained (followed by "(…)").

| | Baseline | v1 | v2 | v3 |
|---|---|---|---|---|
| Glossary terms per output | 2.30 | 1.95 | 1.25 | 1.90 |

v2 removed the most terms, but partly by deleting the content around them. Very few terms are explained in any version.

**Caveat:** the glossary has 50 terms (64 aliases) and covers only some of the 10 baseline abstracts; definitions are still unverified (M2). Treat this as a first real medical-jargon signal, not a final metric. `jargon_density` (Dale-Chall) is still reported, but it mostly flags everyday words.

## Using M4's error table (re: "retry after Ariv quantifies the mistakes")

M4's `results/baseline_errors.csv` labels **67 errors** in the 20 baseline outputs:

| Error type | Count |
|---|---|
| Omission | 20 |
| Wrong fact | 17 |
| Addition | 11 |
| Other | 19 |

Severity: 7 high, 42 medium, 18 low.

Readability doesn't predict these errors: baseline FK vs number of errors gives Spearman 0.32 (p = 0.17, n = 20), which is not significant. **So a readable output is not a more accurate one.**

To retry properly, the polished v1/v2/v3 outputs need the same kind of error labels (by hand, or by the Verifier). Then we can see whether polishing **adds** errors, not just whether it drops numbers.

## Clinical notes (MTSamples, 3 notes)

On real notes, the biggest fact loss happens **before** Readability runs. For example, the baseline turned "ibuprofen two to three tabs t.i.d." into "use ibuprofen to manage the pain," and dropped the surgery date. Polishing can't restore what's missing from the draft, which supports checking facts against the Extractor's atoms.

## Caveats

- Polish runs used `gemma2:2b`. `DEFAULT_MODEL` on main is now `qwen3.5:2b`, so new runs will use qwen.
- n = 20 outputs from 10 abstracts: this is for choosing a direction, not for final numbers.

## Figures (`results/figures/`)

- `m5_fk_by_version.png`: grade per output for baseline / v1 / v2 / v3
- `m5_tradeoff.png`: pass rate vs real numbers kept
- `m5_length.png`: words per version vs the human rewrite
- `m5_plaba_fk_realistic.png`: PLABA technical vs expert FK distribution
- `m5_glossary_jargon.png`: glossary terms per output

## Team sync (Dec 4)

- **M2 (Andrew):** new glossary schema (`term`, `aliases`, `definition`, `review_status`) → `glossary_jargon()` now matches aliases too. The pipeline now stores retrieved `definitions` in the state; Readability could reuse them to explain terms consistently (idea, not built).
- **M3 (Eric):** the Verifier now checks sentence by sentence (`find_unsupported`, `find_omission`, `merge_claims`) against a written rubric of what's a critical omission. His plan grades 10 M4 baseline outputs + 10 deliberately unfaithful drafts. **Proposal:** add my polished v1/v2/v3 outputs of the same 10 abstracts as a third group. That replaces my rough `numbers_kept` with a real faithfulness score, and answers "retry after the mistakes are quantified."
- **Calibration note:** Eric's κ ranges 0.29–0.83 across seeds with n ≈ 11–14. Small samples swing a lot, which also applies to my n = 20 results.
- **M4 (Ariv):** `baseline_errors.csv` is used above. `DEFAULT_MODEL` is now `qwen3.5:2b` (thinking off); my polish runs used `gemma2:2b`.

## Readability reuses M2's glossary definitions (Dec 4)

**Change:**
- `pipeline.py` (`_readability`) now passes the definitions M2's retrieval found into `polish()`.
- `readability.py` adds `GLOSSARY_RULE` + a `GLOSSARY:` block (`build_messages()`). The rule says: keep the term, add its plain meaning in parentheses the first time, and use only the glossary's meaning.
- With no definitions, `polish()` is unchanged.

**Experiment** (`week5/m5_definitions_check.py`): 13 of M4's 20 baseline outputs contain glossary terms (46 mentions). Each was polished twice with v1 on `qwen3.5:2b`, once without and once with definitions. Results in `results/m5_definitions_check.csv`.

| | Without definitions | With definitions |
|---|---|---|
| Terms explained | 5 / 46 (11%) | **36 / 46 (78%)** |
| Terms kept | 46 | 47 |
| Real numbers kept | 83% | 94% |
| Mean FK grade | 8.39 | 9.39 |
| At grade 8 or below | 6 / 13 (46%) | 2 / 13 (15%) |
| Mean words | 347 | 422 |

**Thoughts:**
- **Definitions work for their purpose:** explained terms went from 11% to 78%, the model used the glossary's meanings, and no facts were lost (numbers kept went up, not down).
- **The cost is the formula grade:** about +1 FK grade and +75 words, so fewer outputs pass grade 8. This is the same FK limitation as on PLABA: explaining a term in parentheses makes sentences longer, and FK counts that as harder, even though the patient now understands more.
- **Takeaway:** for terms that have to stay, "keep + explain" is better for patients than the FK pass rate suggests. This supports reporting readability separately from (and alongside) understanding/faithfulness, instead of optimizing FK alone.
- **Caveats:**
  - n = 13 outputs, one run, qwen only.
  - "Explained" only detects the "term (meaning)" pattern; it doesn't check the meaning is right.
  - Glossary definitions are still unverified (M2).
  - One extra glossary term appeared once (47 vs 46), so the "don't add terms" rule mostly holds.
