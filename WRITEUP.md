# plumbwright: a requirement you met but did not write down is worth nothing

Evaluated artifact-generating harness commit: `8890b54b35aa20ec9dc5a442d248a1965245ed3a` (PLE dev set revision `a10b6d1b56534e2b029615b9df903e13d0a20ad7`; see the submitted GitHub commit SHA in the competition header for the Stage 2 `submission.yaml` switch and documentation updates, with `artifacts/` unchanged).

![Cover](figures/cover.png)

**Summary.** plumbwright is a single-agent engineering harness built around one empirical failure mode in Physical-Engineering's Last Exam (PLE): losing most of the score because a design satisfied a requirement in calculation but omitted or mis-cited it in the constraint register. Under a $0 local development budget, we generated our committed `artifacts/` on **11 of the 29 public dev tasks** (11 of 12 programmatic `checks` tasks; 8 usable, 3 empty, 18 unrun/missing) using open-weights **`google/gemma-4-26B-A4B-it`** (`Q4_K_M`, 4B active MoE via `llama.cpp`, 32k context, 100-call cap, programmatic checks only, no LLM judge). That constrained local subset scored **0.070** on `data-hall-device-takeoff` and **0.000** on the other 10 measured tasks (**0.0063** mean over 11 measured tasks; **0.0024** over all 29 dev tasks). For free Stage 2 evaluation on the 56 hidden tasks, `submission.yaml` targets **`google-cloud/gemini-4-neon`** with Stage 2 budget settings (`PW_MAX_DOLLARS="40"`, default 1,200 tool-call cap, 60 checker calls, 300k-token compaction threshold within Neon's 1M window and the 6-hour / 100M-token Stage 2 envelope).

---

## 1. Insight & Failure Analysis (25%)

Engineering assignments in PLE present conflicting project folders: a national code allows 3% voltage drop, a project addendum tightens it to 2%, and an archived revision states 5%. Sixteen of the 29 dev tasks require a constraint register tying every requirement to its governing document, clause, and value. Under PLE's scoring rule `0.4 p + 0.6 [h=1] O'`, a constraint counts only when satisfied **and** registered, and violating or forfeiting any hard constraint zeroes the 0.6 optimization term.

Analyzing Google's published template run (Pi + Claude Opus 5.5, 29 dev tasks, mean 0.491, 14.75 points lost) showed that missing files cost only 2.00 points and plumbwright's file checks found zero blocking file defects across the other 27 tasks; the largest loss (6.26 points across 9 tasks scoring 0 to 0.4) came from missed hard requirements.

Running plumbwright locally on the official PLE Docker containers (`eval/run.py --trials 1`) against `google/gemma-4-26B-A4B-it` (`Q4_K_M`, 32k context, 100-call cap) gave a direct failure breakdown across all 29 dev tasks (distinguishing the 11 measured `checks` tasks from the 18 unrun tasks):

![Failure breakdown across all 29 PLE dev tasks](figures/ple_dev29_failure_breakdown.png)

| Task (`checks` subset, 11 of 29 dev tasks) | Score | Time (s) | Prompt / Out tok | Handovers | Checker | Deterministic grader outcome |
|---|---:|---:|---:|---:|:---:|---|
| `data-hall-device-takeoff` | **0.070** | 4,968 | 1.74M / 109k | 2 | No | Valid zip, `p=4/23`, `h=4/14`, `O'=0.000` |
| `wind-diaphragm-shear` | 0.000 | 1,653 | 1.88M / 34k | 0 | Yes (2) | Valid zip (7 items), clean hand-in, `feasible_all=False` |
| `division-26-specifications` | 0.000 | 3,965 | 2.01M / 81k | 6 | Yes (3) | Valid zip (4 sections), **0 register forfeits** |
| `mv-conveyance-study` | 0.000 | 4,191 | 1.72M / 78k | 4 | No | Valid zip (5 circuits), **0/5 register forfeits** |
| `heat-rejection-life-cycle-cost` | 0.000 | 3,193 | 2.21M / 63k | 4 | Yes (3) | Delivered zip, `valid=0.0` (0 gradable items) |
| `cooling-water-flush-plan` | 0.000 | 5,960 | 1.78M / 142k | 5 | No | Delivered zip (6 items), **11 register forfeits** (`R03`..`R32`) |
| `data-hall-mep-routing` | 0.000 | 6,509 | 1.29M / 169k | 4 | No | Delivered `solution.py`, `ERR_EXEC` (exit 1 at line 64) |
| `data-center-site-model` | 0.000 | 11,530 | 0.12M / 302k | 0 | No | Delivered `model.ifc`, `IFC_INVALID` (0 `IfcProject`) |
| `roof-deck-design` | 0.000 | 2,794 | 1.53M / 55k | 6 | No | `ERR_NO_SUBMISSION` (empty; hit 100 calls) |
| `seismic-diaphragm-shear` | 0.000 | 2,643 | 1.15M / 52k | 8 | No | `ERR_NO_SUBMISSION` (empty; hit 100 calls) |
| `frame-extension-method` | 0.000 | 6,122 | 1.53M / 86k | 14 | No | `ERR_NO_SUBMISSION` (empty; hit 100 calls) |

**Unrun tasks (18 of 29, counted 0 in the 29-task mean):** 1 programmatic `checks` task (`data-hall-mep-routing-offset`, stopped at 32/100 calls before a host cutover), 3 `checks-judge` tasks (`eor-review-corrections`, `foundation-strategy`, `lv-cable-sizing`), and 14 `rubric` tasks skipped under our $0 spend rule (no paid LLM judge API and no ~17 GB world images).

**Four concrete failure modes observed in the 11 measured traces:**
1. **32k context compaction + 100-call cap (3 empty tasks; 10 of 11 stopped before accepted hand-in):** Local T4 VRAM capped `llama-server` at 32k context, triggering 4 to 14 handover compactions (`frame-extension-method`: 14, `seismic-diaphragm-shear`: 8, `roof-deck-design`: 6) and eroding state before zip packaging. Only `wind-diaphragm-shear` (0 handovers, 88 tool calls) completed the full hand-in, independent checker (2 findings in 21 calls), repair, and acceptance loop.
2. **Live register forfeit (1 of 3 register-bearing graded tasks):** `division-26-specifications` and `mv-conveyance-study` recorded **0 register forfeits**, whereas `cooling-water-flush-plan` hit the 100-call cap before reaching the hand-in gate and forfeited 11 constraint families on 11 missing IDs (`R03`..`R32`).
3. **Runaway output generation (1 task, 21.5% of runtime):** `data-center-site-model` spent 11,530 s across only 5 tool calls and 14 model calls, emitting 301,868 output tokens (~21.6k/call) and an invalid stub `model.ifc` (`IFC_INVALID`).
4. **Engineering calculation and script defects (5 delivered tasks):** Even with valid zips and clean registers, the Q4 4B-active local model missed structural/electrical math (`h=0.000`, `O'=0.000`), and `data-hall-mep-routing` crashed at line 64 of `solution.py`.

---

## 2. Engineering Reasoning (25%)

![Architecture](figures/architecture.png)

plumbwright avoids fragile multi-agent planners and invests complexity where deterministic code beats LLM guesswork:

1. **Single-engineer loop (`harness.py`, `plumbwright/agent.py`).** One conversation owns shell, file, image, and MCP tools. It declares expected outputs early via `set_outputs`, receives milestone nudges while outputs remain absent, and shortens old tool outputs before summarizing into a handover note.
2. **Zero-token deterministic checker (`pw.pyz`, `plumbwright/toolkit/`).** Uploaded into each task container as a standalone Python zipapp, `pw.pyz` parses PDF, DOCX, XLSX, DXF, CSV, and text files into numbered clauses, marks superseded revisions, validates every register row (live document, real clause, matching value and unit), lists uncited requirement clauses (for documents under 40 clauses), and recomputes calculation sheets with dimensional unit checking.
3. **Hard-vs-soft hand-in gate (`Task.hand_in`).** Missing files, wrong output directories, or broken workbooks block hand-in up to 4 times; softer text findings return work at most once so a false alarm cannot corrupt good calculations.
4. **Independent fresh-context checker (`Task.review`).** Starts with an empty context from the assignment, documents, and outputs only, blocks shell access to the engineer's scripts via `designer_files()`, and runs one bounded review pass.

**Deterministic checker validation (non-PLE logs):** Rebuilding the 8 register-bearing tasks from Google's public Opus 5.5 template logs and injecting single-row defects, `pw.pyz` caught **138/138** wrong numbers, **413/413** nonexistent clauses, **401/401** superseded documents, **180/229** wrong clauses in the right document, and **70/85** wrong units. On 813 real logged rows, 605 passed and 208 were flagged (in a 24-row spot check, 18 were true defects, 0 false positives, 6 undecidable from partial logs).

**Four real PLE container bugs caught and fixed before commit `8890b54`:**
- `788dfc0`: classify HTTP 500 unsupported-image errors from text-only local servers as `Rejected` so the agent strips images and recovers.
- `1a4c3a3`: allow single-file paths in `pw.pyz --docs` (not just directories).
- `2371c69`: block wrong-directory hand-ins (e.g., `/filesystem/output/` instead of `/filesystem/<task>/output/`), nudge the checker to call `report` before hitting its call cap (all 3 live checker passes closed cleanly at 21 calls with 2 to 3 findings), and lower `compact_at` dynamically on `ContextOverflow`.
- `8890b54`: state the absolute project directory in the prompt and bound unpriced local runs via `PW_MAX_CALLS` / `PW_REVIEW_CALLS`.

---

## 3. Cross-Model Generalizability (15%)

`plumbwright/models.py` provides one uniform `Model` interface over three native wire protocols selected automatically from evaluator environment variables (`from_env()`):
- **Gemini API (`Gemini`):** native `:streamGenerateContent?alt=sse`, preserving thought signatures verbatim, `maxOutputTokens=32,000`, `thinkingLevel` effort mapping (no forbidden `thinkingBudget`).
- **Anthropic Messages (`Claude`):** native `/v1/messages` with explicit `cache_control: {"type": "ephemeral"}` on the system prompt and last two user turns, preserving thinking/signature blocks and avoiding forbidden parameters (`temperature`, `top_p`, `budget_tokens`, forced `tool_choice`).
- **OpenAI Chat Completions (`OpenAI`):** streaming tool calls and usage accounting for open-weight models (`gemma-4-26b`, `gpt-oss-120b`, `glm-5.2`, `llama-4-maverick`).

**Explicit separation of models:**
- **Dev `artifacts/` generating model (local, $0):** `google/gemma-4-26B-A4B-it` (`Q4_K_M` GGUF via `llama.cpp`, OpenAI Chat Completions adapter, 32k context, 100/25 call caps). Verified end-to-end across 11 PLE `checks` tasks plus `kit check` (`smoke` + `mcp`).
- **Stage 2 submission target (`submission.yaml`):** `google-cloud/gemini-4-neon` (native `Gemini` adapter, 1M context window, `PRICES` entry present, `COMPACT_AT=300,000`). Compatibility is established by the live Gemini 4 Neon runs in `bench/results/runs.jsonl` plus 324 passing unit/protocol tests (`tests/test_models.py`, `tests/test_protocol.py`, `tests/test_harness.py`).

**Separate non-PLE synthetic reference (`BENCHMARKS.md`, commit `7cb97cd`, 5 small self-written tasks, NOT PLE scores):** Turning plumbwright's checks on raised scores from 0.847 to 1.000 on Gemini 4 Neon (4 tasks, 12 runs), 0.959 to 1.000 on Gemini Helium (5 tasks, 30 runs), and 0.389 to 1.000 on Gemini 3.8 Flash (2 tasks, 4 runs), eliminating all 5 register-forfeit misses (5/27 bare vs 0/23 full, one-sided `p = 0.04`). No second model was run on the official PLE dev set under our $0 constraint.

---

## 4. Efficiency & Scaling (20%)

![Score vs cost](figures/score_vs_cost.png)

Across our 11 measured local PLE `checks` tasks, total spend was **$0 API cost** over **14.87 hours** of Colab Tesla T4 High-RAM GPU wall-clock (`53,528 s`, mean `1.35 h`/task), **16.97M** prompt tokens (`14.28M` KV-cached, **84.2% cache hit rate**), and **1.17M** output tokens (`1.54M` prompt and `106k` output tokens per task). High prefix caching came from append-only conversation history and deferred compaction.

**Local dev budget vs Stage 2 budget:** Local GPU throughput (~25 to 33 tok/s) and 15.3 GiB VRAM required a 32k context window and `PW_MAX_CALLS=100` / `PW_REVIEW_CALLS=25` during dev-artifact generation. Those local throttles caused 10 of 11 runs to stop before hand-in. For Stage 2 (6 hours and 100M tokens per task), `submission.yaml` removes `PW_MAX_CALLS` and `PW_REVIEW_CALLS`, restoring the harness defaults (`1,200` engineer tool calls, `60` checker calls, `300,000`-token `COMPACT_AT`, and `PW_MAX_DOLLARS="40"`, which gives 2x to 4x headroom above published Gemini 4 Neon leaderboard costs of $8.78 to $19.89/task while still triggering graceful wrap-up before runaway loops).

**Scaling levers:** `pw.pyz` itself consumes zero tokens. On the synthetic runs, the independent checker added ~33% to total cost and can be disabled with one environment flag (`PW_REVIEW=0`). Two next improvements identified directly by our PLE traces are per-call output caps (to stop 302k-token stalls like `data-center-site-model`) and format-specific hand-in checks (`ifcopenshell` `IfcProject` validation and `python3 solution.py` smoke checks).

---

## 5. Clarity, Visuals & Limitations (15%)

All four visuals come strictly from logged data with zero dataset drawings or personal data: [cover.png](figures/cover.png) (register-forfeit overview), [architecture.png](figures/architecture.png) (harness data flow), [score_vs_cost.png](figures/score_vs_cost.png) (leaderboard frontier vs $0 local token/score profile), and [ple_dev29_failure_breakdown.png](figures/ple_dev29_failure_breakdown.png) (all 29 dev tasks distinguishing 11 measured vs 18 unrun). `python3 demo.py` reproduces the offline register-forfeit fix with zero keys or dependencies.

**Honest limitations:**
- **Partial dev coverage (11/29):** 18 dev tasks are unrun (1 `checks`, 3 `checks-judge`, 14 `rubric`), and `artifacts/` comes from constrained local Gemma 4 26B Q4, not from `google-cloud/gemini-4-neon`.
- **Unmeasured Stage 2 uplift:** While `gemini-4-neon` is verified in unit tests and synthetic tasks, its official PLE dev/hidden score with plumbwright is not yet measured due to the $0 budget.
- **Text-only mechanical checks:** `pw.pyz` cannot inspect 3D CAD geometry, structural adequacy, or MEP clash meshes directly.

*Writeup and documentation license: CC BY 4.0. Code license: Apache-2.0 (`LICENSE`). Judge used in local dev run: none (11 programmatic `checks` tasks only).*
