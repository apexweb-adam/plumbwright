# plumbwright: a requirement you met but did not write down is worth nothing

Harness commit: `7cb97cd324703f885ed8d7a723162d4cd254f949`

![Cover](figures/cover.png)

**Headline finding.** Without checks, five of 27 runs lost over 60% of the credit, all for the same reason. The design was right, but at least one requirement that had been applied was missing from the register the task asks for. In 23 runs with plumbwright's checks this never happened. On the same tasks, the checks raised the cost by 57% with Gemini Helium and 67% with Gemini 4 Neon.

These runs are on five small tasks I wrote for this purpose, not on the PLE dev set. I had no signed access to the dev set and no Docker machine for the official runner. **This entry has no PLE score yet**, and I mark below what rests on Google's data and what rests on mine.

## The problem, without the engineering

An engineering assignment is a folder of documents that disagree. A standard says a cable may lose 3% of its voltage. A later letter says 2% on this project. An older revision in another folder says 5%. The engineer has to find the rule in force, apply it, and hand in files that prove it.

The proof is often a *register*: a table where each row names a requirement, the document, the clause and the value. Sixteen of the 29 public dev assignments mention one. In scoring of this kind, a requirement counts when it is satisfied **and** registered, and most of the credit depends on every hard requirement counting.

So one forgotten row can cost more than a wrong calculation.

## Where points are lost

Google ships a full run with its submission template: the Pi agent on Claude Opus 5.5, 29 dev tasks, mean 0.491. I sorted the 14.75 lost points by outcome.

![Failure breakdown on the 29 dev tasks](figures/failure_breakdown.png)

I began with the common belief that most zeros are plumbing: missing files, broken spreadsheets, wrong formats. The data disagreed.

- Missing files cost 2.0 points of 14.75.
- I ran my file checks over everything that was delivered. They found **no blocking defect** in the files of the other 27 tasks.
- The largest loss, 6.26 points, sits in nine tasks that scored above 0 and up to 0.4. That is the range a design earns when it misses a hard requirement.

The [benchmark paper](https://arxiv.org/abs/2610.30537) points the same way. On its co-authored tasks, Opus 5.5 in Claude Code meets 91% of the constraints, but only 41.3% of items meet every hard one. The points are in the last few requirements.

## What I built

![Architecture](figures/architecture.png)

**One engineer.** A single conversation with a shell and file tools. There is no planning agent, because a strong model plans inside the loop and a second context costs money and loses detail. The engineer declares its output files early and is reminded while none of them exists.

**Checks in ordinary code.** The harness puts one Python file into the task container. It splits Word, Excel, CAD and text files into numbered clauses with nothing installed; for PDF it uses whichever common reader the container has. It marks superseded files. For each row of a register it then asks:

- Does the document exist, and is it in force?
- Does the clause exist?
- Is each number in that clause, and with that unit where the clause makes the unit clear?
- Which clauses state a requirement that no row cites?

Tables, drawings and letters without numbered clauses are compared as a whole, so a wrong clause label on those is not caught.

The last question matters most, because nothing else in the loop looks for an absence. It is skipped for documents with more than 40 requirements, such as a building code, where the list would be noise. No model takes part, so the answers are the same each time. The same tool recomputes calculation sheets with units: adding feet to metres converts, adding feet to pounds is an error.

**A hand-in that can say no.** When the engineer finishes, the files are checked, along with any register and calculation sheet it names. A missing or broken file sends the work back, up to four times. Softer findings send it back at most once, because a text matcher can be wrong and a model that obeys a false alarm damages good work.

**One independent checker.** The same model starts with an empty context and gets the assignment, the documents and the outputs. A public rival entry showed why that matters: its checker imported the designer's own model and could only agree with it. Here, commands that name the engineer's scripts are refused. That is a filter, not a wall, because both share one container.

## Does the citation check work on real registers?

Eight tasks in Google's run delivered a register. I rebuilt their documents from the public logs and traced every row.

**On planted errors.** I damaged correct rows one defect at a time.

The rows come from documents with numbered clauses.

| Planted defect | Caught |
|---|---|
| Wrong number | 138 of 138 |
| Clause that does not exist | 413 of 413 |
| Superseded document | 401 of 401 |
| Wrong clause, right document | 180 of 229 |
| Wrong unit | 70 of 85 |

A wrong clause escapes when it happens to contain the same number.

**On real rows.** For 813 rows the logs show text of the cited document. 605 passed: 428 against a specific clause, 167 against a whole document, and 10 whose clause reference could not be read. The check flagged the other 208. I drew 24 at random and read the clauses: 18 flags were right, none was wrong, and six could not be decided because the log shows only part of the document. The usual fault is a computed result cited as if the clause stated it. The labels came from the AI model that helped write the checker, so they are a sanity check, not an independent measurement.

**The uncomfortable part.** Traceable registers did not score better. The two cleanest, with 95% and 98% of such rows passing, belong to tasks that scored 0.286 and 0.316. Citing well is not designing well. The check can flag one way to lose points and says nothing about whether the beam holds.

## Same harness, three models

Five tasks, graded by code that computes the right answer. *Bare* is the same loop with the four harness checks off; the engineer is still told to check its own work. Each row covers the tasks that both configurations finished.

| Model | Tasks | Bare score | Full score | Bare cost | Full cost |
|---|---|---|---|---|---|
| Gemini 4 Neon | 4 | 0.847 (8 runs) | 1.000 (4 runs) | $0.356 | $0.596 |
| Gemini Helium | 5 | 0.959 (15 runs) | 1.000 (15 runs) | $0.152 | $0.238 |
| Gemini 3.8 Flash | 2 | 0.389 (2 runs) | 1.000 (2 runs) | $0.355 | $0.375 |

![Every run](figures/benchmark.png)

What this supports:

- **The failure crosses models.** All three forgot a register row. Neon, the strongest, forgot the same clause in both of its bare runs on the cable task.
- **It did not occur with the checks on.** Five of 27 bare runs against none of 23 full ones (one-sided p = 0.04).

What it does not support:

- **A general gain.** Three of the five misses come from the cable task, on which I tuned the list of uncited clauses. Without it the count is 2 of 22 against 0 of 18. On the task I held out, Helium and Neon were already perfect without checks. My tasks are too easy to show more.
- **A fair figure for 3.8 Flash.** Ten of its 16 runs were cut off by a ten-minute limit in my own tooling, and only the faster ones were graded. In its one full run on the pump task it also mislabelled a pump, in a column my assignment explained poorly.

Connections for Claude and for OpenAI-style models are written and tested against simulated replies only.

## Cost, and what I would cut

![Leaderboard](figures/leaderboard_frontier.png)

The public leaderboard shows that the model matters more than the wrapper. Among sponsored models Gemini 4 Neon has the best score with five of seven harnesses, 0.450 to 0.525 for $8.78 to $19.89 per task. It is the submitted model. Helium reaches 0.444 to 0.484, for under $3.50 with five of the seven, and switching to it is a one-line change.

plumbwright spends on three things:

- **The mechanical checks** cost no tokens themselves. The engineer spends some reading their output.
- **The independent checker** takes a third of the full cost on Neon and Helium. It reported something in 3 of 23 runs, and no score shows that it helped. In two Flash runs it ran out of time and so reported nothing, one of them the only full run that missed a hard requirement. On tasks this easy there was little to find. If the dev set shows the same, it should be switched off, which is one setting.
- **Long conversations** are shortened into a handover the engineer writes for itself. My tasks were too short to trigger this, so its value is unmeasured.

A spending limit and the task clock bound every loop. When either runs low, the engineer is told to close, and the files on disk are handed in.

## What surprised me

**The gate hardly fired.** I expected the hand-in check to do the work. It returned work in 5 of 23 full runs, always for softer findings. The cable task is where the bare loop failed most. In four of its five full runs nothing was sent back at all, so the register was complete at the first hand-in. The engineer has the same tool while it works, and its instructions say what a missing row costs. My guess is that this matters more than a gate at the end, but I did not test the parts separately.

**Strict matching breaks on real documents.** My first version flagged correct rows because real registers write "cl.1.1" or "1926.451(f)(6)", or name a file by half its title. Independent reviewers found defects in four consecutive rounds before the fifth passed. Each fix has a test for the planted error and one for correct work.

## Limits

- No PLE dev-set or hidden-set score exists for this harness.
- My tasks take minutes; PLE tasks take hours. A gain on one need not carry over.
- Runs used medium reasoning effort. The submission uses the model's default, which costs more.
- The checks read text. They cannot judge a drawing, a layout or a structural idea. Two of the four zeros in Google's run were pipe-routing models, and nothing here would have saved them.

## Try it

`python3 demo.py` needs no key, no network and no packages. It takes files from a recorded Helium pilot run in which every cable size is right; today's grader gives them 0.386. It names the missing clause, adds the row, and the same files score 1.000.

`BENCHMARKS.md` lists every run, including the ones that show no gain.

*Text: CC BY 4.0. Code: Apache-2.0. Judge: none. All plumbwright scores come from deterministic graders. An AI model, Claude Opus 5.6, labelled the 24 sampled flags and wrote most of the code and this text.*
