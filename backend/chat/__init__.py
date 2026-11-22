"""Plain-language chat with the staffing planner."""
import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parents[2] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from .router import build_router  # noqa: E402

__all__ = ["build_router"]
