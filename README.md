# plumbwright

An agent harness for [Physical-Engineering's Last Exam](https://ple-bench.com/competition). A sponsored model does the engineering. Ordinary code then compares each row of its requirements register with the current project documents, by clause where the document has numbered clauses, and lists the requirements it seems to have left out.

![A register with one missing row](figures/cover.png)

## See it in ten seconds

```
python3 demo.py
```

Python 3.11 or newer, nothing to install, no key, no network. The demo takes files that Gemini Helium delivered in a recorded pilot run. Every cable size in them is right, and they score 0.386 because one requirement was applied but never registered. The checks name the clause; with that row added the same files score 1.000. It then breaks the register in five ways and shows what is caught. The same page is written to `demo/report.html`.

## How it works

![Architecture](figures/architecture.png)

| Part | File |
|---|---|
| Session: prepares documents, watches progress, runs the hand-in and the checker | `harness.py` |
| Model loop with budget, compaction and a planned finish | `plumbwright/agent.py` |
| Gemini, Claude and OpenAI-style APIs over HTTP | `plumbwright/models.py` |
| Units, documents, citations, file checks | `plumbwright/toolkit/` |
| Prompts | `plumbwright/prompts.py` |

The toolkit is also a command line that the model uses inside the task container. It is one file and needs only Python, plus PyMuPDF, `pdftotext` or `pdfplumber` for PDF files:

```
python3 -m plumbwright.toolkit index  --docs PROJECT          # documents, and which are superseded
python3 -m plumbwright.toolkit clause "EDS-4" 3.3 --docs PROJECT
python3 -m plumbwright.toolkit cite   register.csv --docs PROJECT
python3 -m plumbwright.toolkit calc   sheet.txt               # recompute with units
```

## Settings

Set under `env` in `submission.yaml`. Defaults are the submitted configuration.

| Variable | Effect |
|---|---|
| `PW_GATE`, `PW_TOOLKIT`, `PW_REVIEW`, `PW_MILESTONES` | `0` switches the part off, used for the comparisons in `BENCHMARKS.md` |
| `PW_EFFORT` | Reasoning effort: `low`, `medium`, `high` |
| `PW_MAX_DOLLARS` | Model spending at which the engineer is told to finish |

## Tests and measurements

```
pip install -r requirements.txt pytest numpy openpyxl python-docx reportlab pymupdf ezdxf
python -m pytest -q
```

`BENCHMARKS.md` has the method and every run. `WRITEUP.md` is the competition writeup, `PLAYBOOK.md` the research behind the design.

`serve.py` listens on all interfaces, as the evaluator's container requires. Do not start it on a machine that is open to a network.

## License

Code: Apache-2.0. `taskbridge.py` is Google's, unmodified, from the competition kit under the same license. `WRITEUP.md`: CC BY 4.0.
