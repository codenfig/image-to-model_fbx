"""Run every test in its own process: python tests/run_all.py (needs `pip install bpy pillow`)."""
import os
import subprocess
import sys
from pathlib import Path

folder = Path(__file__).parent
bad = []
for test in sorted([*folder.glob("test_*.py"), folder / "blender_smoke.py"]):
    done = subprocess.run([sys.executable, str(test)], capture_output=True, text=True, timeout=600,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    # Blender 4.2's Python module can crash while Python shuts down after any GLB import,
    # with or without this add-on. Every Blender test prints PASSED as its very last act.
    lines = done.stdout.strip().splitlines()
    passed = done.returncode == 0 or done.returncode == -11 and bool(lines) and lines[-1].endswith("PASSED")
    print("ok  " if passed else "FAIL", test.name, flush=True)
    if not passed:
        bad.append(test.name)
        print((done.stdout + done.stderr)[-3000:])
print(f"{len(bad)} failed" if bad else "All tests passed")
raise SystemExit(bool(bad))
