# /// script
# requires-python = ">=3.10"
# dependencies = ["click", "loguru", "pytest"]
# ///
"""Run the whole test suite: pytest (build scripts, generated pages), then node --test (site/js).

No package.json and no node_modules: the JavaScript tests use node's built-in test
runner, and uv installs pytest into this script's own environment, so a fresh clone
runs everything with `uv run tests/run.py` and no setup step. It is the one command
.githooks/pre-push calls.

Written by Claude Code (Opus 5.5).
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    # In this interpreter, not a subprocess: click and loguru (imported by
    # build_site.py) only exist in the environment uv built for this script.
    # -p no:cacheprovider: no .pytest_cache left in the repository.
    status = pytest.main([str(ROOT / "tests"), "-q", "-p", "no:cacheprovider"])
    if shutil.which("node") is None:
        print("run.py: node not found, the JavaScript tests did not run", file=sys.stderr)
        return 1
    js = sorted(str(p) for p in (ROOT / "tests").glob("*.test.mjs"))
    status = status or subprocess.run(["node", "--test", *js], cwd=ROOT).returncode
    return int(status)


if __name__ == "__main__":
    sys.exit(main())
