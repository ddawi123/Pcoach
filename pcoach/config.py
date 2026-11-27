"""Settings, read from environment variables (a local .env file is loaded if present)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # dotenv is optional
    pass

ROOT = Path(__file__).resolve().parent.parent


def _clean(value: str) -> str:
    return value.split("#")[0].strip()


def gemini_api_key() -> str:
    return _clean(os.environ.get("GEMINI_API_KEY", ""))


def gemini_model() -> str:
    return _clean(os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))


def math_mode() -> str:
    """tools: the coach must call calculators. model: the coach does the math itself (experiment)."""
    return _clean(os.environ.get("PCOACH_MATH_MODE", "tools"))


def memory_mode() -> str:
    """summary: short leak profile. raw: last 10 hands. none: no memory (experiment)."""
    return _clean(os.environ.get("PCOACH_MEMORY_MODE", "summary"))


def disabled_tools() -> tuple:
    """Tools switched off on purpose, e.g. PCOACH_DISABLE_TOOLS=equity (used to test a tool failure)."""
    raw = _clean(os.environ.get("PCOACH_DISABLE_TOOLS", ""))
    return tuple(t.strip() for t in raw.split(",") if t.strip())


def data_dir() -> Path:
    path = Path(os.environ.get("PCOACH_DATA_DIR", ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def trace_dir() -> Path:
    path = Path(os.environ.get("PCOACH_TRACE_DIR", ROOT / "traces"))
    path.mkdir(parents=True, exist_ok=True)
    return path
