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
        compile(strip_magics(source), f"{path.name}[cell {k}]", "exec")


def strip_magics(source: str) -> str:
    """IPython magics (%time ..., %pip ..., !cmd) are not Python: keep %time's statement,
    replace the others by ``pass`` at the same indentation."""
    out = []
    continued = False  # inside a magic continued with a trailing backslash
    for line in source.splitlines():
        body = line.lstrip()
        indent = line[: len(line) - len(body)]
        if continued:
            continued = line.rstrip().endswith("\\")
            continue
        if body.startswith("%time "):
            line = indent + body.split(None, 1)[1]
        elif body.startswith(("%", "!")):
            continued = line.rstrip().endswith("\\")
            line = indent + "pass"
        out.append(line)
    return "\n".join(out)


def test_strip_magics():
    src = "%time x = f()\ntry:\n    import a\nexcept ImportError:\n    %pip install a\n!ls"
    assert strip_magics(src) == (
        "x = f()\ntry:\n    import a\nexcept ImportError:\n    pass\npass")
    continued = "if x:\n    %pip install a \\\n        b \\\n        c\ny = 1"
    assert strip_magics(continued) == "if x:\n    pass\ny = 1"


@pytest.mark.parametrize("path", NOTEBOOKS, ids=lambda p: p.name)
def test_notebook_opens_in_colab_and_installs_from_this_repo(path):
    nb = json.loads(path.read_text())
    homepage = "https://github.com/mauriciodev/pdrinex"
    intro = "".join(nb["cells"][0]["source"])
    colab = f"https://colab.research.google.com/github/mauriciodev/pdrinex/blob/main/examples/{path.name}"
    assert f"]({colab})" in intro and "colab-badge.svg" in intro
    code = "\n".join(code_cells(nb))
    assert f'%pip install "pdrinex @ git+{homepage}"' in code
    assert f'"pdrinex-compiled @ git+{homepage}#subdirectory=compiled"' in code  # the C++ core
    assert homepage in (Path(__file__).parent.parent / "pyproject.toml").read_text()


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
