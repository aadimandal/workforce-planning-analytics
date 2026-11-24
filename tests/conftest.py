"""Give each pytest process its own local planner database, including during collection."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory


_planner_state = TemporaryDirectory(prefix="workforce-ai-pytest-")
os.environ["WORKFORCE_AI_DB"] = str(Path(_planner_state.name) / "workforce.sqlite")
