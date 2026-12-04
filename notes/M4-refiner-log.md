M4 · Refiner log

11/18

- Changed DEFAULT_MODEL to ollama/qwen3.5:2b. The shared call_model() in models.py hung on qwen because thinking was left on (no answer after 6+ min). Fixed on main: Nicole added think=False to call_model(), and refine() works on qwen and gemma through it.
- refine() blanks each flagged phrase out of its sentence, has the model fill only the blank from the source facts, and rebuilds the sentence from the original text.
- refine() rejects any fill that changes text outside the blank or puts the wrong words back. It returns a faithful draft without calling the model.
- Furosemide: "Take your water pill 40 mg twice a day." -> "Take your water pill 40 mg daily." 6 of 6 test cases pass.
- Fixed the 2-sentence case (was 5 of 6): the model stuffed unrelated source facts into the blank ("daily, with potassium 3.1 (low)"), and the check matched the "." in "3.1" as the end of the sentence. Now the end of the sentence has to match the end of the reply, and the model only gets source facts that share a word with the sentence it's fixing.
- Real baseline drafts (saved in results/refiner_test_drafts.csv):
  - Fixed IDDM/NIDDM (-> "type 1"/"type 2").
  - Replaced "dialysis" with "insulin and glucose", which is also wrong.
  - Replaced 1 of 3 "Nerve Growth Factor" with "serotonin", also wrong (NA = noradrenaline).
  - Added the missing perphenazine fact to the clozapine draft.
  - No case changed text outside the flagged spots.
- Sending the whole draft failed: qwen removed 0 of 6 wrong phrases, echoed the prompt back, and took 9–14 s per draft.
- timing.py: timed(func, *args) times any agent call and logs timestamp, file, step (m1–m5), function, model, seconds, status, and notes to results/latency_log.csv.
- Latency: refine() takes 0.3–1 s on short drafts and 0.6–7 s on long ones (was up to 12 s before the source fact filter).

12/3

- Pilot test: the 10 PLABA pairs are now picked at random with seed 42 (the first 10 of the benchmark sample), so they're the same every run. Re-ran both models on them and re-annotated every output.
- Mistakes are in results/pilot_errors.csv (124 rows, 7 error types, high/medium/low severity, notes column). One row per mistake, each counted once; made-up content is always addition. Per output: qwen 6.3 on PLABA and 7.7 on MTSamples, gemma 3.8 on PLABA (5.5 / 7.3 / 3.3 without wrong_frame, which comes from the prompt). All 10 high-severity mistakes are qwen's, mostly reversals (raise vs. lower, before vs. after menopause).
- qwen gets things wrong or makes them up; gemma mostly leaves things out (16 of its 38 mistakes are omissions).
- Baseline speed on the pilot: qwen 11.5 s and gemma 6.1 s per PLABA abstract. qwen took 11–22 s per MTSamples note (saved in results/pilot_mtsamples_baseline.csv).
- Benchmark: python -m clearmed.benchmark runs 25 PLABA + 10 MTSamples (seed 42) on both models into results/benchmark_baseline.csv. Averages: qwen 9.2 s / 323 words, gemma 6.0 s / 262 words on PLABA; about the same on MTSamples.
- Open:
  - Pass atoms to refine() in pipeline.py (shared code, check with the team).
  - Wrap each pipeline node with timed() (shared code).
  - Agree with M3 on the verdict format: exact wrong words from the draft, and the missing fact for each omission.
  - Annotate the benchmark outputs (only timing and length so far).
