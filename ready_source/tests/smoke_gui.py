"""Run the same isolated integration checks available in the portable EXE."""

import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            str(root / "app.py"),
            "--language",
            "zh",
            "--self-test",
            str(root / "tmp" / "gui_smoke_v11.json"),
        ],
        cwd=root,
        timeout=60,
        check=False,
    )
    raise SystemExit(result.returncode)
