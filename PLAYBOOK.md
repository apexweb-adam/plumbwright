# Playbook

What earlier winners and current rivals did, and what plumbwright takes from each. Read on 27 December 2026.

## There are no earlier winners of this competition

This is its first edition and it is open until 5 January 2027, 23:59 UTC. Submitted writeups stay hidden until then. The evidence below is therefore the nearest available: Google's published winners of other Kaggle hackathons, the benchmark's own paper, its public leaderboard, and entries for this competition whose repositories are already public. I found no published winners' list for Google's Tunix hackathon, so nothing here rests on it.

## What Google's judges rewarded elsewhere

Sources: the winner announcements for [Gemma 4 Good](https://blog.google/innovation-and-ai/technology/developers-tools/winning-entries-gemma-4-good-challenge/) (over 1,600 entries), [Gemma 3n Impact](https://blog.google/innovation-and-ai/technology/developers-tools/developers-changing-lives-with-gemma-3n/) (over 600) and [MedGemma Impact](https://blog.google/innovation-and-ai/technology/health/med-gemma-impact-challenge/) (over 850 teams).

| What was praised | Where | What plumbwright does |
|---|---|---|
| Fixed templates produce the critical specifications, the model does not. The post calls this "disciplined, non-hallucinatory design" | Project Rosie, Gemma 4 Good | Units, citations and file checks are ordinary code. No model decides whether a number is in a clause |
| "Auditable reasoning trails for accountability" | Acuífero·Vigía, Gemma 4 Good | Each register row is compared with a file, its clause where clauses are numbered, and the printed number |
| A before and after number: word error rate 19.0% against 32.7% | Gem-Care, Gemma 4 Good | The bare loop and the full harness run on the same tasks, and every run is listed |
| A loop that repairs its own errors | PreVillage, Gemma 4 Good | The hand-in returns the defects, the engineer fixes them, the hand-in is tried again |
| Use of the scarce resource is planned: a model is unloaded to free memory, thinking is switched off to save time | KawanIsyarat, Gemma 4 Good | Reasoning effort, compaction and the checker are switches with a measured price |
| One real person's problem at the centre | Gemma Vision and 3VA, Gemma 3n | One missing register row, from a recorded run, is the centre of the demo |

The posts are short announcements, so these are the reasons Google chose to publish, not full judging notes.

## What the paper and the leaderboard say

Sources: [arXiv 2610.30537](https://arxiv.org/abs/2610.30537) and [ple-bench.com](https://ple-bench.com/competition).

- 23.2% of runs score zero. Of those, 70.4% delivered files that were graded zero, 25.3% delivered nothing that could be graded, and 4.3% ran out of time or crashed. Making sure a file exists is necessary and is a minority of the problem.
- Claude Opus 5.5 in Claude Code meets 91% of the individual constraints, but only 41.3% of items meet every hard one. The points are in the last few requirements.
- Three runs of the same system on the same task differ by 15.4 points on average. A gain of a few points on one run per task is noise.
- The model matters more than the wrapper. Among the sponsored models Gemini 4 Neon scores highest with five of the seven harnesses listed, 0.450 to 0.525 over all seven, and with most of them costs less per task than Opus 5.5. Gemini Helium reaches 0.444 to 0.484 for about a third of the price.

## What public rival entries teach

| Repository | What it shows | What I took |
|---|---|---|
| [xiehuanyi/ple-thin-harness](https://github.com/xiehuanyi/ple-thin-harness) | The agent's own checker imported the agent's own model, so it could only agree with itself. A paragraph asking for coverage helped by 0.066 on judged tasks; one asking it to verify feasibility did nothing | The checker starts with an empty context and may not open the designer's scripts. Coverage is computed, not requested |
| [chenhuiyu/ple-triad-harness](https://github.com/chenhuiyu/ple-triad-harness) | Planner, solver, verifier, unit check. With 3B models the bottleneck was calling tools at all | A plan phase was left out: it adds a call and a second context, and a strong model plans inside the loop |
| [kkvlove/kaggle-ple-criticalpath](https://github.com/kkvlove/kaggle-ple-criticalpath) | Deep audit of one worked case, with a rejected candidate | Report what failed and what was dropped |
| [DjiwaTsakit/ple-harness](https://github.com/DjiwaTsakit/ple-harness) | Says that most zeros are plumbing failures, without a measured dev set | Tested the claim: files that are missing cost 2.0 of the 14.75 points lost in Google's sample run |

Several rivals have a unit checker and a verifier role. Those parts alone do not set an entry apart. I did not find one that computes which requirements the register leaves out, or that measures its own checks on real project documents.

## Rules I work by

1. Spend effort where points were lost, using the published run as the map.
2. A check must read the source documents, never the engineer's own code.
3. Every check has a test with a known defect and a test with correct work, because a false alarm makes a model damage good files.
4. Report runs one by one, with cost, including the ones that show no gain.
5. Give judges one command that finishes in seconds and shows a real case.
