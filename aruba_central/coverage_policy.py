"""Separate observed API coverage from current endpoint handling policy."""
from collections import defaultdict
from .api_coverage import (TELEMETRY_PATHS, EVENTS_PATH, INVENTORY_PATH, SCOPE_MAPS_PATH, SHOW_COMMANDS_PATH, SHOW_RESULT_PATH,
                           SWITCH_VLANS_PATH, operation_catalog)
from .nac_service_probe import ENDPOINTS
from .central_tool import (ALPHA, CONFIG, CONFIG_MODULES, DOCUMENTED_RAW_COLLECTIONS,
                           SUPPLEMENTAL_RAW_MODULES, documented_profile_catalog,
                           keyed_profile_contracts, observed_profile_candidates)
import re

NAC_CAPTURE = {"cnac-dpp-reg": "Bounded DPP registration summary",
               "cnac-job": "Bounded NAC job summary",
               "cnac-dpp-reg/:id": "Bounded observed DPP identity checks",
               "cnac-job/:job-id/status": "Bounded observed job identity checks",
               "cnac-mac-reg": "MAC registration inventory",
               "cnac-image": "Portal image inventory",
               "cnac-image/:image-id": "Observed image metadata"}
NAC_HANDLING = {
    "bounded_list": "Bounded diagnostic available",
    "observed_id_only": "Diagnostic uses observed identities only",
    "requires_user_principal_name": "Requires an observed user principal name",
    "excluded_credential_bearing_registration": "Excluded: credential-bearing registrations",
    "excluded_personal_account_data": "Excluded: personal account data",
    "excluded_duplicate_sensitive_export": "Excluded: duplicate sensitive export",
    "requires_identity_store_and_excluded_secret_export": "Excluded: secret export requires identity store",
    "excluded_personal_account_export": "Excluded: personal account export",
    "excluded_job_file_download": "Excluded: job file download",
    "excluded_binary_asset_download": "Excluded: binary asset download",
}


# HPE September 2025: device-collections GET replaced by device-groups.
# HPE February 2026: v1 group/site/collection and hierarchy GETs introduced.
# Alternate response receipt is not proof of matching bodies or completeness.
SCOPE_ALTERNATES = {
    ALPHA + "/device-collections": CONFIG + "/device-groups",
    ALPHA + "/device-groups": CONFIG + "/device-groups",
    ALPHA + "/sites": CONFIG + "/sites",
    ALPHA + "/site-collections": CONFIG + "/site-collections",
}


def operation_handling(path):
    if path in SCOPE_ALTERNATES:
        return ("Removed path; current scope inventory uses " if path.endswith("/device-collections")
                else "Current scope inventory uses ") + SCOPE_ALTERNATES[path]

    prefix = ALPHA + "/"
    if path.startswith(prefix):
        endpoint = path[len(prefix):]
        if endpoint in NAC_CAPTURE:
            return "Capture adapter: " + NAC_CAPTURE[endpoint]
        if endpoint in ENDPOINTS:
            return NAC_HANDLING[ENDPOINTS[endpoint]]
    if any(part.startswith((":", "{")) for part in path.split("/")):
        return "Path selector required; verify resource applicability"
    return "Review query selectors and resource applicability"


def coverage_action(row):
    """Current handling guidance, not proof of applicability or a historical read."""
    return {"handling": operation_handling(row["path"]),
            "read_state": row.get("status", "not_attempted")}


def alternate_response_observed(path, context):
    rows = context.get("ledger", {}).get(path, [])
    if len(rows) != 1:
        return False
    row = rows[0]
    return valid_read_counts(row, safe_outcomes(row.get("outcomes"))) and row["received"] > 0


def keyed_gap_context(bundle, ledger=None):
    """Use the actual saved detail plan, not a guessed reason for absence."""
    if ledger is None:
        ledger = defaultdict(list)
        saved = bundle.get("api_read_coverage")
        for row in saved_operation_entries(saved):
            if isinstance(row, dict) and isinstance(row.get("path"), str):
                ledger[row["path"]].append(row)
    from .catalog_reconciliation import release_review, normalized_path
    from .nac_authorization import NAC_KEYED_PROFILE_MODULES
    lifecycle = {normalized_path(row["path"]): row for row in release_review()["paths"]}
    raw = bundle.get("unadapted_profiles")
    plan = bundle.get("keyed_profile_details")
    return {"lifecycle": lifecycle, "contracts": {**keyed_profile_contracts(include_raw=True), **NAC_KEYED_PROFILE_MODULES},
            "plan": plan if isinstance(plan, dict) else {},
            "raw": raw if isinstance(raw, dict) else {},
            "ledger": ledger}


def lifecycle_note(path, context):
    from .catalog_reconciliation import normalized_path
    return context.get("lifecycle", {}).get(normalized_path(path), {})


def gap_handling(row, context):
    path = row["path"]
    base = operation_handling(path)
    note = lifecycle_note(path, context)
    if note.get("disposition") == "vendor_removed_family":
        return "Vendor removal documented (" + note["month"] + "); historical responses are not current support"
    if note.get("disposition") == "privacy_excluded_pending_schema_review":
        return "Privacy excluded pending schema review (" + note["month"] + ")"
    if row.get("attempted"):
        return base
    if path in SCOPE_ALTERNATES:
        return base + ("; response observed in this capture" if alternate_response_observed(SCOPE_ALTERNATES[path], context)
                       else "; alternate response not established") + "; equivalence unverified"
    match = re.fullmatch(re.escape(ALPHA) + r"/([a-z][a-z0-9-]*)/:([a-z][a-z0-9-]*)", path)
    if not match or context["contracts"].get(match[1]) != match[2]:
        return base
    plan = context["plan"]
    if not plan:
        return "Single-key adapter available; detail plan not recorded"
    supported = plan.get("supported_modules")
    if not isinstance(supported, list) or match[1] not in supported:
        return "Single-key adapter available now; not in saved supported modules"
    candidates = plan.get("candidate_reads_by_module")
    if not isinstance(candidates, dict):
        return "Single-key adapter available; candidate counts not recorded"
    count = candidates.get(match[1], 0)
    if type(count) is not int or count < 0:
        return "Single-key adapter available; candidate count unqualified"
    if count == 0:
        module = match[1]
        entry = context.get("raw", {}).get(module)
        if isinstance(entry, dict):
            views = entry.get("source_views")
            reads = [entry.get("library")]
            if isinstance(views, list):
                reads.extend(v.get(side) for v in views if isinstance(v, dict) for side in ("committed", "effective"))
            reads = [read for read in reads if isinstance(read, dict)]
            empty = sum(v.get("status") in ("empty_response", "empty_object") for v in reads)
            positives = sum(bool(observed_profile_candidates(v, match[2])) for v in reads)
            if positives:
                return f"{positives} collection views contain candidate identities; saved detail plan omitted them; review selectors"
            if empty == len(reads) and empty:
                return f"No individual candidates planned; {empty} empty collection responses, absence not established"
            return f"No individual candidates planned; {empty}/{len(reads)} unverified empty collection responses, other views require review; absence not established"
        return "No individual candidates planned; absence not established"
    return f"{count} individual candidates planned; no matching GET attempt recorded"


# Stable review buckets, independent of the transport status and module qualification.
DISPOSITIONS = {
    "vendor_removed": "Vendor removal documented",
    "privacy_excluded": "Privacy exclusion",
    "principal_required": "Principal selector required",
    "failed_read": "Failed read review",
    "mixed_read": "Mixed read review",
    "response_observed": "Response observed",
    "planned_not_read": "Planned detail not read",
    "no_candidates": "No planned detail candidates",
    "plan_unqualified": "Detail plan unqualified",
    "observed_id_required": "Observed service identity required",
    "adapter_available": "Capture adapter available",
    "selector_review": "Resource selector review",
    "contract_review": "Resource contract review",
    "alternate_observed": "Current API response observed",
    "alternate_unqualified": "Current API response unverified",
    "ledger_not_recorded": "Read ledger not recorded",
    "ledger_unqualified": "Read ledger unqualified",
}

CAPTURE_MAPPINGS = {
    "device_telemetry": "Device resource and radio readings",
    "events": "Device event review",
    "inventory": "Device inventory",
    "scopes": "Scope discovery and hierarchy",
    "structured_profile": "Structured profile review",
    "raw_profile": "Supplemental profile evidence",
    "keyed_profile": "Individual profile evidence",
    "assignments": "Library assignment evidence",
    "health": "Deployment health",
    "nac": "NAC configuration or service evidence",
    "vlan_monitoring": "Operational VLAN evidence",
    "switch_diagnostics": "Switch diagnostic evidence",
    "privacy_excluded": "Privacy exclusion",
    "vendor_removed": "Vendor removal documented",
    "replaced_scope": "Current scope inventory available",
    "principal_required": "User principal required",
    "unmapped": "Capture adapter unavailable",
}

SPECIAL_CAPTURE = {
    **{path: "device_telemetry" for path in TELEMETRY_PATHS.values()},
    EVENTS_PATH: "events",
    INVENTORY_PATH: "inventory",
    SCOPE_MAPS_PATH: "scopes",
    SWITCH_VLANS_PATH: "vlan_monitoring",
    SHOW_COMMANDS_PATH: "switch_diagnostics",
    SHOW_RESULT_PATH: "switch_diagnostics",
    **{CONFIG + "/" + name: "scopes" for name in ("global", "site-collections", "sites", "device-groups", "hierarchy")},
    ALPHA + "/hierarchy": "scopes",
    ALPHA + "/config-assignments": "assignments",
    ALPHA + "/config-assignments/:scope-id/:device-function/:profile-type/:profile-instance": "assignments",
    ALPHA + "/config-health/devices": "health",
    ALPHA + "/config-health/active-issue": "health",
}


def capture_mapping(path, context, raw_modules, nac_modules):
    """Map app-supported evidence paths separately from saved read outcomes."""
    endpoint = path[len(ALPHA) + 1:] if path.startswith(ALPHA + "/") else ""
    lifecycle = lifecycle_note(path, context).get("disposition")
    if lifecycle == "vendor_removed_family":
        return "vendor_removed"
    if "excluded_" in ENDPOINTS.get(endpoint, "") or lifecycle == "privacy_excluded_pending_schema_review":
        return "privacy_excluded"
    if path in SPECIAL_CAPTURE:
        return SPECIAL_CAPTURE[path]
    if path in SCOPE_ALTERNATES:
        return "replaced_scope"
    if ENDPOINTS.get(endpoint) == "requires_user_principal_name":
        return "principal_required"
    if endpoint in NAC_CAPTURE or endpoint in nac_modules:
        return "nac"
    if endpoint in CONFIG_MODULES:
        return "structured_profile"
    if endpoint in raw_modules:
        return "raw_profile"
    module, _, selector = endpoint.partition("/:")
    if selector and context["contracts"].get(module) == selector:
        return "keyed_profile"
    return "unmapped"


def saved_operation_entries(ledger):
    rows = ledger.get("operations") if isinstance(ledger, dict) else None
    return rows if isinstance(rows, list) else []


def safe_outcomes(value):
    if not isinstance(value, dict):
        return {}
    return {key: count for key, count in value.items()
            if isinstance(key, str)
            and (key in ("response_received", "read_failed") or re.fullmatch(r"http_[1-5][0-9]{2}", key))
            and type(count) is int and count >= 0}


def valid_read_counts(row, outcomes):
    attempted, received = row.get("attempted"), row.get("received")
    return (type(attempted) is int and type(received) is int and 0 <= received <= attempted
            and outcomes.get("response_received", received) == received
            and sum(count for key, count in outcomes.items() if key != "response_received") <= attempted - received)


def operation_coverage(bundle):
    """Reconcile every public template with trusted numeric facts from a saved ledger."""
    from .nac_authorization import NAC_KEYED_PROFILE_MODULES
    catalog = operation_catalog()
    saved = bundle.get("api_read_coverage")
    entries = defaultdict(list)
    for row in saved_operation_entries(saved):
        if isinstance(row, dict) and isinstance(row.get("path"), str) and row["path"] in catalog:
            entries[row["path"]].append(row)
    context = keyed_gap_context(bundle, ledger=entries)
    raw_modules = documented_profile_catalog()["modules"].keys() | DOCUMENTED_RAW_COLLECTIONS | SUPPLEMENTAL_RAW_MODULES
    operations = []
    for path, meta in sorted(catalog.items()):
        records = entries[path]
        row = records[0] if records else {}
        attempted, received = row.get("attempted"), row.get("received")
        outcomes = safe_outcomes(row.get("outcomes"))
        if not records:
            status, disposition = "not_recorded", "ledger_not_recorded"
        elif len(records) != 1 or not valid_read_counts(row, outcomes):
            status, disposition = "unqualified", "ledger_unqualified"
        else:
            status = ("not_attempted" if not attempted else "no_response" if not received
                      else "mixed_outcomes" if attempted != received else "response_received")
            disposition = endpoint_disposition({"path": path, "attempted": attempted, "received": received, "status": status}, context)
        valid = status not in ("not_recorded", "unqualified")
        times = {key: row[key] for key in ("elapsed_ms_sum", "elapsed_ms_max")
                 if valid and type(row.get(key)) is int and row[key] >= 0}
        operations.append({"path": path, "groups": sorted(meta["groups"]), "definitions": meta["definitions"],
                           "attempted": attempted if valid else None, "received": received if valid else None,
                           "status": status, "outcomes": outcomes if valid else {},
                           "disposition": disposition, "capture_mapping": capture_mapping(path, context, raw_modules, NAC_KEYED_PROFILE_MODULES),
                           "handling": gap_handling({"path": path, "attempted": attempted if valid else None}, context),
                           **times})
    return {"operations": operations, "paths_in_saved_ledger": sum(bool(rows) for rows in entries.values()),
            "duplicate_ledger_paths": sum(len(rows) > 1 for rows in entries.values()),
            "unmatched_get_outcomes": safe_outcomes(saved.get("unmatched_get_outcomes")) if isinstance(saved, dict) else {}}


def endpoint_disposition(row, context):
    """One actionable disposition per path, not a completeness or support claim."""
    path = row["path"]
    endpoint = path[len(ALPHA) + 1:] if path.startswith(ALPHA + "/") else ""
    handling = ENDPOINTS.get(endpoint, "")
    lifecycle = lifecycle_note(path, context).get("disposition")
    if lifecycle == "vendor_removed_family":
        return "vendor_removed"
    if "excluded_" in handling or lifecycle == "privacy_excluded_pending_schema_review":
        return "privacy_excluded"
    if row.get("attempted"):
        if not row.get("received"):
            return "failed_read"
        if row.get("status") == "mixed_outcomes":
            return "mixed_read"
        return "response_observed"
    if path in SCOPE_ALTERNATES:
        return "alternate_observed" if alternate_response_observed(SCOPE_ALTERNATES[path], context) else "alternate_unqualified"
    if handling == "requires_user_principal_name":
        return "principal_required"
    if handling == "observed_id_only":
        return "observed_id_required"
    if endpoint in NAC_CAPTURE:
        return "adapter_available"
    match = re.fullmatch(re.escape(ALPHA) + r"/([a-z][a-z0-9-]*)/:([a-z][a-z0-9-]*)", path)
    if match and context["contracts"].get(match[1]) == match[2]:
        plan = context["plan"]
        supported = plan.get("supported_modules")
        candidates = plan.get("candidate_reads_by_module")
        if not isinstance(supported, list) or match[1] not in supported or not isinstance(candidates, dict):
            return "plan_unqualified"
        count = candidates.get(match[1], 0)
        if type(count) is not int or count < 0:
            return "plan_unqualified"
        # An observed positive omitted by the planner is not a no-candidate disposition.
        if count or "saved detail plan omitted" in gap_handling(row, context):
            return "planned_not_read"
        return "no_candidates"
    if any(part.startswith((":", "{")) for part in path.split("/")):
        return "selector_review"
    return "contract_review"
