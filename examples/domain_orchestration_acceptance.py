"""Read-only projections and raw-versus-verified separation for the research harness."""

import re


def direct_lookup(message):
    """Project an exact read using explicit IDs, dates and recognized metric names."""
    from examples.domain_orchestration_context import AUTHORITY

    source = message.casefold()
    values = {}
    domains = {
        "wage": ("finance", "inspect_wages", "results", "result_id"),
        "result": ("results", "inspect_result", "results", "result_id"),
        "commitment": ("commitments", "inspect_commitment", "assignments", "assignment_id"),
        "upload": ("ingestion", "inspect_upload", "files", "file_id"),
    }

    def one(authority, ids):
        found = [key for key in AUTHORITY[authority] if key in ids]
        return found[0] if len(found) == 1 else None

    words = set(re.findall(r"[a-z0-9.-]+", source))
    if "columns" in source and "upload" in source:
        kind = "upload"
        values["file_id"] = next((key for key, file in AUTHORITY["files"].items() if file["name"].casefold() in source), None)
    elif ("commitment" in source or "protected assignment" in source) and ("locked" in source or "look up" in source):
        kind = "commitment"
    elif "modeled wage total" in source:
        kind = "wage"
    elif any(term in source for term in ("paid hours", "uncovered worker-interval", "assignment edits")):
        kind = "result"
        values["metric"] = next(metric for wording, metric in (("paid hours", "paid_hours"),
            ("uncovered worker-interval", "uncovered_worker_intervals"), ("assignment edits", "assignment_edits"))
            if wording in source)
    elif "operating hours" in source or "does the staffing plan call for" in source:
        values["site"] = one("sites", words)
        values["date"] = next(iter(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", source)), None)
        if "operating hours" in source:
            domain, operation = "calendar", "inspect_hours"
        else:
            domain, operation = "staffing", "inspect_staffing"
            values["role"] = one("roles", {word.removesuffix("s") for word in words})
        if all(values.values()):
            return {"decision": "review", "domain": domain, "operation": operation, "parameters": values, "unresolved": []}
        return None
    else:
        return None
    domain, operation, catalog, field = domains[kind]
    # Strip sentence punctuation without rewriting stable IDs.
    values.setdefault(field, one(catalog, {word.rstrip(".") for word in words}))
    if not all(values.values()):
        return None
    return {"decision": "review", "domain": domain, "operation": operation, "parameters": values, "unresolved": []}


def verification_status(case, packet, output):
    from examples.domain_orchestration_context import verify

    if output.get("decision") != "review":
        return "non_review"
    return "rejected" if verify(packet, output) else "verified"
