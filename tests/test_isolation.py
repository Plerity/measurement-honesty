"""The package must import only the standard library."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import measurement_honesty

SCRIPT = (
    "import json, sys; before = set(sys.modules); "
    "import measurement_honesty, measurement_honesty.cli; "
    "new = sorted({n.split('.')[0] for n in set(sys.modules) - before}); "
    "print(json.dumps({'new': new, 'stdlib': sorted(sys.stdlib_module_names)}))"
)


def test_importing_the_package_loads_no_third_party_module():
    package_parent = str(Path(measurement_honesty.__file__).resolve().parents[1])
    env = dict(os.environ)
    env["PYTHONPATH"] = package_parent
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, env=env, check=True)
    data = json.loads(result.stdout)
    stdlib = set(data["stdlib"])
    foreign = [name for name in data["new"] if name not in stdlib and name != "measurement_honesty"]
    assert foreign == []
    assert "measurement_honesty" in data["new"]


def test_pyproject_declares_no_runtime_dependencies():
    text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    assert "dependencies = []" in text
