"""Draws the figures from the result files: python -m bench.figures [--png CHROMIUM]

Every number comes from bench/results. SVG is written directly; PNG copies need a Chromium binary.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import subprocess
from pathlib import Path

from bench import summary

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "figures"
INK, SOFT, GRID, BLUE, ORANGE, AQUA, GREY = "#191919", "#666666", "#e4e4e4", "#257de0", "#f47230", "#00b894", "#b4b4b4"


class Svg:
    def __init__(self, width: int, height: int):
        self.width, self.height, self.items = width, height, []

    def add(self, item: str) -> None:
        self.items.append(item)

    def text(self, x: float, y: float, text: str, size: int = 15, color: str = INK, anchor: str = "start", weight: int = 400) -> None:
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{html.escape(text)}</text>')

    def rect(self, x: float, y: float, w: float, h: float, fill: str, radius: float = 0, stroke: str = "none") -> None:
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')

    def line(self, points: list[tuple[float, float]], color: str = GRID, width: float = 1, arrow: bool = False, dash: str = "") -> None:
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        self.add(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="{width}"{" marker-end=" + chr(34) + "url(#a)" + chr(34) if arrow else ""}'
                 f'{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>')

    def dot(self, x: float, y: float, color: str, radius: float = 6) -> None:
        self.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{color}" stroke="#ffffff" stroke-width="2"/>')

    def save(self, name: str) -> None:
        body = "\n".join(self.items)
        (OUT / f"{name}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" width="{self.width}" height="{self.height}" '
            f'font-family="Liberation Sans, Arial, Helvetica, sans-serif"><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" '
            f'markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10z" fill="{SOFT}"/></marker></defs>'
            f'<rect width="{self.width}" height="{self.height}" fill="#ffffff"/>\n{body}\n</svg>\n', encoding="utf-8")


def read(name: str) -> dict:
    return json.loads((HERE / "results" / name).read_text())


def architecture() -> None:
    s = Svg(1200, 640)
    s.text(40, 46, "One engineer, one mechanical hand-in, one checker who has not seen the work", 23, weight=700)

    def box(x: int, y: int, w: int, h: int, title: str, lines: list[str], color: str) -> None:
        s.rect(x, y, w, h, "#ffffff", 8, color)
        s.rect(x, y, 7, h, color, 3)
        s.text(x + 22, y + 30, title, 17, weight=700)
        for i, line in enumerate(lines):
            s.text(x + 22, y + 56 + 22 * i, line, 14, SOFT)

    box(40, 90, 300, 150, "Project documents", ["PDF, DOCX, XLSX, DXF, CSV, text", "Split into numbered clauses", "Superseded files are marked", "Nothing is sent to a model here"], GREY)
    box(430, 90, 340, 150, "Engineer (sponsored model)", ["One conversation, shell and file tools", "Declares its output files early", "Reminded while no output exists yet", "Long conversations are shortened"], BLUE)
    box(860, 90, 300, 150, "Outputs folder", ["The deliverables the task asks for", "Requirements register", "Calculation sheets with units"], GREY)
    box(430, 320, 340, 190, "Hand-in check (plain code)", ["Files exist, open, no error cells", "In the register the engineer names:", "sources are current, clauses exist,", "its numbers are there, gaps are listed", "Named calculations are redone with units"], AQUA)
    box(860, 320, 300, 190, "Checker (fresh context)", ["Sees the task, documents and outputs", "May not run the engineer's scripts", "Recomputes from the documents", "Reports only what it can show", "At most one pass, if budget remains"], ORANGE)
    s.line([(340, 165), (426, 165)], SOFT, 2, True)
    s.line([(770, 165), (856, 165)], SOFT, 2, True)
    s.line([(640, 240), (640, 316)], SOFT, 2, True)
    s.text(652, 283, "finish", 14, SOFT)
    s.line([(520, 320), (520, 244)], SOFT, 2, True)
    s.text(508, 283, "defects", 14, SOFT, "end")
    s.line([(190, 240), (190, 415), (426, 415)], SOFT, 2, True)
    s.text(202, 405, "clause text", 14, SOFT)
    s.line([(770, 415), (856, 415)], SOFT, 2, True)
    s.text(813, 403, "clean", 14, SOFT, "middle")
    s.line([(1010, 510), (1010, 570), (400, 570), (400, 215), (426, 215)], SOFT, 2, True)
    s.text(700, 562, "findings go back to the engineer, who may reject one with a reason", 14, SOFT, "middle")
    s.text(40, 618, "A dollar budget and the task clock bound every loop. When either runs low the engineer is told to finish, and the files on disk are handed in.", 14, SOFT)
    s.save("architecture")


def failures() -> None:
    data = read("failures.json")
    rows = data["tasks"]
    s = Svg(1200, 1010)
    lost = sum(1 - r["reward"] for r in rows)
    s.text(40, 44, "Most points were lost in files that were delivered and opened, not in files that were missing", 22, weight=700)
    s.text(40, 72, f"Points lost per task in Google's published run (Pi with Claude Opus 5.5, 29 dev tasks, mean {data['mean']:.3f}). "
                   f"{lost:.2f} of 29 points were lost.", 15, SOFT)
    left, scale, y = 330, 470, 108
    colors = {"no file delivered": GREY, "file delivered, scored 0": GREY, "scored above 0, up to 0.4": ORANGE}
    meaning = {
        "no file delivered": "The agent stopped before writing the file it was asked for",
        "file delivered, scored 0": "Both are pipe and duct routing in 3D that must have no clash",
        "scored above 0, up to 0.4": "At or under what a design earns without its hard requirements",
        "partial (0.4 to 0.9)": "Some findings or credit missing", "nearly full (over 0.9)": "",
    }
    for band, count in data["bands"].items():
        top = y
        for row in [r for r in rows if r["band"] == band]:
            s.text(left - 12, y + 14, row["task"], 14, INK, "end")
            if row["reward"] < 1:
                s.rect(left, y + 2, (1 - row["reward"]) * scale, 16, colors.get(band, BLUE), 3)
            y += 26
        s.line([(left + scale + 14, top + 2), (left + scale + 22, top + 2), (left + scale + 22, y - 8), (left + scale + 14, y - 8)], SOFT, 1.5)
        middle = (top + y) / 2 - 4
        s.text(left + scale + 36, middle, f"{data['lost'][band]:.2f} points, {count} tasks", 16, weight=700)
        s.text(left + scale + 36, middle + 19, band, 14, SOFT)
        if count > 3 and meaning[band]:
            for i, part in enumerate(wrap(meaning[band], 42)):
                s.text(left + scale + 36, middle + 40 + 18 * i, part, 13, SOFT)
        y += 14
    for value in (0, 0.5, 1):
        s.text(left + value * scale, y + 14, f"{value:g}", 13, SOFT, "middle")
    s.text(left + scale / 2, y + 36, "points lost (1 is the whole task)", 13, SOFT, "middle")
    s.save("failure_breakdown")


def wrap(text: str, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        if len(lines[-1]) + len(word) + 1 > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def frontier() -> None:
    points = read("leaderboard.json")["points"]
    s = Svg(1200, 640)
    s.text(40, 44, "The model decides most of the score, and Neon is where the sponsored frontier ends", 22, weight=700)
    s.text(40, 72, "Official leaderboard, 56 hidden tasks. One dot per pair of model and harness. These are not plumbwright results.", 15, SOFT)
    x0, x1, y0, y1 = 90, 1000, 560, 110
    low, high = math.log10(0.05), math.log10(50)

    def at(p: dict) -> tuple[float, float]:
        return x0 + (math.log10(max(p["dollars_per_task"], 0.05)) - low) / (high - low) * (x1 - x0), y0 - p["score"] / 0.6 * (y0 - y1)

    for v in (0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        y = y0 - v / 0.6 * (y0 - y1)
        s.line([(x0, y), (x1, y)])
        s.text(x0 - 12, y + 5, f"{v:.1f}", 13, SOFT, "end")
    for v in (0.1, 0.3, 1, 3, 10, 30):
        s.text(x0 + (math.log10(v) - low) / (high - low) * (x1 - x0), y0 + 24, f"${v:g}", 13, SOFT, "middle")
    s.text((x0 + x1) / 2, y0 + 50, "model cost per task, logarithmic; two dots below $0.05 are drawn at $0.05", 13, SOFT, "middle")
    s.text(40, 98, "score", 13, SOFT)
    floor = y0 - 0.138 / 0.6 * (y0 - y1)
    s.line([(x0, floor), (x1, floor)], SOFT, 1.5, dash="5 5")
    s.text(x0 + 8, floor - 8, "0.138, the least a prize entry may score", 13, SOFT)
    best, edge = -1.0, []
    for p in sorted(points, key=lambda p: (p["dollars_per_task"], -p["score"])):
        if p["score"] > best:
            best = p["score"]
            edge.append(at(p))
    s.line(edge, GREY, 2)
    color = {"Gemini 4 Neon": BLUE, "Gemini Helium": ORANGE}
    for p in sorted(points, key=lambda p: p["model"] in color):
        s.dot(*at(p), color.get(p["model"], GREY))
    for i, (name, tone) in enumerate([*color.items(), ("Other sponsored models", GREY)]):
        s.dot(1024, 130 + 28 * i, tone)
        s.text(1038, 135 + 28 * i, name, 13)
    s.line([(1016, 214), (1032, 214)], GREY, 2)
    s.text(1038, 219, "Best score for the cost", 13)
    s.save("leaderboard_frontier")


def benchmark() -> None:
    """Every run as one mark, so nobody has to trust a mean over a handful of runs."""
    runs, cut = summary.read(), read("cut.json")["runs"]
    order = ["gemini-4-neon", "gemini-helium", "gemini-3.8-flash", "gemma-4-26b-a4b-it"]
    models = [m for m in order if any(r["model"] == m for r in runs)]
    tasks = ["feeder-sizing", "fill-acceptance", "pump-selection", "retaining-walls", "floor-beams"]
    x0, wide, high = 230, 118, 62
    s = Svg(x0 + wide * 2 * len(models) + 30, 160 + high * len(tasks) + 76)
    s.text(40, 44, "Every run on the five tasks of this repository", 22, weight=700)
    s.text(40, 72, "Same model and loop, with the four harness checks off (bare) and on (full). These are not PLE scores.", 15, SOFT)

    def cross(x: float, y: float) -> None:
        for d in (1, -1):
            s.line([(x - 5, y - 5 * d), (x + 5, y + 5 * d)], GREY, 2.5)

    for i, model in enumerate(models):
        left = x0 + wide * 2 * i
        s.text(left + wide, 116, model, 15, anchor="middle", weight=700)
        for j, config in enumerate(("bare", "full")):
            s.text(left + wide * (j + 0.5), 142, config, 14, SOFT, "middle")
        if i:
            s.line([(left, 100), (left, 160 + high * len(tasks))])
    for k, task in enumerate(tasks):
        y = 160 + high * k
        s.line([(40, y), (x0 + wide * 2 * len(models), y)])
        s.text(40, y + high / 2 + 5, task, 15)
        for i, model in enumerate(models):
            for j, config in enumerate(("bare", "full")):
                here = [r for r in runs if (r["model"], r["config"], r["task"]) == (model, config, task)]
                marks = ["miss" if any("(hard)" in m for m in r["missed"]) else "hit" for r in here]
                marks += ["cut"] * sum((r["model"], r["config"], r["task"]) == (model, config, task) for r in cut)
                for n, mark in enumerate(marks):
                    x, cy = x0 + wide * (2 * i + j + 0.5) + 24 * (n - (len(marks) - 1) / 2), y + high / 2
                    if mark == "cut":
                        cross(x, cy)
                    else:
                        s.dot(x, cy, BLUE if mark == "hit" else ORANGE, 8)
                    if mark == "miss":
                        s.dot(x, cy, "#ffffff", 4)
    y = 160 + high * len(tasks)
    s.line([(40, y), (x0 + wide * 2 * len(models), y)])
    y += 38
    s.dot(52, y, BLUE, 8)
    s.text(68, y + 5, "every hard requirement met", 14)
    s.dot(292, y, ORANGE, 8)
    s.dot(292, y, "#ffffff", 4)
    s.text(308, y + 5, "a hard requirement missed", 14)
    cross(532, y)
    s.text(548, y + 5, "cut off by the benchmark's own time limit, not scored", 14)
    s.save("benchmark")


def cover() -> None:
    s = Svg(1200, 675)
    s.rect(0, 0, 1200, 675, "#10233b")
    s.add('<g font-family="Liberation Serif, Georgia, serif">')
    s.text(80, 150, "plumbwright", 72, "#ffffff", weight=700)
    s.text(80, 205, "Every number has to lead back to its clause", 32, "#cfe0f5")
    s.add("</g>")
    rows = [("EDS-4 Rev 5", "3.1", "75 °C", True), ("EDS-4 Rev 5", "3.2", "125 %", True), ("EDS-4 Rev 5", "3.3", "not registered", False), ("RFI-112", "2", "2 %", True)]
    for i, (doc, clause, value, ok) in enumerate(rows):
        y = 290 + 66 * i
        s.rect(80, y, 700, 54, "#1b3556" if ok else "#5a2f1c", 6)
        for x, text in ((104, doc), (330, clause), (450, value)):
            s.text(x, y + 35, text, 23, "#ffffff")
        s.text(756, y + 35, "traced" if ok else "0.6 of the score", 21, "#8fd9c0" if ok else "#ffb58c", "end")
    s.text(880, 390, "0.386", 60, "#ffb58c", weight=700)
    s.text(880, 425, "one row missing", 21, "#cfe0f5")
    s.text(880, 500, "1.000", 60, "#8fd9c0", weight=700)
    s.text(880, 535, "the same files, row added", 21, "#cfe0f5")
    s.text(80, 622, "Recorded run on a self-made benchmark task, Gemini Helium", 18, "#9db6d3")
    s.save("cover")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--png", help="path of a Chromium binary")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    architecture()
    failures()
    frontier()
    benchmark()
    cover()
    if args.png:
        for path in sorted(OUT.glob("*.svg")):
            width, height = path.read_text().split('viewBox="0 0 ')[1].split('"')[0].split()
            subprocess.run([args.png, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2", f"--window-size={width},{height}",
                            f"--screenshot={path.with_suffix('.png')}", path.as_uri()], check=True, capture_output=True, timeout=60)


if __name__ == "__main__":
    main()
