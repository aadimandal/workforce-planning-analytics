"""Independent invalid-result mutations and transactional approval recounts."""
from copy import deepcopy
from dataclasses import replace
import json
from io import BytesIO

from fastapi.testclient import TestClient
import pandas as pd
import pytest
from openpyxl import Workbook, load_workbook

from backend.decision_verification import DecisionMismatch, verify_named_result
from backend.main import adaptive, app, workforce
from backend.planning_runs import BasicPlanning, PLAN_TABLES, RunStore, dumps, frame, records, run_manifest, summarize
from backend.role_verification import role_input_context, verify_role_plan, verify_saved_role
from backend.verification_receipts import bind_receipt, evidence_fingerprint, require_bound_receipt, role_context
from examples.edelman_breakthrough_external_verification import named_fixture
from planning_engine.rolling import replan
from planning_engine.named import NamedRoster, ProtectedShift, solve_named
from staffing_optimizer import ShiftConstraints
from planning_engine.workflow import make_plan
from test_adaptive_api import checked, result as complete_job
from test_release_operational_safety import protected_state
from test_workforce_management import source_run, upload_roster, upload_time, submit


def role_case(*, rate=20, days=1, budget=None, policy=None):
    configuration = {"bucket_minutes": 60, "operating_hours": {str(day): "08:00-09:00" for day in range(7)},
        "roles": [{"role_id": "desk", "hourly_cost": rate, "maximum_headcount": 2}],
        "coverage_rules": [{"role_id": "desk", "type": "static", "minimum_headcount": 1}],
        "fixed_coverage_windows": [], "shift_constraints": {"minimum_hours": 1, "maximum_hours": 1,
            "start_increment_minutes": 60, "pre_shift_buffer_minutes": 0, "post_shift_buffer_minutes": 0}}
    forecast = pd.DataFrame([{"location_id": "synthetic", "bucket_start": pd.Timestamp("2026-02-02T08:00") + pd.Timedelta(days=day),
                              "prediction": 1.0} for day in range(days)])
    scope = {"start": "2026-02-02", "end": (pd.Timestamp("2026-02-02") + pd.Timedelta(days=days-1)).date().isoformat(),
             "days": days, "location": None, "role": None}
    plan, _ = make_plan(forecast, configuration, include_workbook=False, budget_cents=budget,
                         require_full_coverage=policy == "require_full_coverage" if policy else None)
    return plan, forecast, configuration, scope


def legacy_role_context_fixture():
    return {"planning_input": {"id": "reviewed", "version": 1}, "dataset_id": "dataset", "dataset_revision": 3,
            "dataset_fingerprint": "source", "configuration": {"roles": [{"role_id": "desk", "hourly_cost": 20}]},
            "scope": {"location": "site_a", "days": 1}, "assumptions": {"confidence": "Typical"}}


@pytest.mark.parametrize("declared", (False, True))
def test_full_input_location_declaration_preserves_the_exact_legacy_context_hash(declared):
    manifest = legacy_role_context_fixture()
    if declared:
        manifest["input_locations"] = ["site_a", "site_b"]
    # Captured from the prior pure helper before declarations were introduced.
    assert evidence_fingerprint(role_context(manifest, ["site_a", "site_b"])) == (
        "0abb2e02b95fd24b44a85e4755ad0795b18ea682689778e5a0ca3cb6b1dc636f")


@pytest.mark.parametrize("declaration", (None, "site_a", [], ["site_a"], ["site_b", "site_a"],
    ["site_a", "site_a", "site_b"], ["site_a", "unapproved"], [["site_a"], "site_b"]))
def test_input_location_declarations_cannot_replace_the_authoritative_domain(declaration):
    manifest = {**legacy_role_context_fixture(), "input_locations": declaration}
    with pytest.raises(ValueError, match="input locations"):
        role_context(manifest, ["site_a", "site_b"])


def test_datasetless_chat_keeps_verified_numbers_but_cannot_promote_an_exploratory_source():
    from backend.chat.planner import Planner
    from backend.chat.tools import run_tool

    _, _, configuration, _ = role_case()
    observed = pd.DataFrame([{"location_id": site, "bucket_start": stamp, "demand_units": 1}
        for site in ("site_a", "site_b") for stamp in pd.date_range("2025-12-29T08:00", periods=35, freq="D")])
    planner = Planner(observed, configuration, "fictional local sample", settings={"models": ["seasonal_median"], "forecast_days": 1})
    reply, _, download = run_tool(planner, "labor_cost", {"when": "tomorrow"})
    run = planner.local_runs[reply["run_id"]]
    result = run.result()
    receipt = result["decision_verification"]
    assert result["estimated_labor_cost"] == 40 and result["paid_hours"] == 2 and download
    assert result["run"]["input_locations"] == ["site_a", "site_b"]
    assert receipt["outcome"] == "unverified_input_context" and receipt["eligible_for_approval"] is False
    require_bound_receipt(receipt, "role_capacity", result,
                          role_context(run.manifest, ["site_a", "site_b"]))
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces"))["id"]
        adaptive.runs.publish(replace(run, owner=workspace))
        route = f"/api/workspaces/{workspace}/adaptive/runs/{run.id}/approval"
        assert client.get(route).json()["eligible"] is False
        assert client.get(f"/api/runs/{run.id}").json()["estimated_labor_cost"] == 40
        before = protected_state()
        assert client.post(route, json={"protected_through": None}).status_code == 422
        assert client.post(f"/api/workspaces/{workspace}/workforce/schedules", json={"source_run_id": run.id,
            "roster_id": "a" * 32, "availability_id": "b" * 32}).status_code == 422
        assert protected_state() == before


@pytest.mark.parametrize("fault", (None, "value", "extra_column", "duplicate_column"))
def test_recovered_shortage_columns_recount_by_name_without_accepting_changed_evidence(fault):
    plan, forecast, config, scope = role_case()
    plan["continuity_shortage"] = 0
    plan["shortages"] = plan["shortages"].reindex(columns=sorted(plan["shortages"].columns))
    if fault == "value":
        plan["shortages"].loc[0, "uncovered_worker_slots"] += 1
    elif fault == "extra_column":
        plan["shortages"]["unexpected"] = 0
    elif fault == "duplicate_column":
        plan["shortages"] = pd.concat([plan["shortages"], plan["shortages"][["uncovered_worker_slots"]]], axis=1)
    if fault:
        with pytest.raises(DecisionMismatch, match="Summary or interval shortages"):
            verify_role_plan(plan, forecast, config, scope, ["synthetic"])
    else:
        assert verify_role_plan(plan, forecast, config, scope, ["synthetic"])["eligible_for_approval"]


@pytest.mark.parametrize("fault", (None, "eligible_role", "coverage_until"))
def test_recovered_fixed_coverage_restores_typed_coordinates_and_rejects_changed_evidence(fault):
    _, forecast, config, scope = role_case()
    config["fixed_coverage_windows"] = [{"name": "Synthetic floor", "start": "08:00", "end": "09:00",
                                         "minimum_headcount": 1, "eligible_roles": ["desk"], "weekdays": [0]}]
    plan, _ = make_plan(forecast, config, include_workbook=False)
    recovered = json.loads(dumps({name: records(plan[name]) for name in PLAN_TABLES}))
    plan = {**plan, **{name: frame(recovered[name]) if recovered[name] else plan[name].copy() for name in PLAN_TABLES}}
    assert plan["fixed_coverage"].iloc[0].eligible_roles == ("desk",)
    assert isinstance(plan["fixed_coverage"].iloc[0].coverage_until, pd.Timestamp)
    if fault == "eligible_role":
        plan["fixed_coverage"].at[0, "eligible_roles"] = ("unapproved",)
    elif fault == "coverage_until":
        plan["fixed_coverage"].at[0, "coverage_until"] += pd.Timedelta(hours=1)
    if fault:
        with pytest.raises(DecisionMismatch):
            verify_role_plan(plan, forecast, config, scope, ["synthetic"])
    else:
        assert verify_role_plan(plan, forecast, config, scope, ["synthetic"])["eligible_for_approval"]


def saved_role(plan, forecast, config, scope, *, kind="basic", policy=None, parent=None):
    manifest = run_manifest("b" * 32, kind, "synthetic-data", config, scope, {}, {}, dataset_id="synthetic", revision=1)
    manifest["planning_input"] = {"id": "synthetic-input", "version": 1}
    if policy:
        manifest["adaptive"] = policy
    if plan.get("budget"):
        manifest["budget"] = plan["budget"]
    summary = summarize(plan, forecast)
    result = {"run_id": manifest["id"], "run": manifest, "scope": scope, "config": config,
              "status": plan["status"], "summary": summary, **summary,
              "forecast": records(forecast), **{name: records(plan[name]) for name in PLAN_TABLES}}
    if plan.get("budget"):
        result["budget"] = plan["budget"]
    metrics = verify_role_plan(plan, forecast, config, scope, ["synthetic"], policy=policy, parent=parent)
    receipt = bind_receipt("role_capacity", result, role_input_context(manifest, config, ["synthetic"], parent), metrics)
    result["decision_verification"] = manifest["decision_verification"] = receipt
    return json.loads(dumps(result))


@pytest.mark.parametrize("fault", ("wage_total", "missing_coverage", "wrong_role", "wrong_date", "duplicate_assignment",
                                  "rate", "paid_minutes", "fake_coverage", "solver_timeout", "hidden_budget", "unexpected_budget"))
def test_anonymous_invalid_results_rejected_by_assignment_recount(fault):
    plan, forecast, config, scope = role_case(budget=2000, policy="require_full_coverage")
    original = deepcopy(plan)
    mutated = deepcopy(plan)
    policy = {"locations": ["synthetic"], "coverage_policy": "require_full_coverage", "budget_cents": 2000}
    if fault == "wage_total":
        mutated["estimated_labor_cost"] += .01
    elif fault == "missing_coverage":
        mutated["shifts"] = mutated["shifts"].iloc[:0]
    elif fault == "wrong_role":
        mutated["shifts"]["role_id"] = "unapproved"
    elif fault == "wrong_date":
        for name in ("coverage_start", "coverage_end", "shift_start", "shift_end"):
            mutated["shifts"][name] += pd.Timedelta(days=1)
    elif fault == "duplicate_assignment":
        mutated["shifts"] = pd.concat([mutated["shifts"], mutated["shifts"]], ignore_index=True)
    elif fault == "rate":
        mutated["shifts"]["hourly_cost"] = 0
    elif fault == "paid_minutes":
        mutated["shifts"]["paid_hours"] += 1 / 60
    elif fault == "fake_coverage":
        mutated["coverage"]["scheduled_headcount"] = 2
    elif fault == "solver_timeout":
        mutated["solver_status"] = "solver_limit"
    elif fault == "hidden_budget":
        policy["budget_cents"] = 1999
        mutated["budget"]["limit_cents"] = 1999
    else:
        policy["budget_cents"] = None
        policy["coverage_policy"] = "allow_shortages"
    with pytest.raises(DecisionMismatch):
        verify_role_plan(mutated, forecast, config, scope, ["synthetic"], policy=policy)
    # The verifier must not repair the source tables silently.
    for name in PLAN_TABLES:
        assert original[name].equals(plan[name])


@pytest.mark.parametrize("fault", (None, "protected_rate", "protected_headcount", "protected_shift", "missing_protected"))
def test_parented_anonymous_recount_preserves_exact_historical_wages(fault):
    prior, forecast, old_config, scope = role_case(days=2)
    parent = saved_role(prior, forecast, old_config, scope)
    config = deepcopy(old_config)
    config["roles"][0]["hourly_cost"] = 25
    plan, _ = replan(parent, forecast, config, start=scope["start"], days=2, protected_days=1,
                      budget_cents=4500, require_full_coverage=True)
    policy = {"locations": ["synthetic"], "budget_cents": 4500, "coverage_policy": "require_full_coverage",
              "protected_days": 1, "protected_through": "2026-02-02"}
    if fault == "protected_rate":
        plan["shifts"].loc[0, "hourly_cost"] = 25
    elif fault == "protected_headcount":
        plan["shifts"].loc[0, "headcount"] = 2
    elif fault == "protected_shift":
        plan["shifts"].loc[0, "shift_start"] -= pd.Timedelta(minutes=1)
    elif fault == "missing_protected":
        plan["shifts"] = plan["shifts"].iloc[1:]
    if fault:
        with pytest.raises(DecisionMismatch):
            verify_role_plan(plan, forecast, config, scope, ["synthetic"], policy=policy, parent=parent)
    else:
        checked = verify_role_plan(plan, forecast, config, scope, ["synthetic"], policy=policy, parent=parent)
        assert checked["verified_protected"] == 1
        assert checked["committed_wage_cent_minutes"] == 20 * 6000
        assert checked["total_wage_cent_minutes"] == 45 * 6000


@pytest.mark.parametrize("fault", ("employee", "duplicate", "date", "cancellation_pay", "display_total", "solver_incumbent", "hidden_budget",
                                  "unexpected_budget", "partial_cancellation", "invalid_protected_marker"))
def test_named_mutations_rejected_independently_of_receipt_hashes(fault):
    plan, context = named_fixture()
    if fault == "employee":
        plan["shifts"]["worker_id"] = "unknown-worker"
    elif fault == "duplicate":
        plan["shifts"] = pd.concat([plan["shifts"], plan["shifts"]], ignore_index=True)
    elif fault == "date":
        plan["shifts"]["coverage_start"] += pd.Timedelta(days=1)
    elif fault == "cancellation_pay":
        plan["outstanding_wage_cent_minutes"] = 0
        plan["budget"]["outstanding_wage_cent_minutes"] = 0
    elif fault == "display_total":
        plan["estimated_labor_cost"] += .01
    elif fault == "solver_incumbent":
        plan["solver_status"] = "solver_limit"
    elif fault == "hidden_budget":
        values = list(context)
        values[4] = 2099
        context = tuple(values)
        plan["budget"]["limit_cents"] = 2099
    elif fault == "unexpected_budget":
        values = list(context)
        values[4] = None
        context = tuple(values)
    elif fault == "partial_cancellation":
        del plan["total_wage_cent_minutes"]
        del plan["total_modeled_wage_cost"]
    else:
        plan["shifts"]["protected"] = 0
    with pytest.raises(DecisionMismatch):
        verify_named_result(plan, *context)


def test_named_protected_identity_and_duplicate_obligations_cannot_be_reinterpreted():
    plan, context = named_fixture()
    requirements, fixed, constraints, roster, budget, obligations = context
    row = plan["shifts"].iloc[0]
    protected = ProtectedShift(worker_id=row.worker_id, location_id=row.location_id, role_id=row.role_id,
        coverage_start=row.coverage_start, coverage_end=row.coverage_end, paid_start=row.shift_start,
        paid_end=row.shift_end, hourly_wage_cents=int(row.hourly_wage_cents))
    roster = roster.model_copy(update={"protected_shifts": [protected]})
    plan = solve_named(requirements, roster, constraints, fixed, budget_cents=budget, outstanding_wage_cent_minutes=6000)
    verify_named_result(plan, requirements, fixed, constraints, roster, budget, obligations)
    altered = deepcopy(plan)
    altered["shifts"]["protected"] = False
    with pytest.raises(DecisionMismatch):
        verify_named_result(altered, requirements, fixed, constraints, roster, budget, obligations)
    repeated = [{"release_id": "synthetic-release", "assignment_id": "synthetic-assignment", "cancellation_pay_cents": 50}] * 2
    with pytest.raises(DecisionMismatch):
        verify_named_result(plan, requirements, fixed, constraints, roster, budget, repeated)


def test_large_named_totals_do_not_allow_a_one_cent_display_error_via_relative_tolerance():
    day = pd.Timestamp("2026-02-02")
    requirements = pd.DataFrame([{"location_id": "synthetic", "role_id": "desk", "bucket_start": day + pd.Timedelta(hours=hour),
        "required_headcount": 5, "maximum_headcount": 5, "hourly_cost": 0, "shortage_weight": 1} for hour in range(24)])
    roster = NamedRoster.model_validate({"timezone": "Etc/UTC", "workweek_start_weekday": 0, "coverage_policy": "required",
        "workers": [{"worker_id": f"synthetic-{index}", "hourly_wage_cents": 10000000,
            "eligibility": [{"location_id": "synthetic", "role_id": "desk"}],
            "availability": [{"location_id": "synthetic", "start": day.to_pydatetime(), "end": (day + pd.Timedelta(days=1)).to_pydatetime()}],
            "minimum_paid_shift_minutes": 1440, "maximum_paid_shift_minutes": 1440, "maximum_weekly_paid_minutes": 10080,
            "outside_plan_paid_minutes": [{"week_start": day.date(), "outside_plan_paid_minutes": 0}]} for index in range(5)]})
    constraints = ShiftConstraints(60, 24, 24, 1440)
    fixed = pd.DataFrame()
    plan = solve_named(requirements, roster, constraints, fixed, budget_cents=1200000000)
    assert plan["estimated_labor_cost"] == 12000000
    verify_named_result(plan, requirements, fixed, constraints, roster, 1200000000, [])
    plan["estimated_labor_cost"] += .01
    with pytest.raises(DecisionMismatch):
        verify_named_result(plan, requirements, fixed, constraints, roster, 1200000000, [])


def test_uncapped_strict_role_revision_includes_protected_wages_in_its_proof():
    old, forecast, configuration, scope = role_case(days=2)
    parent = saved_role(old, forecast, configuration, scope)
    current = deepcopy(configuration)
    current["roles"][0]["hourly_cost"] = 25
    plan, _ = replan(parent, forecast, current, start=scope["start"], days=2, protected_days=1,
                      budget_cents=None, require_full_coverage=True)
    policy = {"locations": ["synthetic"], "budget_cents": None, "coverage_policy": "require_full_coverage",
              "protected_days": 1, "protected_through": "2026-02-02"}
    verified = verify_role_plan(plan, forecast, current, scope, ["synthetic"], policy=policy, parent=parent)
    assert plan["budget"]["committed_wage_cent_minutes"] == verified["committed_wage_cent_minutes"] == 120000
    assert plan["budget"]["total_wage_cent_minutes"] == verified["total_wage_cent_minutes"] == 270000
    assert plan["budget"]["minimum_budget_cents"] == 4500


def test_protected_operating_grid_cannot_change_even_when_removed_intervals_had_no_shift():
    _, _, configuration, scope = role_case()
    configuration["operating_hours"] = {str(day): "08:00-10:00" for day in range(7)}
    configuration["coverage_rules"] = [{"role_id": "desk", "type": "ratio", "demand_units_per_worker": 1}]
    forecast = pd.DataFrame([{"location_id": "synthetic", "bucket_start": pd.Timestamp("2026-02-02T08:00"), "prediction": 1},
                             {"location_id": "synthetic", "bucket_start": pd.Timestamp("2026-02-02T09:00"), "prediction": 0}])
    prior, _ = make_plan(forecast, configuration, include_workbook=False)
    parent = saved_role(prior, forecast, configuration, scope)
    current = deepcopy(configuration)
    current["operating_hours"] = {str(day): "08:00-09:00" for day in range(7)}
    forecast = forecast.iloc[:1]
    plan, _ = make_plan(forecast, current, include_workbook=False, budget_cents=2000, require_full_coverage=True)
    plan["budget"].update(labor_cost_cent_minutes=0, committed_wage_cent_minutes=120000)
    policy = {"locations": ["synthetic"], "budget_cents": 2000, "coverage_policy": "require_full_coverage",
              "protected_days": 1, "protected_through": "2026-02-02"}
    with pytest.raises(DecisionMismatch, match="operating grid"):
        verify_role_plan(plan, forecast, current, scope, ["synthetic"], policy=policy, parent=parent)


def test_anonymous_shortages_need_an_explicit_adaptive_policy():
    _, forecast, configuration, scope = role_case()
    configuration["roles"][0]["maximum_headcount"] = 0
    plan, _ = make_plan(forecast, configuration, include_workbook=False)
    metrics = verify_role_plan(plan, forecast, configuration, scope, ["synthetic"])
    assert metrics["ordinary_shortage"] == 1 and not metrics["eligible_for_approval"]
    persisted = saved_role(plan, forecast, configuration, scope)
    with pytest.raises(DecisionMismatch):
        verify_saved_role(persisted, persisted["run"], configuration, ["synthetic"])
    plan, _ = make_plan(forecast, configuration, include_workbook=False, budget_cents=0, require_full_coverage=False)
    metrics = verify_role_plan(plan, forecast, configuration, scope, ["synthetic"], policy={
        "locations": ["synthetic"], "budget_cents": 0, "coverage_policy": "allow_shortages"})
    assert metrics["eligible_for_approval"] and metrics["shortages_authorized"]


def test_anonymous_paid_intervals_cannot_silently_cross_daylight_saving_changes():
    _, _, configuration, _ = role_case()
    configuration["operating_hours"] = {str(day): "01:00-04:00" for day in range(7)}
    configuration["shift_constraints"]["maximum_hours"] = 3
    scope = {"start": "2026-03-08", "end": "2026-03-08", "days": 1, "location": None, "role": None}
    forecast = pd.DataFrame([{"location_id": "synthetic", "bucket_start": value, "prediction": 1}
        for value in pd.date_range("2026-03-08T01:00", periods=3, freq="h")])
    plan, _ = make_plan(forecast, configuration, include_workbook=False)
    with pytest.raises(DecisionMismatch):
        verify_role_plan(plan, forecast, configuration, scope, ["synthetic"], timezone="America/Indiana/Indianapolis")


def test_basic_export_is_rebuilt_from_verified_assignments_instead_of_an_opaque_workflow_book():
    plan, forecast, configuration, _ = role_case()
    observed = pd.DataFrame([{"location_id": "synthetic", "bucket_start": value, "demand_units": 1}
        for value in pd.date_range("2025-12-29T08:00", periods=35, freq="D")])
    wrong_book = Workbook()
    wrong_book.active.title = "Unverified upstream amounts"
    wrong_book.active.append(["Modeled wages", 999999])
    stream = BytesIO()
    wrong_book.save(stream)

    def workflow(*_args):
        return {"model_name": "seasonal_median", "metric": "mae", "scorecard": pd.DataFrame(), "model_parameters": {}}, {
            "forecast": forecast, "plan": plan, "workbook": stream.getvalue()}

    saved = BasicPlanning(RunStore()).execute("synthetic-session", observed, configuration,
        {"models": ["seasonal_median"], "forecast_days": 1}, base_workflow=workflow)
    with BytesIO(saved.workbook) as contents:
        book = load_workbook(contents, read_only=True)
        assert "Unverified upstream amounts" not in book.sheetnames
        rows = list(book["Role shifts"].values)
        headers, values = rows[0], rows[1]
        assert dict(zip(headers, values))["estimated_labor_cost"] == 20
        book.close()


def test_missing_operating_interval_and_stale_configuration_are_rejected():
    plan, forecast, config, scope = role_case(days=2)
    with pytest.raises(DecisionMismatch):
        verify_role_plan(plan, forecast.iloc[:1], config, scope, ["synthetic"])
    saved = saved_role(plan, forecast, config, scope)
    revised = deepcopy(config)
    revised["roles"][0]["hourly_cost"] = 21
    with pytest.raises(DecisionMismatch):
        verify_saved_role(saved, saved["run"], revised, ["synthetic"])
    with pytest.raises(DecisionMismatch):
        verify_saved_role(saved, saved["run"], config, ["synthetic"], input_reference={"id": "synthetic-input", "version": 2})


@pytest.mark.parametrize("seed", range(12))
def test_bounded_randomized_role_receipts_recount_valid_outputs_and_refuse_one_cent_fault(seed):
    plan, forecast, config, scope = role_case(rate=7.25 + seed / 4, days=1 + seed % 3)
    good = verify_role_plan(plan, forecast, config, scope, ["synthetic"])
    assert good["verified_assignments"] == 1 + seed % 3
    plan["estimated_labor_cost"] += .01
    with pytest.raises(DecisionMismatch):
        verify_role_plan(plan, forecast, config, scope, ["synthetic"])


@pytest.fixture(scope="module")
def saved_named_proposal():
    with TestClient(app) as client:
        workspace = checked(client.post("/api/workspaces", json={"name": "Synthetic verifier mutations"}))["id"]
        path = f"/api/workspaces/{workspace}/workforce"
        source = source_run(client, workspace)
        roster = checked(upload_roster(client, path))
        availability = checked(upload_time(client, path, roster))
        proposal = checked(submit(client, path, source, roster, availability, budget_cents=3650))
        yield client, workspace, path, proposal


@pytest.mark.parametrize("fault", ("stale_hash", "missing_receipt", "wrong_employee", "unauthorized_pay", "freshly_hashed_wrong_wage"))
def test_saved_named_approval_refuses_mutations_without_writing_approved_state(saved_named_proposal, monkeypatch, fault):
    from backend.session_access import digest
    from backend.workforce_management import ScheduleRequest
    client, workspace, path, proposal = saved_named_proposal
    identifier = proposal["schedule"]["id"]
    original = workforce.schedule
    changed = deepcopy(proposal)
    if fault == "missing_receipt":
        changed["result"].pop("decision_verification")
    elif fault == "wrong_employee":
        changed["result"]["assignments"][0]["worker_id"] = "unknown-worker"
    elif fault == "unauthorized_pay":
        changed["provenance"]["cancellation_obligations"] = [{"cancellation_pay_cents": 1}]
    else:
        changed["result"]["assignments"][0]["estimated_labor_cost"] += .01
    if fault == "freshly_hashed_wrong_wage":
        schedule = changed["schedule"]
        spec = ScheduleRequest.model_validate({key: schedule[key] for key in ScheduleRequest.model_fields if key in schedule})
        context = workforce.prepare_schedule(workspace, digest(client.cookies["wpa_session"]), spec)
        *_, elapsed = workforce.prepare_model(context, spec.coverage_policy)
        metrics = {key: value for key, value in proposal["result"]["decision_verification"].items()
                   if key not in {"receipt_fingerprint", "result_fingerprint", "input_fingerprint"}}
        receipt = bind_receipt("named_schedule", changed["result"],
            workforce.verification_context(context, spec, elapsed, identifier), metrics)
        changed["result"]["decision_verification"] = changed["provenance"]["decision_verification"] = receipt
        require_bound_receipt(receipt, "named_schedule", changed["result"])
    monkeypatch.setattr(workforce, "schedule", lambda wid, key: deepcopy(changed) if key == identifier else original(wid, key))
    before = protected_state()
    response = client.post(path + f"/schedules/{identifier}/approval", json={
        "protected_assignment_ids": [row["id"] for row in proposal["result"]["assignments"]]})
    assert response.status_code == 409, response.text
    assert protected_state() == before


def test_old_anonymous_approval_gap_and_stale_receipts_are_closed(saved_named_proposal, monkeypatch):
    client, workspace, _, proposal = saved_named_proposal
    source = workforce.read_run(proposal["schedule"]["source_run_id"], __import__('backend.session_access',fromlist=['digest']).digest(client.cookies['wpa_session']))
    identifier = source.id
    original = adaptive.read_run

    def missing_receipt(key, token):
        run = original(key, token)
        if key != identifier:
            return run
        result, manifest = run.result(), run.manifest
        result.pop("decision_verification", None)
        result["run"].pop("decision_verification", None)
        manifest.pop("decision_verification", None)
        return replace(run, result_json=dumps(result), manifest_json=dumps(manifest))

    monkeypatch.setattr(adaptive, "read_run", missing_receipt)
    before = protected_state()
    response = client.post(f"/api/workspaces/{workspace}/adaptive/runs/{identifier}/approval", json={"protected_through": None})
    assert response.status_code == 409
    assert protected_state() == before


@pytest.mark.parametrize("declared", (["north"], ["north", "south", "unapproved"]))
def test_freshly_hashed_wrong_input_domain_cannot_enter_role_approval_or_named_planning(saved_named_proposal, monkeypatch, declared):
    from backend.session_access import digest

    client, workspace, _, proposal = saved_named_proposal
    identifier = proposal["schedule"]["source_run_id"]
    original = adaptive.read_run
    source = original(identifier, digest(client.cookies["wpa_session"]))
    manifest, changed = source.manifest, source.result()
    metrics = {key: value for key, value in changed["decision_verification"].items()
               if key not in {"receipt_fingerprint", "result_fingerprint", "input_fingerprint"}}
    manifest["input_locations"] = declared
    changed["run"] = manifest
    receipt = bind_receipt("role_capacity", changed, role_context(manifest, declared), metrics)
    manifest["decision_verification"] = changed["decision_verification"] = receipt
    require_bound_receipt(receipt, "role_capacity", changed, role_context(manifest, declared))
    mutated = replace(source, manifest_json=dumps(manifest), result_json=dumps(changed))

    def substituted(key, token):
        return mutated if key == identifier else original(key, token)

    monkeypatch.setattr(adaptive, "read_run", substituted)
    monkeypatch.setattr(workforce, "read_run", substituted)
    before = protected_state()
    approval = client.post(f"/api/workspaces/{workspace}/adaptive/runs/{identifier}/approval", json={"protected_through": None})
    assert approval.status_code == 409, approval.text
    named = client.post(f"/api/workspaces/{workspace}/workforce/schedules", json={"source_run_id": identifier,
        "roster_id": proposal["schedule"]["roster_id"], "availability_id": proposal["schedule"]["availability_id"]})
    assert named.status_code == 409, named.text
    assert protected_state() == before
