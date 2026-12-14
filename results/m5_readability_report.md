# M5 readability report (readability only, no faithfulness)

Scored with `clearmed.eval_harness.readability_report` after `strip_markdown`. Target: Flesch-Kincaid ≤ 8 on ≥ 80% of outputs.

| Version | Mean FK | Mean SMOG | At grade 8 or below | Mean words |
|---|---|---|---|---|
| baseline | 8.84 | 11.30 | 40% | 344 |
| v1 | 7.79 | 10.55 | 55% | 315 |
| v2 | 7.45 | 10.20 | 65% | 129 |
| v3 | 7.59 | 10.40 | 60% | 179 |

PLABA test split (110 abstracts): technical mean FK 14.8, expert rewrites mean FK 13.33, expert rewrites at grade 8 or below: 1%.

Baseline FK vs Ariv's labelled errors per output: Spearman 0.32 (p=0.17, n=20).
