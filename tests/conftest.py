import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_folders(tmp_path, monkeypatch):
    """Every test gets its own empty memory file and trace folder, and default settings."""
    monkeypatch.setenv("PCOACH_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PCOACH_TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("PCOACH_MATH_MODE", "tools")
    monkeypatch.setenv("PCOACH_MEMORY_MODE", "summary")
    monkeypatch.delenv("PCOACH_DISABLE_TOOLS", raising=False)
