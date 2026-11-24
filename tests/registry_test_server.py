"""Isolated Playwright server. Production imports backend.main directly."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory


_browser_state = TemporaryDirectory(prefix="workforce-ai-playwright-")
os.environ["WORKFORCE_AI_DB"] = str(Path(_browser_state.name) / "workforce.sqlite")

from backend.main import app
from forecast_candidates import MODELS
from forecast_registry import Candidate, NumberParameter


def fit_constant(training, options):
    return lambda calendar: calendar.assign(prediction=options["level"])


MODELS["test_constant"] = Candidate("Synthetic constant", fit_constant,
    parameters={"level": NumberParameter("Synthetic demand level", 2, 0, 100)})
