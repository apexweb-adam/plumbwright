# Benchmarks

Everything here was measured on 27 December 2026. Three kinds of evidence, kept apart:

1. Runs of plumbwright on **five tasks written for this repository**. They are not PLE tasks and their scores are not PLE scores.
2. An analysis of **Google's published PLE run**, which used a different harness.
3. The citation check applied to **real registers from that published run**.

There is no PLE dev-set run of plumbwright yet. Section 5 says why.

## 1. plumbwright against its own bare loop

### Method

- **Tasks.** `feeder-sizing`, `fill-acceptance`, `pump-selection`, `retaining-walls` (`bench/tasks.py`) and `floor-beams` (`bench/heldout.py`). Each is a small project folder with a superseded revision, a later document that overrides an earlier one, and mixed units. Each asks for result files and a register of requirements.
- **Score.** 0.4 × share of criteria met + 0.6 if every hard criterion is met. The graders compute the right answers themselves; no model judges anything.
- **Two configurations.** *Bare* is the same model, loop and engineer prompt, without the checking tool and its instructions, the list of documents, the reminders, the hand-in check and the independent checker. The prompt still tells the engineer to check its own files. *Full* has all four of the submission's checks on, under the spending limit ($1 per run) and effort of this benchmark.
- **Code.** Harness commit `7cb97cd`, the commit the independent review passed. Every row in `bench/results/runs.jsonl` names it.
- **Sandbox.** Shell commands ran in a local sandbox without network (`bench/sandbox.py`), not in the official containers.
- **Settings.** Reasoning effort `medium`. The submission leaves the effort at the model's default, which is higher and costs more.
- **Repeats.** Planned: three runs per cell for Helium, two for Neon and 3.8 Flash. What was not reached is listed below.

### Result

Means are over tasks that both configurations finished, so both columns describe the same tasks.

| Model | Tasks finished by both | Score without checks | Score with checks | Cost without | Cost with |
|---|---|---|---|---|---|
| gemini-3.8-flash | 2 | 0.389 (0 of 2 runs meet every hard requirement) | 1.000 (2 of 2) | $0.355 | $0.375 |
| gemini-4-neon | 4 | 0.847 (6 of 8 runs meet every hard requirement) | 1.000 (4 of 4) | $0.356 | $0.596 |
| gemini-helium | 5 | 0.959 (14 of 15 runs meet every hard requirement) | 1.000 (15 of 15) | $0.152 | $0.238 |

![Every run](figures/benchmark.png)

- **Every miss of the bare loop was the same miss.** In 5 of 27 bare runs the design was right and at least one requirement that had been applied was absent from the register. In the 23 full runs this never happened (one-sided Fisher test, p = 0.04; the runs mix models and tasks, so read it as an indication).
- **Three of the five are one clause.** They come from the feeder task, on which the check for uncited requirements was tuned. Without that task it is 2 of 22 against 0 of 18, which proves nothing.
- **On the held-out task there is no gain to see.** Helium and Neon solved `floor-beams` in every bare run. Four of the five tasks are too easy to separate the configurations on these two models.
- **The full harness costs 57% more with Helium and 67% more with Neon.** The independent checker is a third of the full cost on both. It reported findings in 3 of 23 runs, and no score shows that they helped. In two Flash runs (feeder and pump) it ran out of time and reported nothing, so those are not clean results. The pump run is the only full run that missed a hard requirement.
- **The hand-in check rarely had to act.** It returned work in 5 of 23 full runs, always for softer findings: four times on `fill-acceptance` and once on `pump-selection`. It returned none of the five full feeder runs. In four of them the checker sent nothing back either, so those registers were complete at the first hand-in. The records count the tool's calls but not which command was called, and the parts were not tested separately, so this file cannot say which one made the difference.
- **The one miss of the full harness** is 3.8 Flash on the pump task. It marked a compliant but more expensive pump `REJECTED`. The assignment does not define that word, so part of the fault is mine. The score stands as graded.

### Every run

| Model | Harness | Task | Scores | Dollars | Missed |
|---|---|---|---|---|---|
| gemini-3.8-flash | bare | fill-acceptance | 0.3925 | 0.355 | register-complete (hard) |
| gemini-3.8-flash | bare | retaining-walls | 0.3846 | 0.355 | register-complete (hard) |
| gemini-3.8-flash | full | feeder-sizing | 1 | 0.350 |  |
| gemini-3.8-flash | full | fill-acceptance | 1 | 0.376 |  |
| gemini-3.8-flash | full | pump-selection | 0.3667 | 0.454 | rejections-right (hard) |
| gemini-3.8-flash | full | retaining-walls | 1 | 0.374 |  |
| gemini-4-neon | bare | feeder-sizing | 0.3862, 0.3862 | 0.351, 0.414 | register-complete (hard); register-complete (hard) |
| gemini-4-neon | bare | fill-acceptance | 1, 1 | 0.261, 0.241 |  |
| gemini-4-neon | bare | floor-beams | 1, 1 | 0.512, 0.605 |  |
| gemini-4-neon | bare | pump-selection | 1, 1 | 0.406, 0.456 |  |
| gemini-4-neon | bare | retaining-walls | 1, 1 | 0.390, 0.334 |  |
| gemini-4-neon | full | feeder-sizing | 1 | 0.545 |  |
| gemini-4-neon | full | fill-acceptance | 1 | 0.543 |  |
| gemini-4-neon | full | pump-selection | 1 | 0.686 |  |
| gemini-4-neon | full | retaining-walls | 1 | 0.608 |  |
| gemini-helium | bare | feeder-sizing | 0.3862, 1, 1 | 0.155, 0.135, 0.149 | register-complete (hard); nothing; nothing |
| gemini-helium | bare | fill-acceptance | 1, 1, 1 | 0.099, 0.105, 0.100 |  |
| gemini-helium | bare | floor-beams | 1, 1, 1 | 0.168, 0.186, 0.247 |  |
| gemini-helium | bare | pump-selection | 1, 1, 1 | 0.172, 0.149, 0.150 |  |
| gemini-helium | bare | retaining-walls | 1, 1, 1 | 0.152, 0.145, 0.162 |  |
| gemini-helium | full | feeder-sizing | 1, 1, 1 | 0.201, 0.219, 0.281 |  |
| gemini-helium | full | fill-acceptance | 1, 1, 1 | 0.225, 0.197, 0.204 |  |
| gemini-helium | full | floor-beams | 1, 1, 1 | 0.260, 0.247, 0.368 |  |
| gemini-helium | full | pump-selection | 1, 1, 1 | 0.203, 0.212, 0.266 |  |
| gemini-helium | full | retaining-walls | 1, 1, 1 | 0.247, 0.197, 0.244 |  |



### What was not reached, and why

- **Ten of sixteen 3.8 Flash runs were cut off.** The wrapper that supplies the API key ends a call after ten minutes, and a finished Flash run took 6.7 to 9.7. Only the faster runs were graded, so the Flash figures are not a fair sample. The list is in `bench/results/cut.json`.
- **Neon has one run per cell in the full configuration and none on `floor-beams`.** I had set a limit of $20 for all model spending, pilots included. It stops new runs, not running ones, and the ledger closed at $21.79: $14.46 for the 50 runs above, $4.49 for 24 pilots, $2.20 for the ten cut Flash runs and $0.63 for ten other attempts that ended early during development.
- **Gemma 4 26B has no result.** Its free quota kept refusing calls (HTTP 429), so I stopped the five runs. A score would have measured the quota. Their calls are in `ledger.jsonl`, at no cost.
- **Pilots.** `pilot.jsonl` and `pilot2.jsonl` hold 24 earlier Helium runs on older code and older graders. They are kept for the record and appear in no table.

To repeat a cell, on Linux x86-64 with `GEMINI_API_KEY` set and `VENV` a Python environment with the packages listed in the README:

```
mv bench/results/ledger.jsonl bench/results/runs.jsonl /some/other/folder    # the cap counts every recorded run
export GOOGLE_GEMINI_BASE_URL=https://generativelanguage.googleapis.com
PW_EFFORT=medium python -m bench.run --model gemini-helium --task feeder-sizing --config full --repeat 3 \
    --minutes 12 --cap 5 --venv VENV --work EMPTY_FOLDER
python -m bench.summary
```

## 2. Google's published run: where the points went

`python -m bench.failures TEMPLATE` reads the Pi + Claude Opus 5.5 run that Google ships with the submission template (29 dev tasks, one run each, mean 0.491; `TEMPLATE` is a clone of [submission-template](https://github.com/physical-engineerings-last-exam/submission-template)) and runs plumbwright's file checks on the delivered files. Raw output: `bench/results/failures.json`.

| Outcome | Tasks | Points lost of 14.75 |
|---|---|---|
| No file delivered | 2 | 2.00 |
| File delivered, scored 0 | 2 | 2.00 |
| Scored above 0, up to 0.4 | 9 | 6.26 |
| Partial, 0.4 to 0.9 | 12 | 4.31 |
| Nearly full, over 0.9 | 4 | 0.18 |

The file checks raised **no blocking defect** on any of these files.

## 3. The citation check on real project registers

Eight tasks in the same published run delivered a register of requirements. `python -m bench.published TEMPLATE` rebuilds the project documents from what the public logs show and traces every row. Raw output: `bench/results/published.json`.

A row *passes* when nothing blocking is found in it. Tables, drawings and letters without numbered clauses are compared as a whole, so a wrong clause label on those is not caught. Of the 605 rows that pass, 428 were compared with a specific clause, 167 with a whole document, and 10 cite something in which no clause number could be read.

| Task | Reward | Rows | Rows with document text in the log | Rows that pass |
|---|---|---|---|---|
| lv-cable-sizing | 0.907 | 237 | 194 | 165 |
| frame-extension-method | 0.806 | 191 | 136 | 103 |
| heat-rejection-life-cycle-cost | 0.692 | 159 | 80 | 30 |
| cooling-water-flush-plan | 0.461 | 125 | 92 | 51 |
| seismic-diaphragm-shear | 0.316 | 84 | 57 | 34 |
| wind-diaphragm-shear | 0.316 | 116 | 100 | 98 |
| eor-review-corrections | 0.302 | 102 | 70 | 44 |
| roof-deck-design | 0.286 | 98 | 84 | 80 |

**Passing does not predict the reward.** The two registers with the highest share of passing rows belong to two of the lowest scores. A register can cite perfectly and describe a design that fails.

**Are the flags right?** Of the 813 rows with document text, 605 pass and 208 are flagged. I drew 24 of the 208 at random and compared them with the clause text: 18 flags are right, 0 are wrong, and 6 cannot be decided because the log holds only part of the document. The usual fault is a computed result, or a value from a data file, cited as if the clause stated it. The labels were set by Claude Opus 5.6, the model that wrote the checker, so read them as a sanity check and not as an independent measurement. They are in `bench/results/labelled.json`.

**Does it catch known defects?** Passing rows were damaged on purpose, one defect at a time, in documents with at least three numbered clauses:

| Seeded defect | Caught | Of |
|---|---|---|
| Wrong number | 138 | 138 |
| Clause that does not exist | 413 | 413 |
| Superseded document | 401 | 401 |
| Wrong clause of the right document | 180 | 229 |
| Wrong unit | 70 | 85 |

A wrong clause slips through when that clause happens to state the same number. A wrong unit slips through when the clause gives the number without a unit nearby.

## 4. The public leaderboard

`bench/results/leaderboard.json` holds the 82 model and harness pairs of the public leaderboard as read on 27 December 2026. The choice of Gemini 4 Neon rests on it: with seven public harnesses it scores 0.450 to 0.525 on the hidden set for $8.78 to $19.89 per task; Claude Opus 5.5 scores 0.464 to 0.486 for $12.87 to $42.32; Gemini Helium 0.444 to 0.484 for $2.93 to $8.00.

The dashed line at 0.138 is the least mean score that the [competition rules](https://www.kaggle.com/competitions/physical-engineerings-last-exam) accept for a prize.

![Leaderboard](figures/leaderboard_frontier.png)

## 5. What has not been measured

- **No PLE dev-set run exists yet.** The dev set is behind an access form that a person has to sign, and the official runner needs Docker, which this machine does not have. Nothing in this file is a PLE score of plumbwright.
- The Claude and OpenAI-style connections are tested against recorded message shapes, not live endpoints. I had no key for them.
- The checks were designed with the feeder task in view. The list of uncited requirements was tuned on it. `floor-beams` was written afterwards and was not used for tuning.
- The graders of the own tasks do not judge wording, the unit column of the register, or the memo text beyond the numbers it must contain.
- Prices are list prices of 27 December 2026 (`plumbwright/models.py`), with cached input at its own rate.
