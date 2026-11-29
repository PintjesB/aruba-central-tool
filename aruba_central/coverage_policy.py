"""Separate observed API coverage from current endpoint handling policy."""
from .nac_service_probe import ENDPOINTS
from .central_tool import ALPHA, CONFIG, keyed_profile_contracts, observed_profile_candidates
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
    attempted, received = (rows[0].get(key) for key in ("attempted", "received"))
    return type(attempted) is int and type(received) is int and 0 < received <= attempted


def keyed_gap_context(bundle):
    """Use the actual saved detail plan, not a guessed reason for absence."""
    from collections import defaultdict
    ledger = defaultdict(list)
    for row in (bundle.get("api_read_coverage") or {}).get("operations", []):
        if isinstance(row, dict) and isinstance(row.get("path"), str):
            ledger[row["path"]].append(row)
    from .catalog_reconciliation import release_review, normalized_path
    lifecycle = {normalized_path(row["path"]): row for row in release_review()["paths"]}
    return {"lifecycle": lifecycle, "contracts": keyed_profile_contracts(include_raw=True),
            "plan": bundle.get("keyed_profile_details") or {},
            "raw": bundle.get("unadapted_profiles") or {},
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
    if match[1] not in plan.get("supported_modules", []):
        return "Single-key adapter available now; not in saved supported modules"
    candidates = plan.get("candidate_reads_by_module")
    if not isinstance(candidates, dict):
        return "Single-key adapter available; candidate counts not recorded"
    count = candidates.get(match[1], 0)
    if type(count) is not int or count < 0:
        return "Single-key adapter available; candidate count unqualified"
    if count == 0:
        module = match[1]
        if module in {"airpass-approval", "message-providers", "skins", "overrides"}:
            entry = context.get("raw", {}).get(module)
            if isinstance(entry, dict):
                reads = [entry.get("library", {})]
                reads.extend(v.get(side, {}) for v in entry.get("source_views", [])
                             for side in ("committed", "effective"))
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
}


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
        candidates = plan.get("candidate_reads_by_module")
        if match[1] not in plan.get("supported_modules", []) or not isinstance(candidates, dict):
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
