"""Make the scripts importable: build_site.py imports verify_quotes as a sibling module.

Written by Claude Code (Opus 5.5).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
