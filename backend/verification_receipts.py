"""Versioned mathematical-verification bindings without numerical-library imports.

These local hashes detect stale or mismatched evidence relative to its retained
receipt. They are not signatures against an attacker who rewrites both.
"""
from copy import deepcopy
from hashlib import sha256
import json


VERSION = 3


def approved_input_reference(record):
    return {"id": record["id"], "version": record["version"], "fingerprint": record["fingerprint"],
            "dataset_id": record["dataset_id"], "dataset_revision": record["dataset_revision"],
            "configuration_version": record["configuration_version"], "forecast_days": record["settings"]["forecast_days"],
            "timezone": record["timezone"], "demand_units": record["demand_units"]}


def canonical(value):
    def encode(item):
        if hasattr(item, "isoformat"):
            return item.isoformat()
        if hasattr(item, "item"):
            return item.item()
        raise TypeError("Verification evidence has an unsupported value.")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False, default=encode)


def evidence_fingerprint(value):
    return sha256(canonical(value).encode()).hexdigest()


def result_payload(result):
    value = deepcopy(result)
    for field in ("decision_verification", "verification_receipt"):
        value.pop(field, None)
    if isinstance(value.get("run"), dict):
        for field in ("decision_verification", "verification_receipt"):
            value["run"].pop(field, None)
    return value


def role_context(manifest, locations, parent=None):
    locations = sorted(locations)
    if "input_locations" in manifest:
        declared = manifest["input_locations"]
        if (not isinstance(declared, list) or not declared
                or any(not isinstance(value, str) or not value for value in declared)
                or len(set(declared)) != len(declared) or declared != locations):
            raise ValueError("The declared analytical input locations disagree with the authoritative source domain.")
    return {"planning_input": manifest.get("planning_input"), "dataset_id": manifest.get("dataset_id"),
            "dataset_revision": manifest.get("dataset_revision"), "dataset_fingerprint": manifest.get("dataset_fingerprint"),
            "configuration": manifest["configuration"], "scope": manifest["scope"],
            "policy": manifest.get("adaptive"), "assumptions": manifest.get("assumptions"),
            "locations": locations, "parent_result_fingerprint": evidence_fingerprint(parent) if parent else None}


def named_context(source_id, source_result, evidence, roster, availability, scope, coverage_policy, budget,
                  retained, elapsed, obligations, *, parent_id=None, parent_approval_id=None, repair_objective=None,
                  maximum_affected_employees=None, minimum_retained_assignments=None, proposal_id=None):
    return {"planning_input": evidence, "proposal_id": proposal_id, "source_run_id": source_id,
            "source_result_fingerprint": evidence_fingerprint(source_result),
            "roster": {key: roster[key] for key in ("id", "version", "fingerprint")},
            "availability": {key: availability[key] for key in ("id", "version", "fingerprint")},
            "scope": scope, "coverage_policy": coverage_policy, "budget_cents": budget,
            "retained_commitments": retained, "elapsed_commitments": elapsed, "cancellation_obligations": obligations,
            "parent_schedule_id": parent_id, "parent_approval_id": parent_approval_id,
            "repair_objective": repair_objective, "maximum_affected_employees": maximum_affected_employees,
            "minimum_retained_assignments": minimum_retained_assignments}


def bind_receipt(workflow, result, input_context, metrics, *, eligible=True, outcome=None):
    value = {
        **metrics, "version": VERSION, "workflow": workflow,
        "outcome": outcome or ("verified_feasible_with_authorized_shortages"
                                if metrics.get("ordinary_shortage") or metrics.get("fixed_shortage")
                                else "verified_feasible"),
        "eligible_for_approval": bool(eligible),
        "optimality": "solver_reported_optimal" if result.get("solver_status", result.get("summary", {}).get("solver_status")) == "optimal"
                      else "no_optimization_required",
        "input_fingerprint": evidence_fingerprint(input_context),
        "result_fingerprint": evidence_fingerprint(result_payload(result)),
    }
    value["receipt_fingerprint"] = evidence_fingerprint(value)
    return value


def require_bound_receipt(receipt, workflow, result, input_context=None):
    if not isinstance(receipt, dict) or receipt.get("version") != VERSION or receipt.get("workflow") != workflow:
        raise ValueError("A current independent verification receipt is required. Recalculate the proposal.")
    value = {key: item for key, item in receipt.items() if key != "receipt_fingerprint"}
    if (receipt.get("receipt_fingerprint") != evidence_fingerprint(value)
            or receipt.get("result_fingerprint") != evidence_fingerprint(result_payload(result))):
        raise ValueError("The result and its independent verification receipt disagree.")
    if input_context is not None and receipt.get("input_fingerprint") != evidence_fingerprint(input_context):
        raise ValueError("The verification receipt belongs to a different input or configuration revision.")
    return receipt


def verification_summary(receipt, workflow, result):
    try:
        checked = require_bound_receipt(receipt, workflow, result)
    except (ValueError, TypeError, KeyError):
        return {"verification_status": "unverified", "verification_binding_valid": False,
                "verification_eligible": False}
    return {"verification_status": checked["outcome"], "verification_binding_valid": True,
            "verification_eligible": checked["eligible_for_approval"]}
