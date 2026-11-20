"""Static forecast contracts shared by Python callers, the API and the UI."""
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import partial
from math import isfinite

import numpy as np
import pandas as pd

Predict = Callable[[pd.DataFrame], pd.DataFrame]
Fit = Callable[[pd.DataFrame, dict], Predict]


def adapt(function, **fixed) -> Fit:
    """Adapt an existing combined fit/predict function without changing its maths."""
    def fit(training, options):
        return partial(function, training, **fixed, **options)
    return fit


@dataclass(frozen=True)
class NumberParameter:
    label: str
    default: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class Candidate:
    label: str
    fit: Fit
    default_enabled: bool = False
    description: str = ""
    parameters: dict[str, NumberParameter] = field(default_factory=dict)
    direct_quantiles: bool = False
    ineligible_reason: Callable[[pd.DataFrame], str | None] = lambda training: None

    def options(self, supplied):
        if not isinstance(supplied, dict) or supplied.keys() - self.parameters.keys():
            raise ValueError(f"Unknown parameters for {self.label}.")
        values = {}
        for key, spec in self.parameters.items():
            value = supplied.get(key, spec.default)
            if type(value) not in (int, float) or not isfinite(value) or not spec.minimum <= value <= spec.maximum:
                raise ValueError(f"{spec.label} must be between {spec.minimum} and {spec.maximum}.")
            values[key] = value
        return values

    def describe(self, identifier, training=None):
        reason = self.ineligible_reason(training) if training is not None else None
        return dict(id=identifier, label=self.label, description=self.description,
                    default_enabled=self.default_enabled, direct_quantiles=self.direct_quantiles,
                    parameters={key: asdict(spec) for key, spec in self.parameters.items()},
                    eligible=None if training is None else reason is None, reason=reason)

    def forecast(self, training, calendar, supplied):
        reason = self.ineligible_reason(training)
        if reason:
            raise ValueError(f"{self.label}: {reason}")
        predict = self.fit(training, self.options(supplied))
        keys = ["location_id", "bucket_start"]
        output = predict(calendar[keys].copy())
        expected = pd.MultiIndex.from_frame(calendar[keys]).sort_values()
        actual = pd.MultiIndex.from_frame(output[keys]).sort_values()
        if not actual.is_unique or not actual.equals(expected):
            raise ValueError(f"{self.label} must return every requested bucket exactly once.")
        columns = ["prediction", "prediction_q80", "prediction_q90"] if self.direct_quantiles else ["prediction"]
        values = output[columns].to_numpy(dtype=float)
        if not np.isfinite(values).all() or (values < 0).any() or (np.diff(values, axis=1) < 0).any():
            raise ValueError(f"{self.label} returned invalid demand or crossing quantiles.")
        result = output[keys].copy()
        result[columns] = values
        return result

    def __call__(self, training, calendar):
        """Compatibility for callers using MODELS[id](training, calendar)."""
        return self.forecast(training, calendar, {})[["location_id", "bucket_start", "prediction"]]
