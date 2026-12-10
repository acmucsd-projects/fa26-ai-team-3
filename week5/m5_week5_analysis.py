"""M5 (Laura) week 5: readability report, glossary jargon, and figures for v1 / v2 / v3.

No model calls: it re-scores the outputs saved in results/ with the eval harness, so anyone can
rerun it in seconds. Does NOT touch the gold set.

Run from the repo root:   python week5/m5_week5_analysis.py
Writes:
  results/m5_scores_by_output.csv     one row per output per version (baseline, v1, v2, v3)
  results/m5_readability_report.md    readability-only summary (no faithfulness)
  results/figures/m5_*.png            figures for slides and the report
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from clearmed.eval_harness import (TARGET_GRADE, glossary_jargon, load_glossary, numbers_kept,
                                   readability_report, readability_scores)

RES, FIG = Path("results"), Path("results/figures")
FIG.mkdir(parents=True, exist_ok=True)
INK, GREY, TEAL, ORANGE = "#14213D", "#8A97AD", "#1F7A6E", "#C2410C"
COLORS = {"baseline": INK, "v1": GREY, "v2": ORANGE, "v3": TEAL}
VERSIONS = ["baseline", "v1", "v2", "v3"]
plt.rcParams.update({"font.size": 12, "axes.spines.top": False, "axes.spines.right": False})

# ── Load saved outputs ─────────────────────────────────────────────────────────
baseline = pd.read_csv(RES / "baseline_log.csv", dtype={"id": str})
runs = pd.concat([pd.read_csv(RES / "m5_polish_runs.csv", dtype={"id": str}),
                  pd.read_csv(RES / "m5_polish_runs_v3.csv", dtype={"id": str})], ignore_index=True)
errors = pd.read_csv(RES / "baseline_errors.csv", dtype={"id": str})
glossary = load_glossary()

texts = [("baseline", i, r.id, r.model, r.output, r.output) for i, r in baseline.iterrows()]
texts += [(r.version, r.row, r.id, r.baseline_model, r.polished, baseline.output[r.row]) for _, r in runs.iterrows()]

rows = []
for version, row, pid, model, text, draft in texts:
    s = readability_scores(text)
    g = glossary_jargon(text, glossary)
    rows.append({"version": version, "row": row, "id": pid, "baseline_model": model,
                 "fk": s["flesch_kincaid_grade"], "smog": s["smog_index"], "words": s["word_count"],
                 "dale_chall_jargon": s["jargon_density"], "meets_target": s["flesch_kincaid_grade"] <= TARGET_GRADE,
                 "glossary_terms": g["glossary_terms"], "glossary_explained": g["glossary_terms_explained"],
                 "numbers_kept": None if version == "baseline" else numbers_kept(draft, text)})
scores = pd.DataFrame(rows)
scores.to_csv(RES / "m5_scores_by_output.csv", index=False)

summary = scores.groupby("version").agg(
    mean_fk=("fk", "mean"), mean_smog=("smog", "mean"), pass_rate=("meets_target", "mean"),
    mean_words=("words", "mean"), numbers_kept=("numbers_kept", "mean"),
    glossary_terms=("glossary_terms", "mean"), glossary_explained=("glossary_explained", "sum"),
).reindex(VERSIONS).round(2)
print(summary.to_string())

# ── Is FK <= 8 realistic for PLABA? (all human rewrites in the test split) ─────
plaba = pd.read_csv("data/plaba_test.csv").drop_duplicates("pmid")
_, tech = readability_report(plaba.input_text.tolist())
_, human = readability_report(plaba.target_text.tolist())
human_fk = [readability_scores(t)["flesch_kincaid_grade"] for t in plaba.target_text]
tech_fk = [readability_scores(t)["flesch_kincaid_grade"] for t in plaba.input_text]
print(f"\nPLABA test split, {len(plaba)} abstracts: technical {tech}, human {human}")

# ── Do Ariv's error counts relate to readability? ──────────────────────────────
err_counts = errors.groupby(["id", "model"]).size().rename("n_errors").reset_index()
base = scores[scores.version == "baseline"].merge(err_counts, left_on=["id", "baseline_model"],
                                                  right_on=["id", "model"], how="left").fillna({"n_errors": 0})
rho, p = spearmanr(base.fk, base.n_errors)
print(f"\nBaseline FK vs number of labelled errors (Ariv): Spearman {rho:.2f} (p={p:.2f}, n={len(base)})")

# ── Figures ────────────────────────────────────────────────────────────────────
# 1. Grade per output, by version
fig, ax = plt.subplots(figsize=(9, 5), dpi=160)
for k, v in enumerate(VERSIONS):
    y = scores[scores.version == v].fk
    ax.scatter(np.full(len(y), k) + np.random.default_rng(k).uniform(-0.12, 0.12, len(y)), y,
               color=COLORS[v], alpha=0.7, s=40)
    ax.hlines(y.mean(), k - 0.3, k + 0.3, color=COLORS[v], lw=3)
    ax.text(k + 0.33, y.mean(), f"{y.mean():.1f}", va="center", fontsize=12, color=COLORS[v], fontweight="bold")
ax.axhline(TARGET_GRADE, color=ORANGE, ls="--", lw=1.5)
ax.text(-0.45, TARGET_GRADE - 0.45, "target: grade 8", color=ORANGE, ha="left", fontsize=11)
ax.set_xticks(range(4), ["Baseline\n(Ariv)", "v1\n(starter)", "v2", "v3"])
ax.set_ylabel("Flesch-Kincaid grade (lower = easier)")
ax.set_title("Every polish prompt lowers the grade; v2 the most", loc="left", fontsize=14)
fig.tight_layout(); fig.savefig(FIG / "m5_fk_by_version.png"); plt.close(fig)

# 2. The trade-off: readability pass rate vs facts kept
pol = summary.loc[["v1", "v2", "v3"]]
fig, ax = plt.subplots(figsize=(9, 5), dpi=160)
x = np.arange(3)
b1 = ax.bar(x - 0.2, pol.pass_rate * 100, 0.4, color=TEAL, label="Outputs at grade 8 or below (%)")
b2 = ax.bar(x + 0.2, pol.numbers_kept * 100, 0.4, color=INK, label="Real numbers kept (%)")
ax.bar_label(b1, fmt="%.0f%%", padding=3); ax.bar_label(b2, fmt="%.0f%%", padding=3)
ax.axhline(80, color=ORANGE, ls="--", lw=1.5); ax.text(2.45, 82, "80% goal", color=ORANGE, ha="right", fontsize=11)
ax.set_xticks(x, ["v1 (starter)", "v2", "v3"]); ax.set_ylim(0, 105); ax.set_ylabel("%")
ax.set_title("Easier text came with lost facts", loc="left", fontsize=14)
ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.1), ncol=2)
fig.tight_layout(); fig.savefig(FIG / "m5_tradeoff.png"); plt.close(fig)

# 3. Length: v2 summarized
fig, ax = plt.subplots(figsize=(9, 4.5), dpi=160)
w = summary.mean_words
bars = ax.barh(range(4)[::-1], w, color=[COLORS[v] for v in VERSIONS])
ax.bar_label(bars, fmt="%.0f words", padding=4)
ax.axvline(187, color=ORANGE, ls="--", lw=1.5); ax.text(190, -0.65, "human rewrite ≈ 187", color=ORANGE, fontsize=11)
ax.set_yticks(range(4)[::-1], ["Baseline", "v1", "v2", "v3"]); ax.set_xlabel("Average words per output")
ax.set_title("v2 cut too much; v3 lands near the human length", loc="left", fontsize=14)
fig.tight_layout(); fig.savefig(FIG / "m5_length.png"); plt.close(fig)

# 4. Is FK <= 8 realistic for PLABA?
fig, ax = plt.subplots(figsize=(9, 5), dpi=160)
bins = np.arange(4, 26, 1)
ax.hist(tech_fk, bins=bins, color=INK, alpha=0.55, label=f"Technical abstracts (mean {np.mean(tech_fk):.1f})")
ax.hist(human_fk, bins=bins, color=TEAL, alpha=0.75, label=f"Expert plain rewrites (mean {np.mean(human_fk):.1f})")
ax.axvline(TARGET_GRADE, color=ORANGE, ls="--", lw=2)
ax.text(TARGET_GRADE - 0.2, ax.get_ylim()[1] * 0.92, "grade 8", color=ORANGE, ha="right", fontsize=11)
ax.set_xlabel("Flesch-Kincaid grade"); ax.set_ylabel("Number of abstracts")
ax.set_title(f"Only {human['pass_rate']:.0%} of expert PLABA rewrites reach grade 8 (n={len(plaba)})", loc="left", fontsize=14)
ax.legend(frameon=False)
fig.tight_layout(); fig.savefig(FIG / "m5_plaba_fk_realistic.png"); plt.close(fig)

# 5. Glossary jargon
fig, ax = plt.subplots(figsize=(9, 4.5), dpi=160)
g = summary.glossary_terms
bars = ax.bar(range(4), g, color=[COLORS[v] for v in VERSIONS])
ax.bar_label(bars, fmt="%.2f", padding=3)
ax.set_xticks(range(4), ["Baseline", "v1", "v2", "v3"]); ax.set_ylabel("Glossary terms per output")
ax.set_title("Medical terms from the M2 glossary left in the text", loc="left", fontsize=14)
fig.tight_layout(); fig.savefig(FIG / "m5_glossary_jargon.png"); plt.close(fig)

# ── Readability-only report ─────────────────────────────────────────────────────
lines = ["# M5 readability report (readability only, no faithfulness)\n",
         "Scored with `clearmed.eval_harness.readability_report` after `strip_markdown`. "
         "Target: Flesch-Kincaid ≤ 8 on ≥ 80% of outputs.\n",
         "| Version | Mean FK | Mean SMOG | At grade 8 or below | Mean words |", "|---|---|---|---|---|"]
for v in VERSIONS:
    s = summary.loc[v]
    lines.append(f"| {v} | {s.mean_fk:.2f} | {s.mean_smog:.2f} | {s.pass_rate:.0%} | {s.mean_words:.0f} |")
lines += ["", f"PLABA test split ({len(plaba)} abstracts): technical mean FK {tech['mean_fk']}, "
          f"expert rewrites mean FK {human['mean_fk']}, expert rewrites at grade 8 or below: {human['pass_rate']:.0%}.",
          "", f"Baseline FK vs Ariv's labelled errors per output: Spearman {rho:.2f} (p={p:.2f}, n={len(base)})."]
(RES / "m5_readability_report.md").write_text("\n".join(lines) + "\n")
print("\nWrote results/m5_scores_by_output.csv, results/m5_readability_report.md, results/figures/m5_*.png")
