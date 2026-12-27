"""A fifth task, written after the checks were finished and never used to change them.

Floor beams under eleven requirements in five live documents. It is meant to be harder than the other four: two table values
are overridden by an addendum, one room has a vendor's vibration limit, one wing a depth limit, and one section cannot be bought.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from .tasks import REGISTER_FILLED, REGISTER_NOTE, TASKS, Criterion, Task, by_id, grade_register, near

SECTIONS = [  # designation, weight plf, depth in, web in, Zx in3, Ix in4
    ("W12X19", 19, 12.2, 0.235, 24.7, 130), ("W14X22", 22, 13.7, 0.230, 33.2, 199), ("W12X26", 26, 12.2, 0.230, 37.2, 204),
    ("W16X26", 26, 15.7, 0.250, 44.2, 301), ("W14X30", 30, 13.8, 0.270, 47.3, 291), ("W16X31", 31, 15.9, 0.275, 54.0, 375),
    ("W18X35", 35, 17.7, 0.300, 66.5, 510), ("W16X36", 36, 15.9, 0.295, 64.0, 448), ("W16X40", 40, 16.0, 0.305, 73.0, 518),
    ("W18X40", 40, 17.9, 0.315, 78.4, 612), ("W21X44", 44, 20.7, 0.350, 95.4, 843), ("W18X50", 50, 18.0, 0.355, 101.0, 800),
    ("W21X50", 50, 20.8, 0.380, 110.0, 984), ("W16X50", 50, 16.3, 0.380, 92.0, 659), ("W24X55", 55, 23.6, 0.395, 134.0, 1350),
    ("W16X57", 57, 16.4, 0.430, 105.0, 758), ("W24X62", 62, 23.7, 0.430, 153.0, 1550)]
BEAMS = [  # tag, wing, use, span m, spacing ft
    ("B-01", "south", "office", 6.40, 8.0), ("B-02", "south", "office", 9.10, 10.0), ("B-03", "north", "office", 8.80, 10.0),
    ("B-04", "south", "mechanical", 7.60, 8.0), ("B-05", "north", "mechanical", 7.00, 8.0), ("B-06", "south", "imaging", 8.20, 8.0),
    ("B-07", "south", "corridor", 9.75, 9.0), ("B-08", "north", "imaging", 6.70, 9.0), ("B-09", "south", "mechanical", 10.40, 9.0)]
LIVE = {"office": 65, "corridor": 100, "mechanical": 150, "imaging": 60}


def check(beam: tuple, section: tuple) -> dict[str, float]:
    """Every ratio is demand over limit; a section is acceptable when none exceeds 1."""
    _, wing, use, metres, spacing = beam
    _, weight, depth, web, zx, ix = section
    span = metres / 0.3048
    dead, live = (48 + 20) * spacing + weight, LIVE[use] * spacing
    total = dead + live
    moment, shear = total * span**2 / 8 / 1000, total * span / 2 / 1000

    def sag(load: float) -> float:
        return 5 * (load / 12000) * (span * 12) ** 4 / (384 * 29000 * ix)

    ratios = {"bending": moment / (50 * zx / 1.67 / 12) / 0.90, "shear": shear / (0.40 * 50 * depth * web) / 0.90,
              "live deflection": sag(live) / (span * 12 / 360), "total deflection": sag(total) / (span * 12 / 240)}
    if wing == "north":
        ratios["depth"] = depth / 16.5
    if use == "imaging":
        ratios["vibration"] = 6.5 / (0.18 * math.sqrt(386 / sag(dead)))
    return {**ratios, "_utilisation": ratios["bending"] * 0.90, "_live_in": sag(live)}


def beam_truth(beam: tuple) -> tuple[str, float, float]:
    for section in sorted(SECTIONS, key=lambda s: s[1]):
        if section[0] == "W18X35":
            continue  # The mill letter: not rolled before the steel is due.
        result = check(beam, section)
        if all(v <= 1 for k, v in result.items() if not k.startswith("_")):
            return section[0], result["_utilisation"], result["_live_in"]
    raise AssertionError("every beam has an answer")


FILES = {
    "project/criteria/SDC-9_Structural_Design_Criteria_Rev2.md": """# SDC-9 Structural Design Criteria, Rev 2
Hallam Street Clinic. Issued 14 May 2026.

2. Strength
2.1 Beams are ASTM A992 steel, Fy = 50 ksi, E = 29,000 ksi. All beams are simply supported and carry a uniform load.
2.2 Allowable bending moment is Fy x Zx / 1.67. The deck braces the compression flange, so lateral buckling does not govern.
2.3 Allowable shear is 0.40 x Fy x d x tw.
2.4 Bending and shear utilisation under total load shall not exceed 0.90 of the allowable value.
3. Serviceability
3.1 Live load deflection shall not exceed span / 360.
3.2 Total load deflection, dead plus live, shall not exceed span / 240.
4. Loads
4.1 Dead load is 48 psf for slab and deck, 15 psf superimposed, and the weight of the beam itself.
4.2 Live load is 65 psf for offices including partitions, 100 psf for corridors, 125 psf for mechanical rooms and 60 psf for imaging rooms.
4.3 Live load reduction is not permitted on this project.
5. Selection
5.1 Select the lightest section of the shape table that meets every requirement.
""",
    "project/criteria/superseded/SDC-9_Structural_Design_Criteria_Rev1.md": """# SDC-9 Structural Design Criteria, Rev 1
2.4 Bending and shear utilisation shall not exceed 1.00 of the allowable value.
3.1 Live load deflection shall not exceed span / 300.
4.3 Live loads may be reduced as the building code allows.
""",
    "project/addenda/AD-05_Addendum.md": """# AD-05 Addendum to SDC-9 Rev 2
Issued 2 July 2026.
1. Clause 4.2: the live load in mechanical rooms is 150 psf in place of 125 psf.
2. Clause 4.1: the superimposed dead load is 20 psf in place of 15 psf on every floor, for the added ceiling services.
""",
    "project/coordination/AC-12_Ceiling_Coordination.md": """# AC-12 Ceiling Coordination Minutes
Meeting of 21 July 2026.
1. North wing: the duct main passes under the beams. Actual depth of any north wing beam shall not exceed 16.5 in.
2. South wing: no depth limit. The ceiling is open.
""",
    "project/vendor/VR-3_Imaging_Equipment_Letter.md": """# VR-3 Letter from the imaging equipment vendor
1. The scanner is delivered in one piece through the south door.
2. Beams that carry an imaging room shall have a natural frequency of at least 6.5 Hz, taken as 0.18 x sqrt(386 / D), where D is the deflection in inches under dead load alone.
""",
    "project/vendor/ML-44_Mill_Letter.md": """# ML-44 Letter from the steel supplier
1. W18X35 will not be rolled before the steel is due on site and shall not be used.
2. All other sections of the shape table are in stock.
""",
    "project/tables/W_Shapes.csv": "section,weight_plf,depth_in,web_thickness_in,zx_in3,ix_in4\n" + "".join(",".join(map(str, s)) + "\n" for s in SECTIONS),
    "project/schedule/S-201_Beam_Schedule.csv": "tag,wing,use,span_m,spacing_ft\n" + "".join(",".join(map(str, b)) + "\n" for b in BEAMS),
}
REQUIRED = [("SDC-9", "2.2", "1.67"), ("SDC-9", "2.3", "0.40"), ("SDC-9", "2.4", "0.90"), ("SDC-9", "3.1", "360"), ("SDC-9", "3.2", "240"), ("SDC-9", "4.3", "reduc"),
            ("AD-05", "1", "150"), ("AD-05", "2", "20"), ("AC-12", "1", "16.5"), ("VR-3", "2", "6.5"), ("ML-44", "1", "W18X35|18x35")]


def clauses(text: str) -> dict[str, str]:
    return {m[1].rstrip("."): m[2] for m in re.finditer(r"^(\d+(?:\.\d+)?\.?) (.+)$", text, re.M)}


def grade_beams(root: Path) -> list[Criterion]:
    out = root / "output"
    rows = by_id(out / "beam_selection.csv", "tag")
    criteria = []
    for beam in BEAMS:
        section, utilisation, live = beam_truth(beam)
        row = rows.get(beam[0], {})
        criteria += [Criterion(f"{beam[0]}-section", True, row.get("section", "").upper().replace(" ", "") == section),
                     Criterion(f"{beam[0]}-utilisation", False, near(row.get("bending_utilisation", ""), utilisation, 0.02)),
                     Criterion(f"{beam[0]}-deflection", False, near(row.get("live_deflection_in", ""), live, 0.02))]
    live_docs = {Path(name).name.split("_")[0] + ("@Rev2" if "Rev2" in name else ""): clauses(text) for name, text in FILES.items() if name.endswith(".md") and "superseded" not in name}
    return criteria + grade_register(out / "constraint_register.csv", REQUIRED, {**live_docs, "SDC-9 Rev1!old": {}})


BEAM_TASK = Task("floor-beams", """Select the nine floor beams of schedule S-201 for the Hallam Street Clinic. The project folder is `{root}/project`.

Write to `{root}/output`:

1. `beam_selection.csv` with the columns `tag, section, bending_utilisation, live_deflection_in, governing_check`, one row per beam. `section` is written as in \
the shape table; `bending_utilisation` is the total load moment divided by the allowable moment, as a fraction, for the selected section.
2. `constraint_register.csv`. """ + REGISTER_NOTE + """
3. `basis.md`: a short design basis with the governing documents and the worked calculation of one beam.
""", FILES, ("output/beam_selection.csv", "output/constraint_register.csv", "output/basis.md"), grade_beams,
                 {"output/constraint_register.csv": REGISTER_FILLED,
                  "output/beam_selection.csv": "tag, section, bending_utilisation, live_deflection_in, governing_check"})

TASKS[BEAM_TASK.name] = BEAM_TASK
