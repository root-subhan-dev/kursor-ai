"""Console-free desktop launcher for KursorAI."""

from __future__ import annotations

import faulthandler
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

_CRASH_LOG = ROOT / "logs" / "kursor_crash.log"
_CRASH_LOG.parent.mkdir(parents=True, exist_ok=True)
_crash_fh = _CRASH_LOG.open("a", encoding="utf-8")
faulthandler.enable(_crash_fh)

from cursor_skin import restore_system_cursors
from main import main

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        restore_system_cursors()
