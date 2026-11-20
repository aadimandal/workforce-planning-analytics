"""Isolated Playwright server. Production imports backend.main directly."""
from backend.main import app
from forecast_candidates import MODELS
from forecast_registry import Candidate, NumberParameter


def fit_constant(training, options):
    return lambda calendar: calendar.assign(prediction=options["level"])


MODELS["test_constant"] = Candidate("Synthetic constant", fit_constant,
    parameters={"level": NumberParameter("Synthetic demand level", 2, 0, 100)})
