import subprocess
import sys
from pathlib import Path

import demo


def test_demo_needs_only_the_standard_library():
    run = subprocess.run([sys.executable, "-S", "demo.py"], cwd=Path(demo.__file__).parent, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "0.386 -> 1.000" in run.stdout and run.stdout.count("FOUND") == 7
