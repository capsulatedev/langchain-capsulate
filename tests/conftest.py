from __future__ import annotations

import sys
from pathlib import Path

# tests/fake_api.py is imported by name from the unit tests.
sys.path.insert(0, str(Path(__file__).parent))
