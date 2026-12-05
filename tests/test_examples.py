"""Smoke tests for the example notebooks (offline: they are checked, not run).

Running them needs the network and the `examples` dependency group:
uv run --group examples jupyter nbconvert --to notebook --execute --inplace examples/*.ipynb
"""

import json
import re
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).parent.parent / "examples"
NOTEBOOKS = sorted(EXAMPLES.glob("*.ipynb"))


def code_cells(nb: dict) -> list[str]:
    return ["".join(c["source"]) for c in nb["cells"] if c["cell_type"] == "code"]


def test_examples_exist():
    assert NOTEBOOKS


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_code_compiles(path):
    nb = json.loads(path.read_text())
    for k, source in enumerate(code_cells(nb)):
        # IPython magics (%time ..., !cmd) are not Python: drop the magic, keep the statement.
        lines = [
            line.split(None, 1)[1] if line.startswith("%time ") else
            "pass" if line.startswith(("%", "!")) else line
            for line in source.splitlines()
        ]
        compile("\n".join(lines), f"{path.name}[cell {k}]", "exec")


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_saved_outputs_have_no_errors(path):
    nb = json.loads(path.read_text())
    errors = [o for c in nb["cells"] if c["cell_type"] == "code"
              for o in c.get("outputs", []) if o.get("output_type") == "error"]
    assert not errors, errors[0].get("ename") if errors else None


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_uses_only_public_api(path):
    nb = json.loads(path.read_text())
    # pdrinex._core, pdrinex._pure, ... (dunders such as __version__ are fine)
    assert not re.search(r"pdrinex\._[a-z]", "\n".join(code_cells(nb)))
