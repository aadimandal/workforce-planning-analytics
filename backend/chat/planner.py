"""Chat access to the same planning service and immutable runs as the dashboard."""
from __future__ import annotations

from copy import copy, deepcopy
from functools import cached_property, partial
from uuid import uuid4

import pandas as pd

from backend.planning_runs import BasicPlanning, RunStore, effective_settings, fingerprint


class Planner:
    """Dataset description and an owner-bound planning operation."""

    def __init__(self, demand: pd.DataFrame, config: dict, label: str, *, resolve=None, settings=None):
        self.demand = demand.copy()
        self.demand["bucket_start"] = pd.to_datetime(self.demand["bucket_start"])
        self.config = deepcopy(config)
        self.label = label
        self.history_end = self.demand["bucket_start"].max().normalize()
        self.plan_start = self.history_end + pd.Timedelta(days=1)
        self.locations = sorted(map(str, self.demand["location_id"].unique()))
        self.roles = [str(r["role_id"]) for r in self.config.get("roles", [])]
        self.settings = effective_settings(config, settings)
        self.resolve = resolve
        self.local_runs = {}
        if self.resolve is None:
            service = BasicPlanning(RunStore())
            self.local_execute = partial(service.execute, uuid4().hex, self.demand, self.config, self.settings)

    @cached_property
    def dataset_fingerprint(self):
        return fingerprint(self.demand)

    def with_parent(self, run_id):
        if run_id is None:
            return self
        view = copy(self)
        if self.resolve is not None:
            view.resolve = partial(self.resolve, run_id=run_id)
        else:
            view.local_execute = partial(self.local_execute, parent=run_id)
        return view

    def plan(self, start, days, confidence=None, location=None, demand_change_pct=None, units_per_worker=None,
             role=None, role_cap=None):
        args = dict(start=start, days=days, confidence=confidence, location=location, role=role,
                    demand_change_pct=demand_change_pct, units_per_worker=units_per_worker, role_cap=role_cap)
        if self.resolve is not None:
            return self.resolve(**args)
        run = self.local_execute(**args)
        result = run.chat_result()
        self.local_runs[result["run_id"]] = run
        return result
