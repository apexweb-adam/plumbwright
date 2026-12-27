"""Dimensional arithmetic for engineering quantities, standard library only.

A quantity is an SI magnitude plus an exponent vector over (mass, length, time, temperature, current).
Pound-mass and pound-force are different units here: `lb` is force, as US structural and civil documents use it,
and `lbm` is mass. `pcf` and `psf` follow the same convention.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import NamedTuple

Dim = tuple[float, float, float, float, float]
NONE: Dim = (0, 0, 0, 0, 0)

FT, INCH, LBM, G0 = 0.3048, 0.0254, 0.45359237, 9.80665
LBF = LBM * G0
GAL = 231 * INCH**3
BTU = 1055.05585262


class UnitError(ValueError):
    """The text is not a quantity, or the dimensions do not agree."""


class Quantity(NamedTuple):
    si: float
    dim: Dim

    def __str__(self) -> str:
        return f"{self.si:.6g} {dim_name(self.dim)}".strip()


M: Dim = (1, 0, 0, 0, 0)
L: Dim = (0, 1, 0, 0, 0)
T: Dim = (0, 0, 1, 0, 0)
K: Dim = (0, 0, 0, 1, 0)
A: Dim = (0, 0, 0, 0, 1)
AREA: Dim = (0, 2, 0, 0, 0)
VOLUME: Dim = (0, 3, 0, 0, 0)
FORCE: Dim = (1, 1, -2, 0, 0)
PRESSURE: Dim = (1, -1, -2, 0, 0)
ENERGY: Dim = (1, 2, -2, 0, 0)
POWER: Dim = (1, 2, -3, 0, 0)
FLOW: Dim = (0, 3, -1, 0, 0)
LINE: Dim = (1, 0, -2, 0, 0)
UNIT_WEIGHT: Dim = (1, -2, -2, 0, 0)
VOLT: Dim = (1, 2, -3, 0, -1)
OHM: Dim = (1, 2, -3, 0, -2)

UNITS: dict[str, tuple[float, Dim]] = {
    # length
    "m": (1, L), "mm": (1e-3, L), "cm": (1e-2, L), "km": (1e3, L), "um": (1e-6, L),
    "ft": (FT, L), "foot": (FT, L), "feet": (FT, L), "lf": (FT, L), "in": (INCH, L), "inch": (INCH, L),
    "inches": (INCH, L), "yd": (3 * FT, L), "mi": (5280 * FT, L), "mil": (INCH / 1000, L),
    # area and volume
    "sf": (FT**2, AREA), "sqft": (FT**2, AREA), "sqin": (INCH**2, AREA), "acre": (43560 * FT**2, AREA),
    "ac": (43560 * FT**2, AREA), "ha": (1e4, AREA), "kcmil": (math.pi / 4 * INCH**2 * 1e-3, AREA),
    "cf": (FT**3, VOLUME), "cuft": (FT**3, VOLUME), "cy": (27 * FT**3, VOLUME), "gal": (GAL, VOLUME),
    "l": (1e-3, VOLUME), "ml": (1e-6, VOLUME),
    # mass and force
    "kg": (1, M), "g": (1e-3, M), "tonne": (1e3, M), "lbm": (LBM, M), "slug": (LBF / FT, M),
    "n": (1, FORCE), "kn": (1e3, FORCE), "mn": (1e6, FORCE), "lb": (LBF, FORCE), "lbs": (LBF, FORCE),
    "lbf": (LBF, FORCE), "kip": (1e3 * LBF, FORCE), "kips": (1e3 * LBF, FORCE), "ton": (2e3 * LBF, FORCE),
    "tons": (2e3 * LBF, FORCE), "tonf": (2e3 * LBF, FORCE),
    # distributed load, pressure, unit weight
    "plf": (LBF / FT, LINE), "klf": (1e3 * LBF / FT, LINE),
    "pa": (1, PRESSURE), "kpa": (1e3, PRESSURE), "mpa": (1e6, PRESSURE), "gpa": (1e9, PRESSURE),
    "bar": (1e5, PRESSURE), "psf": (LBF / FT**2, PRESSURE), "ksf": (1e3 * LBF / FT**2, PRESSURE),
    "psi": (LBF / INCH**2, PRESSURE), "ksi": (1e3 * LBF / INCH**2, PRESSURE), "tsf": (2e3 * LBF / FT**2, PRESSURE),
    "ftwc": (62.4 * LBF / FT**2, PRESSURE), "inwc": (62.4 * LBF / FT**2 / 12, PRESSURE),
    "pcf": (LBF / FT**3, UNIT_WEIGHT), "pci": (LBF / INCH**3, UNIT_WEIGHT), "kcf": (1e3 * LBF / FT**3, UNIT_WEIGHT),
    # time, speed, flow
    "s": (1, T), "sec": (1, T), "ms": (1e-3, T), "min": (60, T), "minutes": (60, T), "h": (3600, T), "hr": (3600, T),
    "hrs": (3600, T), "hours": (3600, T), "day": (86400, T), "days": (86400, T), "yr": (365.25 * 86400, T),
    "year": (365.25 * 86400, T), "years": (365.25 * 86400, T), "hz": (1, (0, 0, -1, 0, 0)),
    "rpm": (math.pi / 30, (0, 0, -1, 0, 0)),
    "mph": (5280 * FT / 3600, (0, 1, -1, 0, 0)), "fps": (FT, (0, 1, -1, 0, 0)), "fpm": (FT / 60, (0, 1, -1, 0, 0)),
    "gpm": (GAL / 60, FLOW), "gpd": (GAL / 86400, FLOW), "mgd": (1e6 * GAL / 86400, FLOW), "cfs": (FT**3, FLOW),
    "cfm": (FT**3 / 60, FLOW), "lps": (1e-3, FLOW),
    # energy and power
    "j": (1, ENERGY), "kj": (1e3, ENERGY), "mj": (1e6, ENERGY), "wh": (3600, ENERGY), "kwh": (3.6e6, ENERGY),
    "mwh": (3.6e9, ENERGY), "btu": (BTU, ENERGY), "kbtu": (1e3 * BTU, ENERGY), "mmbtu": (1e6 * BTU, ENERGY),
    "therm": (1e5 * BTU, ENERGY),
    "w": (1, POWER), "kw": (1e3, POWER), "mw": (1e6, POWER), "va": (1, POWER), "kva": (1e3, POWER),
    "mva": (1e6, POWER), "kvar": (1e3, POWER), "hp": (550 * FT * LBF, POWER), "btuh": (BTU / 3600, POWER),
    "mbh": (1e3 * BTU / 3600, POWER), "tr": (12000 * BTU / 3600, POWER),
    # electrical and thermal
    "a": (1, A), "amp": (1, A), "amps": (1, A), "ka": (1e3, A), "ma": (1e-3, A), "v": (1, VOLT), "kv": (1e3, VOLT),
    "mv": (1e-3, VOLT), "ohm": (1, OHM), "ohms": (1, OHM), "kohm": (1e3, OHM), "mohm": (1e6, OHM),
    "milliohm": (1e-3, OHM), "k": (1, K), "degk": (1, K), "delta_c": (1, K), "delta_f": (5 / 9, K),
    "mbar": (100, PRESSURE), "mvar": (1e6, POWER), "khz": (1e3, (0, 0, -1, 0, 0)), "mcm": (math.pi / 4 * INCH**2 * 1e-3, AREA),
    # dimensionless
    "percent": (0.01, NONE), "ppm": (1e-6, NONE), "deg": (math.pi / 180, NONE), "rad": (1, NONE), "each": (1, NONE),
    "ea": (1, NONE),
}
# Case decides the meaning of these; everything else is matched without case.
CASED = {"mW": (1e-3, POWER), "MW": (1e6, POWER), "mV": (1e-3, VOLT), "MV": (1e6, VOLT), "mA": (1e-3, A),
         "MN": (1e6, FORCE), "mN": (1e-3, FORCE), "MPa": (1e6, PRESSURE), "mPa": (1e-3, PRESSURE),
         "MJ": (1e6, ENERGY), "mJ": (1e-3, ENERGY), "Mg": (1e3, M), "mg": (1e-6, M), "K": (1, K), "kip": (1e3 * LBF, FORCE),
         "mohm": (1e-3, OHM), "Mohm": (1e6, OHM), "mWh": (3.6, ENERGY), "MWh": (3.6e9, ENERGY), "mVA": (1e-3, POWER), "MVA": (1e6, POWER),
         "mvar": (1e-3, POWER), "Mvar": (1e6, POWER), "mL": (1e-6, VOLUME), "ML": (1e3, VOLUME), "MA": (1e6, A),
         "mHz": (1e-3, (0, 0, -1, 0, 0)), "MHz": (1e6, (0, 0, -1, 0, 0))}
AFFINE = {"degf": (5 / 9, 459.67), "degc": (1, 273.15)}
NAMES = {NONE: "", L: "m", M: "kg", T: "s", K: "K", A: "A", AREA: "m^2", VOLUME: "m^3", FORCE: "N", PRESSURE: "Pa",
         ENERGY: "J (or N*m)", POWER: "W", FLOW: "m^3/s", LINE: "N/m", UNIT_WEIGHT: "N/m^3", VOLT: "V", OHM: "ohm"}


def dim_name(dim: Dim) -> str:
    if dim in NAMES:
        return NAMES[dim]
    parts = [f"{base}^{exp:g}" if exp != 1 else base for base, exp in zip(("kg", "m", "s", "K", "A"), dim) if exp]
    return "*".join(parts)


def _combine(a: Dim, b: Dim, sign: int) -> Dim:
    return tuple(x + sign * y for x, y in zip(a, b))  # type: ignore[return-value]


# "mOhm" and "MVAR": the first letter decides, the case of the rest is a matter of style. MG is a million gallons, not a tonne.
FOLDED = {name[0] + name[1:].lower(): unit for name, unit in CASED.items() if len(name) > 2}


def lookup(name: str) -> tuple[float, Dim] | None:
    if name in CASED:
        return CASED[name]
    if not name.islower() and (unit := FOLDED.get(name[0] + name[1:].lower())):
        return unit
    return UNITS.get(name.lower())


def normalise(text: str) -> str:
    """Rewrites unit spellings found in drawings and specifications into expression syntax."""
    for old, new in (("²", "^2"), ("³", "^3"), ("·", "*"), ("×", "*"), ("−", "-"), ("–", "-"), ("Ω", "ohm"),
                     ("µ", "u"), ("μ", "u"), ("°F", "degF"), ("°C", "degC"), ("%", " percent ")):
        text = text.replace(old, new)
    text = re.sub(r"\bper\b", "/", text)
    text = re.sub(r"\bsq\.?\s*(ft|in|m|mm)\b", r"\1^2", text, flags=re.I)
    text = re.sub(r"\bcu\.?\s*(ft|yd|m)\b", r"\1^3", text, flags=re.I)
    text = re.sub(r"\b(ft|in|m|mm|cm|yd)([234])\b", r"\1^\2", text)
    text = re.sub(r"\b(ft|kip|lb|in|k?N|kW|MW)-(ft|lb|kips?|in|m|h|hr)\b", r"\1*\2", text)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return text.strip()


def _to_python(text: str) -> str:
    text = re.sub(r"\bin\b", "inch", normalise(text)).replace("^", "**")
    # "3 ft" and "2 kN" are products; "3e5" and "x1" are not.
    text = re.sub(r"(?<![\w.])(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)(?![eE][+-]?\d)\s*(?=[A-Za-z(])", r"\1*", text)
    # A number with its unit binds as one value, so "6 kip / 2 ft" is 3 kip/ft.
    number = r"(?<![\w.*)])(\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)\*([A-Za-z_]+(?:\*\*-?\d+)?)"
    return re.sub(number, r"(\1*\2)", text)


FUNCS = {"sqrt": 0.5, "cbrt": 1 / 3}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub}


def _eval(node: ast.AST, names: dict[str, Quantity]) -> Quantity:
    if isinstance(node, ast.Expression):
        return _eval(node.body, names)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Quantity(float(node.value), NONE)
    if isinstance(node, ast.Name):
        if node.id in names:
            return names[node.id]
        if node.id == "pi":
            return Quantity(math.pi, NONE)
        if node.id.lower() in AFFINE:
            raise UnitError(f"{node.id} is a scale reading: use delta_F or delta_C for a temperature difference")
        unit = lookup(node.id)
        if unit is None:
            raise UnitError(f"unknown unit or name {node.id!r}")
        return Quantity(float(unit[0]), unit[1])
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _eval(node.operand, names)
        return Quantity(-value.si if isinstance(node.op, ast.USub) else value.si, value.dim)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords:
        value = _eval(node.args[0], names)
        if node.func.id in FUNCS and value.si >= 0:
            power = FUNCS[node.func.id]
            return Quantity(value.si**power, tuple(d * power for d in value.dim))  # type: ignore[arg-type]
        raise UnitError(f"cannot apply {node.func.id}")
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left, names), _eval(node.right, names)
        if type(node.op) in OPS:
            if left.dim != right.dim:
                raise UnitError(f"cannot add or subtract {dim_name(left.dim) or 'a pure number'} and "
                                f"{dim_name(right.dim) or 'a pure number'}")
            return Quantity(OPS[type(node.op)](left.si, right.si), left.dim)
        if isinstance(node.op, ast.Mult):
            return Quantity(left.si * right.si, _combine(left.dim, right.dim, 1))
        if isinstance(node.op, ast.Div):
            if right.si == 0:
                raise UnitError("division by zero")
            return Quantity(left.si / right.si, _combine(left.dim, right.dim, -1))
        if isinstance(node.op, ast.Pow):
            if right.dim != NONE or abs(right.si) > 12:
                raise UnitError("an exponent must be a small pure number")
            try:
                value = left.si**right.si
            except (OverflowError, ZeroDivisionError) as exc:
                raise UnitError(str(exc)) from None
            if isinstance(value, complex):
                raise UnitError("fractional power of a negative number")
            return Quantity(value, tuple(d * right.si for d in left.dim))  # type: ignore[arg-type]
    raise UnitError("only numbers, units, + - * / ^, sqrt() and parentheses are allowed")


def evaluate(text: str, names: dict[str, Quantity] | None = None) -> Quantity:
    """Evaluates an expression such as `120 pcf * 3 ft + 0.4 ksf`; `names` are variables and hide units of the same name."""
    if len(text) > 2000:
        raise UnitError("expression is too long")
    try:
        tree = ast.parse(_to_python(text), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise UnitError(f"cannot read {text!r} as a quantity") from None
    try:
        result = _eval(tree, names or {})
    except (OverflowError, RecursionError):
        raise UnitError("result is out of range") from None
    if not math.isfinite(result.si):
        raise UnitError("result is out of range")
    return result


def convert(text: str, unit: str) -> float:
    """Returns the magnitude of `text` in `unit`, or raises UnitError when the dimensions differ."""
    source, target = evaluate(text), evaluate(unit)
    if source.dim != target.dim:
        raise UnitError(f"{text.strip()} is {dim_name(source.dim) or 'a pure number'}, not "
                        f"{dim_name(target.dim) or 'a pure number'} ({unit})")
    return source.si / target.si


def parse_unit(text: str) -> Quantity | None:
    """Reads a bare unit cell such as `kip/in`; None when it is prose or empty."""
    text = text.strip().strip("()[]")
    if not text or text in {"-", "--", "n/a", "N/A"}:
        return None
    if re.fullmatch(r"°?(deg)?\s?[FC]", text):
        return Quantity(1.0 if text[-1] == "C" else 5 / 9, K)
    try:
        return evaluate(text)
    except UnitError:
        return None


class Step(NamedTuple):
    line: int
    text: str
    ok: bool
    message: str


ASSIGN = re.compile(r"^\s*([A-Za-z_]\w*)\s*=(?!=)\s*(.+?)\s*(?:->\s*([^=]+?)\s*(?:=\s*([-+0-9.,eE]+)\s*)?)?$")
CHECK = re.compile(r"^\s*check\s+(.+?)\s*(<=|>=|<|>)\s*(.+?)\s*$")


def holds(left: float, sign: str, right: float) -> bool:
    """Compares two results; values that differ only by rounding in the conversion count as equal."""
    if math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-12):
        return "=" in sign
    return left < right if sign[0] == "<" else left > right


def run_sheet(text: str, tolerance: float = 0.005) -> list[Step]:
    """Re-computes a calculation sheet.

    `name = expression -> unit = claimed` evaluates with units and compares the result with the claimed number.
    `check left <= right` tests a limit. Everything after `#` is a comment.
    """
    names: dict[str, Quantity] = {}
    failed: set[str] = set()  # Without this, a name that failed would be read as the unit of the same name.
    steps = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            match = CHECK.match(line)
            read = f"{match[1]} {match[3]}" if match else line.split("=", 1)[-1]
            if used := failed & set(re.findall(r"[A-Za-z_]\w*", read)):
                raise UnitError(f"{', '.join(sorted(used))} could not be computed above")
            if match:
                left, right = evaluate(match[1], names), evaluate(match[3], names)
                if left.dim != right.dim:
                    raise UnitError(f"cannot compare {dim_name(left.dim) or 'a pure number'} with "
                                    f"{dim_name(right.dim) or 'a pure number'}")
                ok = holds(left.si, match[2], right.si)
                ratio = f", ratio {left.si / right.si:.3f}" if right.si else ""
                steps.append(Step(number, line, ok, f"{'holds' if ok else 'FAILS'}{ratio}"))
                continue
            match = ASSIGN.match(line)
            if not match:
                raise UnitError("not an assignment or a check")
            name, expression, unit, claimed = match.groups()
            result = evaluate(expression, names)
            message = str(result)
            ok = True
            if unit:
                target = evaluate(unit)
                if target.dim != result.dim:
                    raise UnitError(f"the result is {dim_name(result.dim) or 'a pure number'}, not {unit}")
                number_in_unit = result.si / target.si
                message = f"{number_in_unit:.6g} {unit}"
                if claimed:
                    stated = float(claimed.replace(",", ""))
                    ok = abs(number_in_unit - stated) <= tolerance * max(abs(stated), abs(number_in_unit), 1e-12)
                    if not ok:
                        message = f"computes to {number_in_unit:.6g} {unit}, the sheet says {stated:g}"
            names[name] = result
            failed.discard(name)
            steps.append(Step(number, line, ok, message))
        except (UnitError, ValueError) as exc:
            if match := ASSIGN.match(line):
                failed.add(match[1])
                names.pop(match[1], None)
            steps.append(Step(number, line, False, str(exc)))
    return steps
