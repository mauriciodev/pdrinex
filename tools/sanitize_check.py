"""Exercise a sanitizer-built _core on fixtures, full files, and ~400 truncation points per
fixture. Any memory error or undefined behavior aborts with a sanitizer report.

Usage (see docs/development.md, "Memory safety checks"):
    python tools/sanitize_check.py <path to sanitizer-built _core*.so> <repo root>
"""
import importlib.util
import sys
import tempfile
from pathlib import Path

so, repo = Path(sys.argv[1]), Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("_core", so)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)

files = [f for f in sorted((repo / "tests/data").iterdir()) + sorted((repo / "test_data").iterdir())
         if f.suffix.lower() != ".sp3" and not f.suffix.endswith("d")]
ok = err = 0
for f in files:
    core.read_rinex(str(f))
    ok += 1

with tempfile.TemporaryDirectory() as tmp:
    for f in sorted((repo / "tests/data").iterdir()):
        data = f.read_bytes()
        step = max(1, len(data) // 400)
        for cut in range(0, len(data), step):  # truncate anywhere, incl. mid-line
            p = Path(tmp) / "t"
            p.write_bytes(data[:cut])
            try:
                core.read_rinex(str(p))
                ok += 1
            except RuntimeError:
                err += 1
print(f"clean: {ok} parsed, {err} rejected with RuntimeError, no sanitizer reports")
