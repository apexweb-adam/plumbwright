# Plumbwright: clause-by-clause register verification for Physical-Engineering's Last Exam

Most lost points come from requirements that were met but never written down. Plumbwright checks the register against the documents, clause by clause.

Evaluated harness commit: `8890b54b35aa20ec9dc5a442d248a1965245ed3a` (PLE dev set `a10b6d1b56534e2b029615b9df903e13d0a20ad7`; see the submitted GitHub HEAD SHA for the Stage 2 `submission.yaml`, 12th `checks` artifact, and writeup updates).

![Cover](figures/cover.png)

**Summary.** Under a $0 local development budget, we evaluated Plumbwright across **all 12 of the 12 programmatic `checks` tasks** in the 29-task PLE dev set (9 usable deliverables, 3 empty, 17 unrun `checks-judge`/`rubric` tasks requiring a paid LLM judge and/or ~17 GB world images; programmatic checks only, no LLM judge). Eleven tasks ran on local **`google/gemma-4-26B-A4B-it`** (`Q4_K_M`, 4B-active MoE via `llama.cpp`, 32k context, 100-call cap) and the 12th (`data-hall-mep-routing-offset`) ran on local **`Qwen3-8B`** (`Q4_K_M`, 8.2B dense, 32k context, 50-call cap). Across all 12 measured tasks, `data-hall-device-takeoff` scored **0.070** and 11 tasks scored **0.000**, yielding a **0.0058** mean on the 12 measured tasks (**0.0063** on the 11 Gemma tasks; **0.0024** over all 29 dev tasks). For free Stage 2 evaluation on the 56 hidden tasks, `submission.yaml` targets **`google-cloud/gemini-4-neon`** (`PW_MAX_DOLLARS="40"`, default 1,200 tool calls, 60 checker calls, 300k compaction threshold within Neon's 1M window and the 6-hour / 100M-token Stage 2 budget).

---

## 1. Insight & Failure Analysis (25%)

Engineering packages in PLE contain conflicting revisions: a baseline standard allows 3% voltage drop, a project addendum tightens it to 2%, and an archived spec says 5%. Sixteen of the 29 dev tasks require a constraint register linking each requirement to its document, clause, and value. Under PLE's scoring rule `0.4 p + 0.6 [h=1] O'`, a constraint counts only when satisfied **and** registered; one missing hard-constraint row zeroes the 0.6 optimization term.

In Google's published template run (Pi + Claude Opus 5.5, 29 dev tasks, mean 0.491, 14.75 points lost), missing files accounted for only 2.00 points and Plumbwright's file checks found zero blocking file defects in the other 27 tasks, while 6.26 lost points sat in 9 tasks scoring 0 to 0.4 where designs missed hard requirements.

Running Plumbwright locally in official PLE Docker containers across all 12 programmatic `checks` tasks exposes six distinct root causes alongside the 17 unrun judge/world tasks:

![Failure breakdown across all 29 PLE dev tasks](figures/ple_dev29_failure_breakdown.png)

| Root cause across all 29 PLE dev tasks | Tasks | Exact tasks & evidence |
|---|---:|---|
| Partial credit (hard constraints incomplete) | 1 | `data-hall-device-takeoff` (**0.070**, `p=4/23`, `h=4/14`, valid zip) |
| Valid archive, 0 register forfeits, engineering math miss | 3 | `wind-diaphragm-shear`, `division-26-specifications` (0 forfeits), `mv-conveyance-study` (0/5 forfeits) |
| Live register forfeit (hit cap before hand-in gate) | 1 | `cooling-water-flush-plan` (**11 missing IDs `R03`..`R32` forfeited 11 families**) |
| Delivered archive not gradable (`valid=0.0`) | 1 | `heat-rejection-life-cycle-cost` (0 gradable items after checker pass) |
| Delivered script runtime crash (`ERR_EXEC`) | 2 | `data-hall-mep-routing` (line 64 exit 1), `data-hall-mep-routing-offset` (`NameError` line 19) |
| Runaway output loop + invalid IFC schema | 1 | `data-center-site-model` (301,868 output tokens in 5 tool calls, `IFC_INVALID`) |
| Empty / no submission (32k compaction + 100-call cap) | 3 | `roof-deck-design` (6 comp.), `seismic-diaphragm-shear` (8 comp.), `frame-extension-method` (14 comp.) |
| Unrun (`$0` rule: paid LLM judge and/or 17 GB world images) | 17 | 3 `checks-judge` (`eor-review-corrections`, `foundation-strategy`, `lv-cable-sizing`) + 14 `rubric` |

**Harness fixes tied to measured deltas (pre-fix `smoke-roof-deck` vs post-fix 12-task run):**

| Commit | Harness change | Before (pre-fix trace) | After (measured 12-task delta) |
|---|---|---|---|
| `788dfc0` | Classify HTTP 500 unsupported-image error as `Rejected` | Hard crash on text-only GGUF `image_url` | **0** image crashes; auto-strips images and continues |
| `1a4c3a3` | Accept single-file paths in `pw.pyz --docs` | CLI error when model passes file instead of dir | **0** `--docs` loader failures across all 12 tasks |
| `2371c69` | Block wrong-path hand-ins, nudge checker before cap, adapt `compact_at` | `smoke-roof-deck`: 9 `ContextOverflow` errors, wrong `/filesystem/output/` zip accepted, checker timed out at 60 calls with **0** findings | **0** wrong-dir hand-ins accepted; **4/4** live checker runs (3 Gemma at 21 calls with 2-3 findings + 1 Qwen3 at 3 calls) closed cleanly before cap |
| `8890b54` | Add `PW_MAX_CALLS`/`PW_REVIEW_CALLS` + absolute project folder | Unpriced local model spun 300+ calls toward 1,200 | Bounded every unpriced run cleanly to 100/25 (Gemma) and 50/12 (Qwen3) |

---

## 2. Engineering Reasoning (25%)

![Architecture](figures/architecture.png)

Plumbwright puts deterministic code in charge of verification and keeps the model loop simple:

1. **Single engineer loop (`harness.py`, `plumbwright/agent.py`).** One conversation owns shell, file, image, and MCP tools, declares output paths early (`set_outputs`), receives milestone nudges when outputs are missing, and compacts old tool outputs into a handover note before context overflow.
2. **Zero-token deterministic checker (`pw.pyz`, `plumbwright/toolkit/`).** Deployed inside each task container as a standalone Python zipapp, `pw.pyz` splits PDF, DOCX, XLSX, DXF, CSV, and text files into numbered clauses, flags superseded revisions, checks every register row (live document, real clause, matching number and unit), lists uncited requirement clauses (for documents under 40 clauses), and recomputes calculation sheets with dimensional unit checking.
3. **Hard-vs-soft hand-in gate (`Task.hand_in`).** Missing files, wrong output folders, or broken workbooks block hand-in up to 4 times; softer text findings return work at most once so false alarms do not damage valid calculations.
4. **Independent fresh-context checker (`Task.review`).** Starts with an empty context from the prompt, documents, and outputs only, blocks access to the engineer's scripts via `designer_files()`, and runs one bounded review pass.

**Deterministic checker accuracy (non-PLE logs):** Rebuilding the 8 register-bearing tasks from Google's public Opus 5.5 template logs and injecting single-row defects, `pw.pyz` caught **138/138** wrong numbers, **413/413** nonexistent clauses, **401/401** superseded documents, **180/229** wrong clauses in the right document, and **70/85** wrong units. Across 813 real logged rows, 605 passed and 208 were flagged (in a 24-row spot check, 18 were true defects, 0 false positives, 6 undecidable from partial logs).

---

## 3. Cross-Model Generalizability (15%)

`plumbwright/models.py` unifies three native wire protocols selected automatically from evaluator environment variables (`from_env()`): native **Gemini SSE** (preserving thought signatures, `maxOutputTokens=32,000`, `thinkingLevel`), native **Anthropic Messages** (explicit `cache_control` breakpoints, thinking blocks, no forbidden parameters), and **OpenAI Chat Completions** (streaming tool calls for open-weight models).

We empirically tested **three local open-weight models** ($0 spend, same `llama.cpp --jinja` OpenAI adapter) plus **three Gemini API models** on our separate 5-task deterministic `bench/` suite (non-PLE, commit `7cb97cd`):

| Model (wire protocol) | Benchmark scope | Tool calls / behavior | Measured score |
|---|---|---|---|
| `Gemma 4 26B-A4B-it` Q4 (OpenAI) | 11 official PLE `checks` tasks (32k ctx, 100 cap) | 993 tool calls, 8/11 files, 3 checker runs | **0.0063** mean (peak **0.070** on `takeoff`) |
| `Qwen3-8B` Q4 (OpenAI) | 1 official PLE `checks` task (`mep-routing-offset`) + 5 `bench/` tasks (`bare` / `full`, 3.5m cap) | Native tool calls worked: 250 s full hand-in + checker loop on PLE (`solution.py` `ERR_EXEC`); 3/5 nonzero `bare` on `bench/` | **0.000** PLE (`offset`); **0.054** `bare` vs **0.000** `full` on `bench/` (`<think>` timed out `full` under 3.5m) |
| `Qwen2.5-Coder-7B-Instruct` Q4 (OpenAI) | 4 official PLE `checks` tasks (`offset`, `wind`, `takeoff`, `roof`) + 10 `bench/` runs (`5 bare + 5 full`) | **0 tool calls** on all 14 runs (no native tool-call template; wrote markdown code blocks); halted cleanly at `silent >= 4` (20-242 s/task) | **0.000** PLE (4 tasks); **0.000** `bench/` (10 runs) |
| `Gemini 4 Neon` (Gemini SSE) | 5-task synthetic `bench/` (4 tasks, 12 runs, non-PLE) | Native tool calls + `pw.pyz` | **0.847** `bare` -> **1.000** `full` (+67% cost) |
| `Gemini Helium` (Gemini SSE) | 5-task synthetic `bench/` (5 tasks, 30 runs, non-PLE) | Native tool calls + `pw.pyz` | **0.959** `bare` -> **1.000** `full` (+57% cost) |
| `Gemini 3.8 Flash` (Gemini SSE) | 5-task synthetic `bench/` (2 tasks, 4 runs, non-PLE) | Native tool calls + `pw.pyz` | **0.389** `bare` -> **1.000** `full` |

**Cross-model takeaway:** On open-weight models, native tool-call template fidelity is a sharp binary cliff (`Qwen2.5-Coder-7B`: 0 tool calls vs `Qwen3-8B` and `Gemma 4 26B`: full agentic loops). Above that cliff, reasoning verbosity (`Qwen3-8B` `<think>` timeout; `Gemma 4` 302k-token stall) and 32k compaction dominate before engineering math. Stage 2 targets **`google-cloud/gemini-4-neon`** (verified live on `bench/` and in 324 passing unit/protocol tests).

---

## 4. Efficiency & Scaling (20%)

![Score vs cost](figures/score_vs_cost.png)

**Efficiency table across all 12 measured PLE `checks` tasks ($0 API spend, Colab GPU):**

| Task (`checks`, 12/12 measured) | Local model | Score | Wall-clock (s) | Tool / Model calls | Prompt tok (Cache %) | Output tok |
|---|---|---:|---:|---:|---:|---:|
| `data-hall-device-takeoff` | Gemma 4 26B | **0.070** | 4,968 | 100 / 102 | 1.74M (93.6%) | 109.1k |
| `wind-diaphragm-shear` | Gemma 4 26B | 0.000 | 1,653 | 88 / 109 | 1.88M (96.1%) | 34.4k |
| `division-26-specifications` | Gemma 4 26B | 0.000 | 3,965 | 100 / 127 | 2.01M (82.5%) | 81.5k |
| `mv-conveyance-study` | Gemma 4 26B | 0.000 | 4,191 | 100 / 106 | 1.72M (87.6%) | 78.1k |
| `heat-rejection-life-cycle-cost` | Gemma 4 26B | 0.000 | 3,193 | 100 / 126 | 2.21M (86.5%) | 62.7k |
| `cooling-water-flush-plan` | Gemma 4 26B | 0.000 | 5,960 | 100 / 107 | 1.78M (85.2%) | 141.9k |
| `data-hall-mep-routing` | Gemma 4 26B | 0.000 | 6,509 | 100 / 107 | 1.29M (86.9%) | 169.0k |
| `data-hall-mep-routing-offset` | Qwen3-8B | 0.000 | 250 | 6 / 8 | 0.03M (71.6%) | 9.1k |
| `data-center-site-model` | Gemma 4 26B | 0.000 | 11,530 | 5 / 14 | 0.12M (87.4%) | 301.9k |
| `roof-deck-design` | Gemma 4 26B | 0.000 | 2,794 | 100 / 107 | 1.53M (83.6%) | 54.9k |
| `seismic-diaphragm-shear` | Gemma 4 26B | 0.000 | 2,643 | 100 / 108 | 1.15M (75.4%) | 51.9k |
| `frame-extension-method` | Gemma 4 26B | 0.000 | 6,122 | 100 / 114 | 1.53M (57.2%) | 85.6k |
| **Total (12/12 `checks`)** | **2 local models** | **0.0058** | **53,778 (14.94h)** | **999 / 1,135** | **16.99M (84.2%)** | **1.18M** |

**Scaling from local dev to Stage 2:** Append-only history yielded **84.2% KV-cache hit rate** across 16.99M prompt tokens. Local 32k VRAM and 100-call caps prevented 10/11 Gemma runs from reaching hand-in. For Stage 2 (6 hours, 100M tokens/task), `submission.yaml` drops those local throttles, restoring `1,200` tool calls, `60` checker calls, `300k` compaction, and `PW_MAX_DOLLARS="40"` (2x to 4x above published Neon leaderboard costs of $8.78 to $19.89/task). `pw.pyz` uses zero tokens; the independent checker adds ~33% cost and can be disabled via `PW_REVIEW=0`.

---

## 5. Clarity, Visuals & Limitations (15%)

All four figures come directly from logged measurements with zero dataset drawings or personal data: [cover.png](figures/cover.png), [architecture.png](figures/architecture.png), [score_vs_cost.png](figures/score_vs_cost.png), and [ple_dev29_failure_breakdown.png](figures/ple_dev29_failure_breakdown.png). `python3 demo.py` reproduces the offline register-forfeit fix (`0.386 -> 1.000`) in 0.0 s with zero keys.

**Honest limitations:** (1) 17 of 29 dev tasks are unrun (3 `checks-judge`, 14 `rubric`) under our $0 spend rule and 3.3 GB root-disk limit; (2) committed `artifacts/` come from constrained local Q4 models (`Gemma 4 26B` + `Qwen3-8B`), not from Stage 2 target `google-cloud/gemini-4-neon`; (3) `pw.pyz` validates text/tables/units and does not yet execute `solution.py` smoke checks or `ifcopenshell` `IfcProject` gates.

*Writeup/docs: CC BY 4.0. Code: Apache-2.0 (`LICENSE`). Judge used in local dev run: none (12 programmatic `checks` tasks only).*
