import math

import pytest

from plumbwright.toolkit import units


@pytest.mark.parametrize(("text", "unit", "value"), [
    ("120 pcf * 3 ft", "psf", 360), ("150 kPa", "psf", 3132.815), ("3.5 ksf", "kPa", 167.58), ("5 kip-ft", "kN*m", 6.7791),
    ("420 gpm", "L/s", 26.498), ("6 kip/2 ft", "kip/ft", 3), ("1,200 mm", "ft", 3.93701), ("12.5 ft² * 4 ksf", "kip", 50),
    ("2198 kg/m^3", "lbm/ft^3", 137.217), ("sqrt(16 ft^2)", "in", 48), ("1 tr", "kW", 3.51685), ("480 V * 10 A", "kW", 4.8),
    ("250 kcmil", "mm^2", 126.677), ("5 percent * 200 psi", "psi", 10), ("1 MW", "kW", 1000), ("1 mW", "W", 0.001),
])
def test_conversions(text, unit, value):
    assert units.convert(text, unit) == pytest.approx(value, rel=1e-4)


@pytest.mark.parametrize("text", ["3 ft + 2 psf", "__import__('os')", "9^9^9", "5 degF", "3 furlongs", "1/0", "(-4 ft)^0.5", "a.b", "[1]", "", "1" * 3000])
def test_what_is_not_a_quantity_is_refused(text):
    with pytest.raises(units.UnitError):
        units.evaluate(text)


def test_wrong_dimension_names_both_sides():
    with pytest.raises(units.UnitError, match="not N"):
        units.convert("3 psf", "lb")


def test_force_and_mass_pounds_differ():
    assert units.evaluate("1 lb").dim != units.evaluate("1 lbm").dim


def test_sheet_finds_wrong_number_wrong_dimension_and_failed_limit():
    steps = units.run_sheet("w = 120 plf  # load\nL = 20 ft\nM = w*L^2/8 -> kip*ft = 6.0\nS = 12 in^3\nfb = M/S -> ksi = 6.5\n"
                            "check fb <= 21.6 ksi\ncheck fb <= 5 ksi\nx = M + L\nnonsense here")
    assert [s.ok for s in steps] == [True, True, True, True, False, True, False, False, False]
    assert "computes to 6 ksi" in steps[4].message


def test_variables_hide_units_only_by_name():
    steps = units.run_sheet("A = 2 ft^2\nF = 3 kip\np = F/A -> ksf = 1.5")
    assert all(s.ok for s in steps)


def test_a_line_that_fails_does_not_define_its_name():
    steps = units.run_sheet("a = 1 ft + 1 s\nb = a * 2")
    assert not steps[1].ok


def test_every_unit_is_finite_and_positive():
    for table in (units.UNITS, units.CASED):
        for name, (factor, dim) in table.items():
            assert factor > 0 and math.isfinite(factor) and len(dim) == 5, name
