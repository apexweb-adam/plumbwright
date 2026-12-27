"""Ten-second demonstration: python3 demo.py

No installs, no keys, no network. It takes files that Gemini Helium really delivered in a recorded benchmark run, shows the one
missing line that cost them 60 percent of the score, and then damages the files in five ways to show what the checks find.
"""

from __future__ import annotations

import csv
import html
import io
import shutil
import sys
import tempfile
import time
from pathlib import Path

from bench import tasks
from plumbwright.toolkit import docs, register, units

HERE = Path(__file__).resolve().parent
RECORDED = HERE / "demo/recorded"
MISSING = ["EDS-4_Electrical_Design_Standard_Rev5.md", "3.3", "Ampacity is corrected for ambient temperature and grouping", "", ""]
DAMAGE = (
    ("A value changed after it was copied", 4, 3, "8"),
    ("A clause that says something else", 4, 1, "3.2"),
    ("A clause that does not exist", 4, 1, "7.14"),
    ("The right number in the wrong unit", 5, 4, "V"),
    ("The superseded revision of the standard", 4, 0, "EDS-4_Electrical_Design_Standard_Rev4.md"),
)
SHEET = """L = 45 m
I = 96 A
R = 0.491 ohm/km
drop = 1.732 * I * R * L -> V = 3.674
wrong = 1.732 * I * R -> V
"""


class Page:
    """Prints to the terminal and collects the same content for the HTML report."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.color = sys.stdout.isatty()

    def title(self, text: str) -> None:
        print(f"\n\033[1m{text}\033[0m" if self.color else f"\n{text}")
        self.parts.append(f"<h2>{html.escape(text)}</h2>")

    def line(self, text: str, state: str = "") -> None:
        mark = {"good": "PASS  ", "bad": "FOUND ", "": "      "}[state]
        tint = {"good": "\033[32m", "bad": "\033[33m", "": ""}[state] if self.color else ""
        print(f"  {tint}{mark}{text}{chr(27) + '[0m' if tint else ''}")
        self.parts.append(f'<p class="{state or "plain"}">{html.escape(text)}</p>')


STYLE = """body{font:16px/1.5 Georgia,serif;max-width:46rem;margin:3rem auto;padding:0 1.2rem;color:#1d2433;background:#fbfaf6}
h1{font-size:1.9rem;line-height:1.2}h2{font-size:1.15rem;margin:2rem 0 .5rem;border-top:1px solid #cfd3da;padding-top:1.2rem}
p{margin:.35rem 0;overflow-wrap:anywhere}.bad,.good{font:14px/1.5 ui-monospace,Menlo,monospace;padding:.45rem .7rem;border-left:4px solid}
.bad{border-color:#c2571a;background:#fdf0e6}.good{border-color:#23755a;background:#e9f5ef}
"""


def to_csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


def main() -> int:
    started = time.monotonic()
    task, page = tasks.TASKS["feeder-sizing"], Page()
    root = Path(tempfile.mkdtemp(prefix="plumbwright-demo-"))
    try:
        tasks.write_inputs(task, root)
        shutil.copytree(RECORDED, root / "output", dirs_exist_ok=True)
        target = root / "output/constraint_register.csv"
        rows = docs.read_table(target.name, target.read_bytes())
        library = register.Library(docs.load(root / "project")[0])

        page.title("1. What the model handed in")
        criteria = task.grade(root)
        page.line(f"Size eight copper feeders from {len(library.documents)} project documents. Gemini Helium, no checks: every cable size is right.")
        before = tasks.score(criteria)
        page.line(f"The grader meets {sum(c.met for c in criteria)} of {len(criteria)} criteria and still pays {before:.3f} of 1.")

        page.title("2. What plumbwright says before the files are handed in")
        report = register.check(rows, library)
        page.line(f"{report.traced} of {report.rows} register rows trace to the clause they cite.", "good")
        for path, label, text in report.uncited:
            page.line(f"Clause {label} of {path} states a requirement that no row cites: {text}", "bad")

        page.title("3. The same files with that one row added")
        fixed = [*rows, MISSING]
        target.write_text(to_csv(fixed), encoding="utf-8")
        after = tasks.score(task.grade(root))
        clean = register.check(fixed, library)
        page.line(f"Score {before:.3f} -> {after:.3f}. {clean.traced} of {clean.rows} rows trace, {len(clean.uncited)} requirements left uncited.", "good")

        page.title("4. Five ways to break a correct register")
        found = 0
        for what, row, column, new in DAMAGE:
            broken = [list(r) for r in fixed]
            broken[row][column] = new
            faults = [f for f in register.check(broken, library).findings if f.blocking]
            found += bool(faults)
            page.line(f"{what}: {faults[0].message if faults else 'not found'}", "bad" if faults else "")

        page.title("5. A calculation sheet recomputed with its units")
        steps = units.run_sheet(SHEET)
        for step in steps:
            page.line(f"{step.text}  =>  {step.message}", "good" if step.ok else "bad")
        ok = before < after == 1.0 and len(report.uncited) == 1 and found == len(DAMAGE) and [s.ok for s in steps] == [True] * 4 + [False]
    finally:
        shutil.rmtree(root)
    report_path = HERE / "demo/report.html"
    report_path.write_text(f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>plumbwright demo</title>"
                           f"<style>{STYLE}</style><h1>One missing line cost 60 percent of the score</h1>{''.join(page.parts)}</html>\n", encoding="utf-8")
    print(f"\n{'Everything above was checked' if ok else 'SOMETHING ABOVE IS NOT AS EXPECTED'} in {time.monotonic() - started:.1f} s. "
          f"The same page is in {report_path.relative_to(HERE)}.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
