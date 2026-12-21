"""Describe the installed toolbox without opening a capture or connecting to Central."""
from hashlib import sha256
from importlib.util import find_spec
import json

from .workspace_catalog import NAVIGATION, QUICK_WORKBENCHES, WORKBENCHES


MODES = {
    "offline",
    "offline_with_optional_local_browser",
    "offline_with_optional_live_reads",
    "live_read_required",
    "restricted_lab_only",
}
# Deliberately only documented operator workflows outside the top-level argparse
# registry. Internal probes and arbitrary importable modules are not entrypoints.
SELECTED_MODULE_ENTRYPOINTS = (
    ("catalog_reconciliation", "offline"),
    ("coverage_diagnostics", "offline"),
    ("customer_report_export", "offline"),
    ("live_collection_probe", "live_read_required"),
    ("live_plan_evidence", "live_read_required"),
    ("qualification_suite", "offline_with_optional_local_browser"),
    ("site_comparison", "offline"),
    ("switch_replacement", "offline"),
    ("vlan_change", "restricted_lab_only"),
    ("vlan_review_qualification", "offline_with_optional_live_reads"),
)
MAIN_REFERENCE = "435b7cb67679367ac0661cc906712ddda041f14e"
QUALIFICATION_REFERENCE = "95e1829ee3e818bd36129798045c96951ea06974"
# Evidence about two exact repository trees, never a guess about the installed
# branch. These are whole workspaces, not claims about individual CLI features.
QUALIFICATION_WORKSPACES = (
    ("network_twin_workspace", ("network_twin", "twin_view")),
    ("operations_workspace", ("operations_review", "operations_view")),
)


def command_contracts(choices):
    """Reuse argparse's registry; aliases do not count as separate workflows."""
    by_parser = {}
    for name, parser in choices.items():
        key = id(parser)
        if key in by_parser:
            by_parser[key]["aliases"].append(name)
            continue
        mode = parser.get_default("capability_mode")
        by_parser[key] = {"name": name, "aliases": [],
                          "mode": mode if isinstance(mode, str) and mode in MODES else "unknown",
                          "live_verified_by_this_report": False}
    return sorted(by_parser.values(), key=lambda row: row["name"])


def module_presence(module):
    """Locate a declared package module without executing it or arbitrary plugins."""
    try:
        return find_spec(module) is not None
    except (AttributeError, ImportError, ValueError):
        return None


def installed_capability_report(choices):
    commands = command_contracts(choices)
    sidecars = [{"module": "aruba_central." + name, "mode": mode,
                 "package_module_present": module_presence("aruba_central." + name),
                 "live_verified_by_this_report": False}
                for name, mode in SELECTED_MODULE_ENTRYPOINTS]
    qualification_only = []
    for identity, names in QUALIFICATION_WORKSPACES:
        modules = ["aruba_central." + name for name in names]
        presence = [module_presence(module) for module in modules]
        all_present = False if False in presence else None if None in presence else True
        qualification_only.append({"id": identity, "modules": modules,
                                   "present_at_main_reference": False, "present_at_qualification_reference": True,
                                   "package_modules_present_now": all_present,
                                   "live_verified_by_this_report": False})
    navigation = [entry[1] for _, entries in NAVIGATION for entry in entries]
    workbenches = [entry[1] for entry in WORKBENCHES]
    quick_workbenches = [entry[1] for entry in QUICK_WORKBENCHES]
    workspace = {"navigation_entries": len(navigation), "navigation_labels": navigation,
                 "workbenches": len(workbenches), "workbench_labels": workbenches,
                 "quick_workbenches": len(quick_workbenches), "quick_workbench_labels": quick_workbenches,
                 "counts_are_catalog_entries_not_distinct_validated_features": True}
    surface = {"commands": commands, "selected_module_entrypoints": sidecars, "workspace_catalog": workspace,
               "branch_comparison": {"main_reference": MAIN_REFERENCE,
                                     "qualification_reference": QUALIFICATION_REFERENCE,
                                     "qualification_only_at_these_refs": qualification_only}}
    fingerprint = sha256(json.dumps(surface, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"schema": 1, "kind": "installed_toolbox_capabilities",
            "capability_surface_sha256": fingerprint, **surface,
            "central_api_requests": 0, "live_environment_verified": False, "production_write_authorized": False,
            "notes": [
                "This is the installed capability surface, not a Git identity, capture report, or live readiness result.",
                "Package module presence does not verify dependencies, runtime execution, tenant authority, or device behavior.",
                "The branch comparison refers only to the named immutable revisions, not the current checkout's branch.",
                "The selected module entrypoints are not an exhaustive listing of Python modules.",
                "Unknown mode is not safe to assume offline. Restricted lab availability does not indicate production suitability.",
            ]}
