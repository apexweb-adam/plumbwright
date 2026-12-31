# plumbwright: a requirement you met but did not write down is worth nothing

Evaluated harness commit: `8890b54b35aa20ec9dc5a442d248a1965245ed3a` (PLE dev set revision `a10b6d1b56534e2b029615b9df903e13d0a20ad7`)

![Cover](figures/cover.png)

**Headline finding.** On a $0, terms-compliant local evaluation of **11 of the 12 programmatic `checks` tasks** in the official PLE dev set using open-weights **`google/gemma-4-26B-A4B-it`** (`Q4_K_M`, 4B active MoE via `llama.cpp`, 32k context, declared as `google-cloud/gemma-4-26b`), plumbwright delivered graded files on **8 of 11 tasks** and earned partial credit on **1 task** (`data-hall-device-takeoff`, `0.070`), for a mean score of **0.0063** on the 11 measured tasks (**0.0024** across all 29 dev tasks). On a separate five-task synthetic ablation with stronger frontier models, turning plumbwright's deterministic checks on eliminated all register-forfeit drops (5 of 27 bare runs lost over 60% of credit vs 0 of 23 full runs) at +57% to +67% cost.

Those two results belong side by side because they answer different questions. The synthetic ablation isolates the register-citation mechanism; the official PLE dev-set subset exposes what breaks first when an open 4B-active local model runs full multi-hour engineering containers under a 32k context cap.

## The problem

An engineering assignment is a folder of documents that disagree. A standard says a cable may lose 3% of its voltage; a later letter says 2% on this project; an older revision in another folder says 5%. The engineer must find the rule in force, apply it, and hand in files that prove it.

The proof is often a *register*: a table naming each requirement, document, clause, and value. Sixteen of the 29 public dev assignments ask for one. Under the PLE scoring rule `0.4 p + 0.6 [h=1] O'`, a constraint counts only when satisfied **and** registered, and the 0.6 optimization term requires every hard constraint to hold. One forgotten register row can forfeit an entire family of requirements.

In Google's published template run (Pi agent on Claude Opus 5.5, 29 dev tasks, mean 0.491), missing files cost 2.0 of the 14.75 lost points, while 6.26 lost points sat in tasks scoring between 0 and 0.4 where a design missed a hard constraint. The [benchmark paper](https://arxiv.org/abs/2610.30537) reports the same pattern: Opus 5.5 meets 91% of individual constraints, yet only 41.3% of items pass every hard one.

## Architecture

![Architecture](figures/architecture.png)

plumbwright adds four targeted mechanisms around one agent loop:

1. **One engineer loop.** A single conversation with shell and file tools declares its expected output files early, gets nudged while none exist on disk, and compacts long traces into a handover note before context overflow.
2. **Deterministic document, register, and unit checks (`pw.pyz`).** A single bundled Python archive runs inside the task container with no model calls. It splits PDF, DOCX, XLSX, DXF, CSV, and text files into numbered clauses, flags superseded files, checks whether each register row cites a live document, real clause, matching number, and matching unit, lists uncited requirement clauses (for documents under 40 clauses), and recomputes calculation sheets with dimensional unit checking.
3. **A hand-in gate.** When the engineer finishes, `pw.pyz` validates the deliverables, register, and calculations. Missing files, wrong output paths, or broken workbooks return the work (up to four times); softer text findings return it at most once.
4. **One independent checker.** A fresh context of the same model sees the prompt, documents, and delivered files, is blocked from running the engineer's own scripts, and runs one bounded review pass (`PW_REVIEW_CALLS=25`).

## Official PLE dev-set evaluation (11 `checks` tasks, $0 local open model)

To stay at $0 spend and strictly compliant with PLE dataset terms (no Gemini free-tier API, which permits prompt retention), we evaluated the official Dockerized PLE harness (`eval/run.py --trials 1`) against **`google/gemma-4-26B-A4B-it`** (`bartowski/google_gemma-4-26B-A4B-it-GGUF`, `Q4_K_M`, Apache 2.0) served via `llama.cpp` (`llama-server -fit on -c 32768 -np 1 --kv-unified --jinja --alias gemma-4-26b`) on Google Colab Tesla T4 High-RAM GPUs (~25 to 33 tok/s generation, 365 to 470 tok/s prompt eval). We bound unpriced local inference with `PW_MAX_CALLS=100` and `PW_REVIEW_CALLS=25` in `submission.yaml`.

We targeted the 12 programmatic `checks` tasks (which need no external judge API or ~17 GB simulation world images) and completed **11 of 12** before a scheduled host cutover (`data-hall-mep-routing-offset` was stopped at 32 calls). Across all 11 measured tasks: **14.87 hours** of GPU wall-clock (`53,528 s`), **16.97M** prompt tokens (`14.28M` KV-cached, 84.2% cache hit rate), **1.17M** output tokens, **$0** API cost.

![PLE dev checks results on local Gemma 4 26B-A4B-it](figures/ple_checks_gemma4.png)

| Task (`checks` subset) | Score | Time (s) | Prompt / Out tok | Handovers | Checker | Grader outcome |
|---|---:|---:|---:|---:|:---:|---|
| `data-hall-device-takeoff` | **0.070** | 4,968 | 1.74M / 109k | 2 | No | Valid zip, `p=4/23`, `h=4/14`, `O'=0.000` |
| `wind-diaphragm-shear` | 0.000 | 1,653 | 1.88M / 34k | 0 | Yes (2) | Valid zip (7 items), handed in, `feasible_all=False` |
| `division-26-specifications` | 0.000 | 3,965 | 2.01M / 81k | 6 | Yes (3) | Valid zip (4 sections), **0 register forfeits** |
| `mv-conveyance-study` | 0.000 | 4,191 | 1.72M / 78k | 4 | No | Valid zip (5 circuits), **0/5 register forfeits** |
| `heat-rejection-life-cycle-cost` | 0.000 | 3,193 | 2.21M / 63k | 4 | Yes (3) | Delivered zip, `valid=0.0` (0 gradable items) |
| `cooling-water-flush-plan` | 0.000 | 5,960 | 1.78M / 142k | 5 | No | Delivered zip (6 items), **11 register forfeits** (`R03`..`R32`) |
| `data-hall-mep-routing` | 0.000 | 6,509 | 1.29M / 169k | 4 | No | Delivered `solution.py`, `ERR_EXEC` (exit 1 at line 64) |
| `data-center-site-model` | 0.000 | 11,530 | 0.12M / 302k | 0 | No | Delivered `model.ifc`, `IFC_INVALID` (0 `IfcProject`) |
| `roof-deck-design` | 0.000 | 2,794 | 1.53M / 55k | 6 | No | `ERR_NO_SUBMISSION` (hit 100 calls before zip) |
| `seismic-diaphragm-shear` | 0.000 | 2,643 | 1.15M / 52k | 8 | No | `ERR_NO_SUBMISSION` (hit 100 calls before zip) |
| `frame-extension-method` | 0.000 | 6,122 | 1.53M / 86k | 14 | No | `ERR_NO_SUBMISSION` (hit 100 calls before zip) |

### Failure breakdown on the 11 measured PLE tasks

Every zero came from a concrete, observable trace failure rather than silent harness crashes:

- **32k context pressure + 100-call cap (3 `ERR_NO_SUBMISSION`, 10 of 11 stopped before accepted hand-in).** Multi-document PLE packets routinely exceed 32k tokens once file reads and script outputs accumulate. `frame-extension-method` compacted 14 times, `seismic-diaphragm-shear` 8 times, and `roof-deck-design` 6 times, losing working state before packing `submission.zip`. Only `wind-diaphragm-shear` (0 handovers, 88 tool calls) completed the full hand-in gate, independent checker (2 findings in 21 calls), repair, and clean acceptance.
- **Register forfeit observed live (1 of 3 register-bearing graded tasks).** Where the engineer followed the register workflow (`division-26-specifications`, `mv-conveyance-study`), register forfeits were **0**. On `cooling-water-flush-plan`, the loop hit the 100-call cap before reaching the hand-in gate, and the grader forfeited 11 constraint families because 11 requirement IDs were missing from the register, confirming the exact failure mode plumbwright targets.
- **Runaway output loops (1 task, 21.5% of total runtime).** `data-center-site-model` burned `11,530 s` across just 5 tool calls and 14 model calls, generating `301,868` output tokens (~21.6k tokens/call) in repetitive reasoning before writing a stub `model.ifc` (`IFC_INVALID: 0 IfcProject entities`). Per-call output capping and IFC schema gating (`ifcopenshell` project check) are direct fixes.
- **Domain calculation and script execution errors (5 tasks).** Even with valid archives and clean registers (`wind-diaphragm-shear`, `division-26-specifications`, `mv-conveyance-study`, `data-hall-device-takeoff`), a Q4-quantized 4B-active MoE model frequently got structural/electrical engineering math or formatting wrong (`O'=0.000`, `h=0.000`), and `data-hall-mep-routing` left an unhandled runtime exception at line 64 of `solution.py`.

### Four harness defects caught and fixed in live PLE containers

Running real PLE containers immediately exposed four bugs that unit tests missed, all fixed before the measured commit `8890b54`:

1. **Text-only local GGUF image fallback (`788dfc0`):** `llama-server` without `--mmproj` returns HTTP 500 (not 400) on `image_url` blocks; `plumbwright/models.py` now classifies unsupported-image 500s as retryable `Rejected` so the agent strips images and continues.
2. **Single-file `--docs` paths (`1a4c3a3`):** Gemma 4 26B passed single files instead of directories to `pw.pyz --docs`; the loader now accepts both.
3. **Wrong-path hand-ins, checker closing nudge, and adaptive compaction (`2371c69`):** Relative `output/submission.zip` landed in `/filesystem/output/` instead of `/filesystem/<task>/output/`, and the checker hit its call cap without calling `report`. All three were fixed; in the measured run, all three checker invocations (`wind-diaphragm-shear`, `heat-rejection-life-cycle-cost`, `division-26-specifications`) closed cleanly at 21 calls with 2 to 3 findings.
4. **Call-budget cap for unpriced models (`8890b54`):** Because `gemma-4-26b` has no built-in price table, dollar budgeting never fired; `PW_MAX_CALLS=100` and `PW_REVIEW_CALLS=25` now bound every run, and the prompt states the absolute project directory.

## Controlled register-check evidence (non-PLE)

Two controlled measurements separate the deterministic checker's accuracy from local-model capability:

**Planted defects on real PLE logs.** Rebuilding the eight register-bearing tasks from Google's public Opus 5.5 logs and injecting single-row defects, `pw.pyz` caught **138/138** wrong numbers, **413/413** nonexistent clauses, **401/401** superseded documents, **180/229** wrong clauses in the right document, and **70/85** wrong units. On 813 real rows with logged source text, 605 passed and 208 were flagged (in a 24-row sample, 18 flags were true defects, 0 false positives, 6 undecidable from partial logs).

**Five-task synthetic ablation across frontier models.** On five smaller engineering tasks with deterministic graders (*Bare* = same loop with the four checks off; *Full* = plumbwright):

| Model | Tasks | Bare score | Full score | Bare cost | Full cost |
|---|---:|---:|---:|---:|---:|
| Gemini 4 Neon | 4 | 0.847 (8 runs) | 1.000 (4 runs) | $0.356 | $0.596 |
| Gemini Helium | 5 | 0.959 (15 runs) | 1.000 (15 runs) | $0.152 | $0.238 |
| Gemini 3.8 Flash | 2 | 0.389 (2 runs) | 1.000 (2 runs) | $0.355 | $0.375 |

Five of 27 bare runs dropped over 60% of credit from one missing register row vs 0 of 23 full runs (one-sided `p = 0.04`).

## Limits and next steps

- **Partial dev-set coverage:** Only 11 of 29 dev tasks are measured here (11 of 12 programmatic `checks` tasks); the 17 judge-graded and simulation-world tasks were not run under the $0 budget, and `data-hall-mep-routing-offset` was cut short by a host migration window.
- **Model vs harness bottleneck:** The 0.0063 measured mean reflects a Q4-quantized 4B-active local model constrained to 32k context and 100 calls, not frontier capacity. Running the same harness on cloud `google-cloud/gemma-4-26b` (full precision, native 128k context) or a frontier model removes the compaction cliff and runaway reasoning loops.
- **Two mechanical checks to add next:** Per-call output-token caps (to prevent 300k-token stalls like `data-center-site-model`) and lightweight format-specific hand-in checks (`ifcopenshell` `IfcProject` validation and `python3 solution.py` smoke execution).

`python3 demo.py` reproduces the register-forfeit fix offline with zero keys or packages. `BENCHMARKS.md` logs the synthetic runs, and `artifacts/` contains all 11 official PLE trial exports and `manifest.json` from commit `8890b54`.

*Text: CC BY 4.0. Code: Apache-2.0. Judge: none (all scores deterministic).*
