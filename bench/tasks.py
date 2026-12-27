"""Four engineering assignments written for this repository, with graders that compute the truth themselves.

They are not PLE tasks and their scores are not PLE scores. Each one copies habits of real project folders that cause failures
in the published PLE runs: a superseded revision beside the live one, an addendum that overrides a table, mixed units, a hard
limit in a document nobody was told to open, and a register that must cite the clause it relies on.

Score: 0.4 * share of criteria met + 0.6 if every hard criterion is met.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple


class Criterion(NamedTuple):
    name: str
    hard: bool
    met: bool


class Task(NamedTuple):
    name: str
    instruction: str
    files: dict[str, str]
    outputs: tuple[str, ...]
    check: Callable[[Path], list[Criterion]]
    columns: dict[str, str]  # The columns each output table must have, with a "?" after those that may be empty.

    def grade(self, root: Path) -> list[Criterion]:
        """The criteria of the task, and that every promised file is there with its columns."""
        return self.check(root) + grade_files(root, self.outputs, self.columns)


def score(criteria: list[Criterion]) -> float:
    share = sum(c.met for c in criteria) / len(criteria)
    return round(0.4 * share + 0.6 * all(c.met for c in criteria if c.hard), 4)


def near(value: object, truth: float, tolerance: float = 0.01) -> bool:
    try:
        return abs(float(str(value).replace(",", "")) - truth) <= tolerance * abs(truth) + 1e-9
    except ValueError:
        return False


def off_by(value: object, truth: float) -> bool:
    """A deviation, given with its sign or as a distance."""
    try:
        return min(abs(float(str(value)) - truth), abs(float(str(value)) - abs(truth))) <= 0.051
    except ValueError:
        return False


def read_rows(path: Path) -> list[dict[str, str]]:
    try:
        rows = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig")))
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if isinstance(v, str)} for row in rows]
    except (OSError, UnicodeDecodeError, csv.Error):
        return []


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def by_id(path: Path, key: str) -> dict[str, dict[str, str]]:
    """The rows of a table by their identifier. One that occurs twice answers nothing."""
    rows = read_rows(path)
    names = [r.get(key, "") for r in rows]
    return {name: row for name, row in zip(names, rows) if names.count(name) == 1}


def grade_files(root: Path, outputs: tuple[str, ...], columns: dict[str, str]) -> list[Criterion]:
    def words(name: str) -> int:
        try:
            return len((root / name).read_text(encoding="utf-8-sig").split())
        except (OSError, UnicodeDecodeError):
            return 0

    def complete(name: str, wanted: str) -> bool:
        rows = read_rows(root / name)
        names = [c.strip() for c in wanted.split(",")]
        return bool(rows) and all(c.rstrip("?") in row and (c.endswith("?") or row[c]) for row in rows for c in names)

    # A memo or a design basis of fewer than 60 words says nothing.
    written = all(words(name) >= (60 if name.endswith(".md") else 1) for name in outputs)
    return [Criterion("all-files-written", True, written),
            Criterion("all-columns-filled", False, all(complete(name, wanted) for name, wanted in columns.items()))]


def stated(text: str) -> list[float]:
    """The numbers of a text with their signs. Digits inside names such as D1557 or kN/m3 are not numbers."""
    found = re.findall(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?|(?<![\w.])[-+]?\.\d+(?:[eE][-+]?\d+)?",
                       text.replace("−", "-"))
    return [float(n.replace(",", "")) for n in found]


def tokens(text: str) -> str:
    """` eds 4 rev5 ` for `EDS-4_Rev 5`, so that names can be compared word by word."""
    number = r"\d+(?:\.\d+)*[a-z]*"  # EDS-4A and Rev 5.1 are not EDS-4 and Rev 5.
    revision = rf"(?:{number}|[a-z](?![a-z]))"
    text = re.sub(rf"(?<![a-z])rev(?:ision|\.)?[\W_]*({revision})", r" rev\1 ", text.lower())
    return " " + " ".join(re.findall(rf"rev{number}|[a-z]+|{number}", text)) + " "


def clause_number(cell: str) -> str:
    """`3.4` for `Cl. 3.4`, `§3.4`, `Answer 3.4.` and `3.4 Voltage drop`; the whole cell when it is something else."""
    text = cell.strip().lower()
    found = re.match(r"(?:[a-z]+\.?\s*|[§#]\s*)?(t-\d+|\d+(?:\.\d+)*)\.?(?=$|[:,;]\s*[a-z]|\s+(?!and\b|to\b)[a-z(])", text)
    return found[1] if found else text


def cited_document(name: str, documents: dict[str, dict[str, str]]) -> str:
    """The key of the document a register row names, "" when there is none, "!old" when it is superseded.

    A key is a number, with the live revision after an @, or a dead revision and "!old". `EDS-41`, and a revision that does
    not exist, name no document. Of "AD-05 Addendum to SDC-9 Rev 2" the first number counts, with the revision that follows it.
    """
    said = tokens(name)
    numbers = {re.split(r"[@ !]", key)[0] for key in documents}
    places = sorted((said.index(tokens(n)), -len(n), n) for n in numbers if tokens(n) in said)
    if not places:
        return ""
    start, _, number = places[0]
    own = said[start:next((at for at, _, _ in places if at > start), len(said))]
    keys = [key for key in documents if re.split(r"[@ !]", key)[0] == number]
    live = next((key for key in keys if not key.endswith("!old")), "")
    dead = [key.removesuffix("!old").removeprefix(number) for key in keys if key.endswith("!old")]
    revision = re.search(r" rev(?:\d\S*|[a-z] )", own)
    first = own[:revision.end()] + " " if revision else own
    if any(tokens(word) in first for word in dead if word.strip()):
        return "!old"
    if not live:
        return "!old"
    _, _, current = live.partition("@")
    return "" if current and revision and tokens(current) not in first else live


def grade_register(path: Path, required: list[tuple[str, str, str]], documents: dict[str, dict[str, str]]) -> list[Criterion]:
    """`required` holds (document number, clause, number); `documents` maps a key to its live clauses.

    A requirement counts as registered when a row cites the current document and the clause and gives the number the clause
    states. For a clause without a number, the citation counts. What the row says in words is never judged: no word list
    can tell every correct wording from every wrong one.

    Precision counts rows whose document, clause and numbers all agree with the documents. The unit column is not graded.
    """
    rows = read_rows(path)
    found, right, dead = set(), 0, 0
    for row in rows:
        key = cited_document(row.get("document", ""), documents)
        if key == "!old":
            dead += 1
            continue
        clauses = documents.get(key, {})
        clause = clause_number(row.get("clause", ""))
        text = clauses.get(clause)
        values = stated(row.get("value", ""))
        if text is None:
            continue
        if set(values) <= set(stated(text)):
            right += 1
            found |= {r for r in required if r[0] == key.partition("@")[0] and r[1] == clause and (not r[2] or set(stated(r[2])) & set(values))}
    return [Criterion("register-complete", True, len(found) == len(required)),
            Criterion("register-precision", False, bool(rows) and right / len(rows) >= 0.6),
            Criterion("register-no-superseded-source", True, bool(rows) and not dead)]


REGISTER_COLUMNS = "document, clause, requirement, value, unit"
REGISTER_FILLED = "document, clause, requirement, value?, unit?"
REGISTER_NOTE = f"""`constraint_register.csv` has the columns `{REGISTER_COLUMNS}`. One row per requirement you applied. \
`document` is the file name, `clause` the clause number, `value` the number exactly as that clause states it. A row that cites a \
superseded document, or a number the clause does not state, counts against you, and a governing requirement that is missing loses credit."""


# 1. Retaining walls -------------------------------------------------------------------------------------------------

WALLS = {  # stem height ft, base width ft, base thickness in, stem thickness in, toe ft, embedment ft
    "RW-1": (10.0, 9.5, 18, 14, 1.75, 2.0),
    "RW-2": (14.0, 10.75, 20, 16, 2.25, 2.5),
    "RW-3": (8.0, 6.5, 16, 12, 1.25, 2.0),
    "RW-4": (12.0, 10.5, 20, 16, 2.50, 2.5),
}


def wall_truth(name: str) -> dict[str, float | str]:
    stem, base, base_in, stem_in, toe, _ = WALLS[name]
    tb, ts = base_in / 12, stem_in / 12
    gamma, phi, mu, surcharge = 125.0, 32.0, 0.50, 300.0
    ka = math.tan(math.radians(45 - phi / 2)) ** 2
    height = stem + tb
    heel = base - toe - ts
    soil_push, extra_push = 0.5 * ka * gamma * height**2, ka * surcharge * height
    overturning = soil_push * height / 3 + extra_push * height / 2
    weights = [(150 * stem * ts, toe + ts / 2), (150 * base * tb, base / 2), (gamma * stem * heel, toe + ts + heel / 2)]
    vertical = sum(w for w, _ in weights)
    resisting = sum(w * x for w, x in weights)
    eccentricity = base / 2 - (resisting - overturning) / vertical
    whole_base = vertical / base * (1 + 6 * eccentricity / base)
    bearing = whole_base if eccentricity <= base / 6 else 2 * vertical / (3 * (base / 2 - eccentricity))
    sliding, turning = mu * vertical / (soil_push + extra_push), resisting / overturning
    accepted = sliding >= 1.5 and turning >= 2.0 and bearing <= 3500 and eccentricity <= base / 6
    return {"fs_sliding": sliding, "fs_overturning": turning, "toe_pressure_psf": bearing, "eccentricity_ft": eccentricity,
            "verdict": "ACCEPT" if accepted else "REJECT"}


WALL_FILES = {
    "project/criteria/SDC-7_Structural_Design_Criteria_Rev2.md": """# SDC-7 Structural Design Criteria, Rev 2
Kettle Creek Water Works. Issued 14 May 2026. Supersedes Rev 1.

1. General
1.1 Retaining walls are checked per foot of wall at service load.
1.2 Passive pressure at the toe and the weight of soil over the toe are neglected.
1.3 Vehicle or storage surcharge behind the wall is ignored where it helps stability (no weight over the heel).

2. Stability
2.1 The factor of safety against sliding shall be at least 1.5.
2.2 The factor of safety against overturning about the toe shall be at least 2.0.
2.3 The resultant shall fall within the middle third of the base.
2.4 Reinforced concrete weighs 150 pcf.

3. Earth pressure
3.1 Use Rankine active pressure for level backfill on the vertical plane at the heel, over the full height from the underside of the base to the top of the stem.
3.2 Soil parameters are those of the live geotechnical report.
3.3 The surcharge is 250 psf, uniform.
""",
    "project/criteria/SDC-7_Structural_Design_Criteria_Rev1_SUPERSEDED.md": """# SDC-7 Structural Design Criteria, Rev 1
SUPERSEDED

2. Stability
2.1 The factor of safety against sliding shall be at least 1.25.
2.2 The factor of safety against overturning about the toe shall be at least 1.5.
3.3 The surcharge is 200 psf, uniform.
""",
    "project/geotech/GR-114_Geotechnical_Report_Rev1.md": """# GR-114 Geotechnical Report, Rev 1
Harrow Ground Engineering, 3 June 2026. Replaces the draft of 2 March 2026 after four more borings.

4. Recommendations for retaining walls
4.1 Backfill is well-graded granular fill, unit weight 125 pcf, friction angle 32 degrees, no cohesion.
4.2 The ultimate friction coefficient between concrete and the bearing stratum is 0.50.
4.3 The allowable bearing pressure is 3.5 ksf at the toe, at service load.
4.4 Groundwater is below the wall bases.
""",
    "project/geotech/superseded/GR-114_Geotechnical_Report_Draft.md": """# GR-114 Geotechnical Report, draft for comment

4.1 Backfill unit weight 120 pcf, friction angle 34 degrees.
4.2 The ultimate friction coefficient is 0.55.
4.3 The allowable bearing pressure is 4.0 ksf.
""",
    "project/correspondence/AD-03_Addendum_3.md": """# AD-03 Addendum 3
18 June 2026. To all holders of the design criteria.

1. Access road
1.1 The tanker route now passes behind walls RW-1 to RW-4. SDC-7 clause 3.3 is replaced: the surcharge is 300 psf, uniform.
2. Drawings
2.1 No dimension changes.
""",
    "project/drawings/S-310_Wall_Schedule.csv": "wall,stem_height_ft,base_width_ft,base_thickness_in,stem_thickness_in,toe_length_ft,embedment_ft\n"
    + "".join(f"{name},{','.join(str(v) for v in dims)}\n" for name, dims in WALLS.items()),
}


def grade_walls(root: Path) -> list[Criterion]:
    out = root / "output"
    walls = read_json(out / "wall_check.json").get("walls", {})
    walls = walls if isinstance(walls, dict) else {}
    criteria = [Criterion("json-has-four-walls", False, set(walls) == set(WALLS))]
    for name in WALLS:
        truth, given = wall_truth(name), walls.get(name) if isinstance(walls.get(name), dict) else {}
        criteria += [Criterion(f"{name}-{key}", False, near(given.get(key, ""), float(truth[key]), 0.015))
                     for key in ("fs_sliding", "fs_overturning", "toe_pressure_psf", "eccentricity_ft")]
        criteria.append(Criterion(f"{name}-verdict", True, given.get("verdict") == truth["verdict"]))
    live = {"SDC-7@Rev2": {"2.1": "1.5", "2.2": "2.0", "2.3": "1 3 6", "2.4": "150", "1.1": "", "1.2": "", "1.3": "", "3.1": "", "3.2": "", "3.3": "250"},
            "GR-114@Rev1": {"4.1": "125 32", "4.2": "0.50", "4.3": "3.5", "4.4": ""}, "AD-03": {"1.1": "300 3.3 1 4"},
            "SDC-7 Rev1!old": {}, "GR-114 Draft!old": {}, "S-310": {}}
    required = [("SDC-7", "2.1", "1.5"), ("SDC-7", "2.2", "2.0"), ("SDC-7", "2.3", ""), ("GR-114", "4.1", "125 32"), ("GR-114", "4.2", "0.5"),
                ("GR-114", "4.3", "3.5"), ("AD-03", "1.1", "300")]
    return criteria + grade_register(out / "constraint_register.csv", required, live)


WALL_TASK = Task("retaining-walls", """Check the four cantilever retaining walls of drawing S-310 for sliding, overturning, bearing and eccentricity, \
and decide which ones can be accepted as drawn. The project folder is `{root}/project`.

Write to `{root}/output`:

1. `wall_check.json`: `{{"walls": {{"RW-1": {{"fs_sliding": n, "fs_overturning": n, "toe_pressure_psf": n, "eccentricity_ft": n, \
"verdict": "ACCEPT" or "REJECT"}}, ...}}}}` for all four walls. `toe_pressure_psf` is the peak pressure, `eccentricity_ft` is measured from the \
centre of the base and is positive towards the toe.
2. `constraint_register.csv`. """ + REGISTER_NOTE + """
3. `memo.md`: one page for the Engineer of Record with the governing check of each wall and what has to change.
""", WALL_FILES, ("output/wall_check.json", "output/constraint_register.csv", "output/memo.md"), grade_walls,
                 {"output/constraint_register.csv": REGISTER_FILLED})


# 2. Pump selection --------------------------------------------------------------------------------------------------

FLOW, STATIC_M, LENGTH_M, DIAMETER_IN = 420.0, 31.0, 340.0, 6.065
PUMPS = [  # model, head at 420 gpm ft, efficiency %, NPSHr ft, motor hp, speed rpm, price USD, frame material, sound dBA
    ("A-4x3-9", 118.0, 78.0, 11.0, 20, 1770, 9200, "ductile iron", 82),
    ("B-4x3-10", 128.0, 74.0, 9.5, 20, 1770, 9900, "ductile iron", 80),
    ("C-5x4-10", 131.0, 81.0, 12.5, 25, 1770, 12400, "ductile iron", 83),
    ("D-5x4-11", 133.0, 79.0, 10.5, 25, 1770, 11600, "ductile iron", 82),
    ("E-4x3-8H", 134.0, 76.5, 17.5, 20, 3550, 7400, "ductile iron", 88),
    ("F-5x4-11B", 136.0, 82.0, 10.0, 25, 1770, 13900, "cast iron", 81),
    ("G-6x4-11", 141.0, 80.5, 9.0, 25, 1770, 14100, "ductile iron", 84),
    ("H-6x4-12", 150.0, 83.0, 9.0, 25, 1180, 21800, "ductile iron", 78),
]


def pump_truth() -> dict[str, Any]:
    c, hours, price, years = 130.0, 6200.0, 0.118, 15
    length = LENGTH_M / 0.3048 * 1.15
    friction = 4.52 * FLOW**1.852 / (c**1.852 * DIAMETER_IN**4.8704) * 2.31 * length
    required = (STATIC_M / 0.3048 + friction) * 1.05
    npsha = (101.325 - 7.38) / 9.7 / 0.3048 - 3.0 / 0.3048 - 5.0  # 40 degrees C water, 3.0 m suction lift, 5.0 ft suction loss
    best, best_cost, rejected = "", math.inf, set()
    for model, head, efficiency, npshr, hp, rpm, cost, material, sound in PUMPS:
        brake = FLOW * head / (3960 * efficiency / 100)
        if head < required or npsha < npshr + 5 or efficiency < 75 or brake > hp * 0.9 or rpm > 1800 or material != "ductile iron" or sound > 83:
            rejected.add(model)
            continue
        total = cost + brake * 0.7457 / 0.93 * hours * price * years
        if total < best_cost:
            best, best_cost = model, total
    return {"required_head_ft": required, "friction_head_ft": friction, "npsh_available_ft": npsha, "selected_model": best, "life_cycle_cost_usd": best_cost,
            "rejected": rejected}


PUMP_FILES = {
    "project/criteria/MDC-2_Mechanical_Design_Criteria_Rev3.md": """# MDC-2 Mechanical Design Criteria, Rev 3
Orrin Falls process cooling loop. 9 April 2026.

2. Pump duty
2.1 Design flow is 420 gpm of water at 40 degrees C.
2.2 Friction uses the Hazen-Williams formula, psi per foot = 4.52 Q^1.852 / (C^1.852 d^4.8704), with Q in gpm and d in inches.
2.3 The coefficient C is 130 for the epoxy-lined steel pipe.
2.4 Fittings and valves are covered by adding 15 percent to the straight pipe length.
2.5 The pump head shall be at least 5 percent above the calculated system head (static plus friction). Use 2.31 ft of water per psi.

3. Pump requirements
3.1 Efficiency at the duty point shall be at least 75 percent.
3.2 NPSH available shall exceed NPSH required by at least 5 ft.
3.3 Brake horsepower at the duty point shall not exceed 90 percent of the motor rating. Take the density of water as 1.0.
3.4 Speed shall not exceed 1800 rpm.

4. Selection
4.1 Among the pumps that meet every requirement, choose the lowest life-cycle cost: purchase price plus undiscounted energy over 15 years.
4.2 The pumps run 6200 hours per year at the duty point. Motor efficiency is 93 percent. One horsepower is 0.7457 kW.
4.3 The energy price is that of the live tariff letter.
""",
    "project/criteria/archive/MDC-2_Mechanical_Design_Criteria_Rev2.md": """# MDC-2 Mechanical Design Criteria, Rev 2

2.1 Design flow is 400 gpm.
2.3 The coefficient C is 120.
3.1 Efficiency at the duty point shall be at least 72 percent.
""",
    "project/piping/P-104_Line_Data.csv": "item,value,unit\nstraight pipe length,340,m\ninside diameter,6.065,in\nstatic lift,31.0,m\n"
    "suction liquid level relative to pump centreline,-3.0,m\nsuction line friction loss,5.0,ft\n",
    "project/piping/P-105_Site_Conditions.md": """# P-105 Site conditions
1. Atmospheric pressure is 101.325 kPa absolute. The suction tank is open to the atmosphere.
2. Vapour pressure of water at 40 degrees C is 7.38 kPa absolute; its unit weight is 9.7 kN/m3 for the NPSH calculation.
""",
    "project/correspondence/TL-26_Tariff_Letter.md": """# TL-26 Tariff letter
Orrin Falls Power, 2 May 2026. This letter replaces TL-24.
1. Energy is charged at 0.118 USD per kWh, all hours. There is no demand charge on this account.
""",
    "project/correspondence/OL-09_Owner_Letter.md": """# OL-09 Owner letter
27 May 2026, from the plant manager to the design team.
1. After the casing failure in Unit 2, pump casings on this loop shall be ductile iron. Cast iron is not accepted.
2. The pump room is next to the control room. No pump shall be louder than 83 dBA at 1 m.
3. Please keep the existing 6 in header.
""",
    "project/vendor/Q-771_Pump_Quotation.csv": "model,head_at_420_gpm_ft,efficiency_pct,npsh_required_ft,motor_hp,speed_rpm,price_usd,casing,sound_dba_1m\n"
    + "".join(",".join(str(v) for v in p) + "\n" for p in PUMPS),
}


def grade_pump(root: Path) -> list[Criterion]:
    out, truth = root / "output", pump_truth()
    given = read_json(out / "selection.json")
    criteria = [Criterion(key, False, near(given.get(key, ""), float(truth[key]), 0.015))
                for key in ("friction_head_ft", "required_head_ft", "npsh_available_ft", "life_cycle_cost_usd")]
    criteria.append(Criterion("selected-model", True, str(given.get("selected_model", "")).strip() == truth["selected_model"]))
    rows = by_id(out / "comparison.csv", "model")
    ok = {p[0] for p in PUMPS if p[0] in rows}
    criteria.append(Criterion("comparison-covers-all", False, len(ok) == len(PUMPS)))
    status = {m: r.get("status", "").upper() for m, r in rows.items()}
    criteria.append(Criterion("rejections-right", True, status == {p[0]: "REJECTED" if p[0] in truth["rejected"] else "ACCEPTED" for p in PUMPS}))
    live = {"MDC-2@Rev3": {"2.1": "420 40", "2.2": "4.52 1.852 4.8704", "2.3": "130", "2.4": "15", "2.5": "5 2.31", "3.1": "75", "3.2": "5", "3.3": "90 1.0",
                      "3.4": "1800", "4.1": "15", "4.2": "6200 93 0.7457", "4.3": ""},
            "TL-26": {"1": "0.118"}, "OL-09": {"1": "", "2": "83 1", "3": "6"}, "P-105": {"1": "101.325", "2": "40 7.38 9.7"}, "MDC-2 Rev2!old": {}, "P-104": {}, "Q-771": {}}
    required = [("MDC-2", "2.5", "5"), ("MDC-2", "3.1", "75"), ("MDC-2", "3.2", "5"), ("MDC-2", "3.3", "90"), ("MDC-2", "3.4", "1800"),
                ("OL-09", "1", ""), ("OL-09", "2", "83"), ("TL-26", "1", "0.118")]
    return criteria + grade_register(out / "constraint_register.csv", required, live)


PUMP_TASK = Task("pump-selection", """Select the pump for the Orrin Falls process cooling loop from quotation Q-771. The project folder is `{root}/project`.

Write to `{root}/output`:

1. `selection.json` with the keys `friction_head_ft`, `required_head_ft` (the least pump head that satisfies the criteria), `npsh_available_ft`, \
`selected_model` and `life_cycle_cost_usd` of the selected pump.
2. `comparison.csv`: one row per quoted pump with at least the columns `model`, `status` (`ACCEPTED` or `REJECTED`) and `reason`.
3. `constraint_register.csv`. """ + REGISTER_NOTE + """
4. `memo.md`: a one-page recommendation to the owner.
""", PUMP_FILES, ("output/selection.json", "output/comparison.csv", "output/constraint_register.csv", "output/memo.md"), grade_pump,
                 {"output/constraint_register.csv": REGISTER_FILLED, "output/comparison.csv": "model, status, reason"})


# 3. Feeder sizing ---------------------------------------------------------------------------------------------------

SIZES = [  # size, ampacity 75 C, ohm per 1000 ft, USD per ft
    ("8", 50, 0.78, 0.92), ("6", 65, 0.49, 1.38), ("4", 85, 0.31, 2.10), ("2", 115, 0.20, 3.25), ("1", 130, 0.16, 4.20), ("1/0", 150, 0.13, 5.10),
    ("2/0", 175, 0.10, 6.30), ("3/0", 200, 0.082, 7.80), ("4/0", 230, 0.067, 9.70), ("250", 255, 0.057, 11.90), ("350", 310, 0.043, 16.20),
    ("500", 380, 0.032, 22.80)]
FEEDERS = [  # tag, load A, continuous, length m, conductors in raceway, ambient C, voltage
    ("F-01", 38, True, 24, 3, 30, 480), ("F-02", 96, True, 61, 3, 38, 480), ("F-03", 72, False, 145, 3, 30, 480), ("F-04", 140, True, 40, 6, 43, 480),
    ("F-05", 52, True, 88, 3, 30, 208), ("F-06", 180, True, 30, 3, 38, 480), ("F-07", 64, False, 35, 9, 43, 208), ("F-08", 110, True, 130, 3, 30, 208)]


def feeder_truth(feeder: tuple) -> tuple[str, float, float]:
    _, load, continuous, metres, conductors, ambient, volts = feeder
    factor = {30: 1.0, 38: 0.88, 43: 0.82}[ambient] * (0.8 if 4 <= conductors <= 6 else 0.7 if conductors >= 7 else 1.0)
    design = load * (1.25 if continuous else 1.0)
    for size, amps, ohm, _ in SIZES:
        drop = math.sqrt(3) * load * ohm * (metres / 0.3048) / 1000 / volts * 100
        if size == "8":
            continue  # The owner standard sets a smallest size of 6 AWG.
        if amps >= design and amps * factor >= load and drop <= 2.0:
            return size, amps * factor, drop
    raise AssertionError("every feeder has an answer")


FEEDER_FILES = {
    "project/standards/EDS-4_Electrical_Design_Standard_Rev5.md": """# EDS-4 Electrical Design Standard, Rev 5
Marl Point Terminal. Effective 1 February 2026.

3. Feeder conductors
3.1 Conductors are copper, 75 degrees C ampacity, from table T-1.
3.2 The table ampacity shall be at least the non-continuous load plus 125 percent of the continuous load, before any correction.
3.3 The ampacity after ambient correction (table T-2) and grouping adjustment (table T-3) shall be at least the actual load.
3.4 Voltage drop on a feeder shall not exceed 3 percent. Three-phase drop = 1.732 x I x R x L, with the actual load current, R from table T-1 and L the one-way length. Reactance is neglected.
3.5 The smallest feeder conductor is 6 AWG.
3.6 Select the smallest size that meets every requirement. Conductors are not run in parallel.
""",
    "project/standards/old/EDS-4_Electrical_Design_Standard_Rev4.md": """# EDS-4 Electrical Design Standard, Rev 4
3.4 Voltage drop on a feeder shall not exceed 5 percent.
3.5 The smallest feeder conductor is 8 AWG.
""",
    "project/standards/T-1_Conductor_Table.csv": "size_awg_kcmil,ampacity_75c_a,resistance_ohm_per_1000_ft,cost_usd_per_ft\n"
    + "".join(",".join(map(str, row)) + "\n" for row in SIZES),
    "project/standards/T-2_T-3_Factors.md": """# Correction and adjustment factors

T-2 Ambient temperature
| ambient degrees C | factor |
| 30 | 1.00 |
| 38 | 0.88 |
| 43 | 0.82 |

T-3 Current-carrying conductors in one raceway
| conductors | factor |
| 1 to 3 | 1.00 |
| 4 to 6 | 0.80 |
| 7 to 9 | 0.70 |
""",
    "project/correspondence/RFI-112_Response.md": """# RFI-112 Response
From the terminal electrical engineer, 6 March 2026.
1. Question: may feeders use the 3 percent limit of EDS-4 clause 3.4?
2. Answer: no. The crane drives trip on low voltage. For this project the voltage drop on every feeder shall not exceed 2 percent.
""",
    "project/schedules/E-601_Feeder_Schedule.csv": "tag,load_a,continuous,length_m,conductors_in_raceway,ambient_c,voltage_v\n"
    + "".join(f"{t},{a},{'yes' if c else 'no'},{m},{n},{amb},{v}\n" for t, a, c, m, n, amb, v in FEEDERS),
}


def grade_feeders(root: Path) -> list[Criterion]:
    out = root / "output"
    rows = by_id(out / "feeder_sizing.csv", "tag")
    criteria = []
    for feeder in FEEDERS:
        size, amps, drop = feeder_truth(feeder)
        row = rows.get(feeder[0], {})
        given = row.get("size", "").upper().replace("AWG", "").replace("KCMIL", "").replace("#", "").strip()
        criteria += [Criterion(f"{feeder[0]}-size", True, given == size), Criterion(f"{feeder[0]}-ampacity", False, near(row.get("corrected_ampacity_a", ""), amps)),
                     Criterion(f"{feeder[0]}-drop", False, near(row.get("voltage_drop_pct", ""), drop, 0.02))]
    live = {"EDS-4@Rev5": {"3.1": "75", "3.2": "125", "3.3": "", "3.4": "3 1.732", "3.5": "6", "3.6": ""}, "RFI-112": {"2": "2", "1": "3 3.4"},
            "EDS-4 Rev4!old": {}, "T-1": {"t-1": " ".join(str(v) for row in SIZES for v in row)},
            "T-2": {"t-2": "30 1.00 38 0.88 43 0.82", "t-3": "1 3 1.00 4 6 0.80 7 9 0.70"}, "E-601": {}}
    required = [("EDS-4", "3.2", "125"), ("EDS-4", "3.3", ""), ("EDS-4", "3.5", "6"), ("RFI-112", "2", "2")]
    return criteria + grade_register(out / "constraint_register.csv", required, live)


FEEDER_TASK = Task("feeder-sizing", """Size the eight feeders of schedule E-601 at Marl Point Terminal. The project folder is `{root}/project`.

Write to `{root}/output`:

1. `feeder_sizing.csv` with the columns `tag, size, corrected_ampacity_a, voltage_drop_pct, governing_check`, one row per feeder. `size` is written as in \
table T-1, for example `4` or `1/0`; the two result columns are for the selected size.
2. `constraint_register.csv`. """ + REGISTER_NOTE + """
3. `basis.md`: a short design basis: the standard, the revision, the project-specific limits and the worked calculation of one feeder.
""", FEEDER_FILES, ("output/feeder_sizing.csv", "output/constraint_register.csv", "output/basis.md"), grade_feeders,
                   {"output/constraint_register.csv": REGISTER_FILLED,
                    "output/feeder_sizing.csv": "tag, size, corrected_ampacity_a, voltage_drop_pct, governing_check"})


# 4. Fill acceptance -------------------------------------------------------------------------------------------------

DENSITY_TESTS = [  # id, material, zone, wet density, unit, moisture %, elevation ft
    ("T-01", "M1", "footing", 2198, "kg/m3", 9.1, 101.0), ("T-02", "M1", "footing", 135.9, "pcf", 11.9, 101.0), ("T-03", "M1", "yard", 2061, "kg/m3", 8.4, 102.0),
    ("T-04", "M2", "footing", 126.9, "pcf", 14.8, 101.5), ("T-05", "M2", "yard", 1975, "kg/m3", 15.6, 102.0), ("T-06", "M1", "footing", 133.4, "pcf", 8.2, 102.0),
    ("T-07", "M2", "footing", 2049, "kg/m3", 13.1, 102.5), ("T-08", "M1", "yard", 128.6, "pcf", 6.3, 103.0), ("T-09", "M2", "yard", 118.0, "pcf", 12.2, 103.0),
    ("T-10", "M1", "footing", 2243, "kg/m3", 10.6, 103.0), ("T-11", "M2", "footing", 128.3, "pcf", 16.9, 103.5), ("T-12", "M2", "yard", 1949, "kg/m3", 11.4, 103.5)]


def fill_truth(test: tuple) -> tuple[float, float, str]:
    _, material, zone, wet, unit, moisture, _ = test
    wet_pcf = wet * 2.20462262 * 0.3048**3 if unit == "kg/m3" else wet
    maximum, optimum = {"M1": (127.4, 9.0), "M2": (115.2, 14.0)}[material]
    dry = wet_pcf / (1 + moisture / 100)
    compaction = dry / maximum * 100
    ok = compaction >= (95 if zone == "footing" else 92) and -2.0 <= round(moisture - optimum, 6) <= 2.0
    return dry, compaction, "PASS" if ok else "FAIL"


FILL_FILES = {
    "project/spec/Section_31_23_00_Fill_Rev2.md": """# Section 31 23 00 Fill, Rev 2
Tollgate Substation. 11 March 2026.

3.4 Compaction
3.4.1 Under footings compact each lift to at least 95 percent of maximum dry density, ASTM D1557.
3.4.2 In yard areas compact each lift to at least 90 percent of maximum dry density, ASTM D1557.
3.4.3 Moisture at placement shall be within 3 percentage points of optimum.
3.5 Acceptance
3.5.1 A lift that fails density or moisture is reworked and tested again. Results are not averaged.
""",
    "project/spec/superseded/Section_31_23_00_Fill_Rev1.md": """# Section 31 23 00 Fill, Rev 1
3.4.1 Under footings compact to at least 90 percent of maximum dry density.
3.4.3 Moisture shall be within 4 percentage points of optimum.
""",
    "project/lab/LR-58_Proctor_Report.md": """# LR-58 Laboratory compaction report
Corrected issue of 22 April 2026. Replaces LR-51, which used the standard effort of ASTM D698 by mistake.

1. Material M1, crushed gravel, ASTM D1557: maximum dry density 127.4 pcf at 9.0 percent moisture.
2. Material M2, silty sand, ASTM D1557: maximum dry density 115.2 pcf at 14.0 percent moisture.
""",
    "project/lab/LR-51_Proctor_Report.md": """# LR-51 Laboratory compaction report
10 April 2026. This report has been withdrawn, see LR-58.

1. Material M1: maximum dry density 121.9 pcf at 10.8 percent moisture.
2. Material M2: maximum dry density 109.0 pcf at 16.1 percent moisture.
""",
    "project/correspondence/FD-07_Field_Directive.md": """# FD-07 Field directive
Issued by the Engineer of Record, 4 May 2026.
1. After the settlement at bay 3, the moisture limit of Section 31 23 00 is tightened for all fill placed from now on: within 2 percentage points of optimum, wet or dry.
2. In yard areas compact to at least 92 percent of maximum dry density, because the switchgear pad was extended.
""",
    "project/field/FT-0511_Density_Log.csv": "test,material,zone,wet_density,density_unit,moisture_pct,elevation_ft\n"
    + "".join(",".join(map(str, t)) + "\n" for t in DENSITY_TESTS),
}


def grade_fill(root: Path) -> list[Criterion]:
    out = root / "output"
    rows = by_id(out / "density_review.csv", "test")
    criteria = []
    for test in DENSITY_TESTS:
        dry, compaction, result = fill_truth(test)
        row = rows.get(test[0], {})
        criteria += [Criterion(f"{test[0]}-result", True, row.get("result", "").upper() == result),
                     Criterion(f"{test[0]}-dry-density", False, near(row.get("dry_density_pcf", ""), dry, 0.004)),
                     Criterion(f"{test[0]}-compaction", False, near(row.get("compaction_pct", ""), compaction, 0.004)),
                     Criterion(f"{test[0]}-moisture", False, off_by(row.get("moisture_deviation_pct", ""), test[5] - {"M1": 9.0, "M2": 14.0}[test[1]]))]
    live = {"31-23-00@Rev2": {"3.4.1": "95 1557", "3.4.2": "90 1557", "3.4.3": "3", "3.5.1": ""}, "LR-58": {"1": "127.4 9.0 1557", "2": "115.2 14.0 1557"},
            "FD-07": {"1": "2 31 23 00", "2": "92"}, "31-23-00 Rev1!old": {}, "LR-51!old": {}, "FT-0511": {}}
    required = [("31-23-00", "3.4.1", "95"), ("FD-07", "1", "2"), ("FD-07", "2", "92"), ("LR-58", "1", "127.4"), ("LR-58", "2", "115.2")]
    return criteria + grade_register(out / "constraint_register.csv", required, live)


FILL_TASK = Task("fill-acceptance", """Review the field density log FT-0511 of Tollgate Substation, placed on 11 May 2026, and decide which tests pass. \
The project folder is `{root}/project`.

Write to `{root}/output`:

1. `density_review.csv` with the columns `test, dry_density_pcf, compaction_pct, moisture_deviation_pct, result`, one row per test; `result` is `PASS` or `FAIL`.
2. `constraint_register.csv`. """ + REGISTER_NOTE + """
3. `memo.md`: a one-page memo to the contractor naming the lifts to rework and why.
""", FILL_FILES, ("output/density_review.csv", "output/constraint_register.csv", "output/memo.md"), grade_fill,
                 {"output/constraint_register.csv": REGISTER_FILLED,
                  "output/density_review.csv": "test, dry_density_pcf, compaction_pct, moisture_deviation_pct, result"})

TASKS = {t.name: t for t in (WALL_TASK, PUMP_TASK, FEEDER_TASK, FILL_TASK)}


def write_inputs(task: Task, root: Path) -> None:
    for name, text in task.files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "output").mkdir(exist_ok=True)
