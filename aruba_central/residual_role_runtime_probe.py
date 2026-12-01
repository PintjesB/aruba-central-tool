"""Read-only, bounded runtime follow-up for remaining reference investigations.

https://developer.arubanetworks.com/new-central/reference/listunifiedclients
Use documented site-scoped exact role filtering. A client role is an observed
outcome, never proof of a matched NAC policy/rule, omitted defaults, or intent.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import re

from .central_tool import Central, APIError, health_serial, parse_reference_ids, write_private
from .client_authorization_review import device_context, correlated_client_site
from .nac_review import normalized_mac
from .dependency_evidence import reference_review, qualified_conditional_role_target
from .detailed_assessment import reference_action_groups
from .live_collection_probe import qualified_scopes
from .targeted_device_review import ReadBudget

SAFE_ROLE = re.compile(r"[A-Za-z0-9_. -]{1,63}")


def residual_targets(references):
    _, membership = reference_action_groups(references)
    roles, configuration, nac = set(), [], []
    for i in membership:
        row = references[i]
        category, _, action = reference_review(row)
        if row.get("source_evidence") == "nac_enforcement":
            target = row.get("target")
            if row.get("target_module") == "roles" and row.get("attribute_status") == "explicit_role_attribute":
                if isinstance(target, str) and target:
                    roles.add(target)
                path = row.get("path", [])
                occurrence = path[1] if len(path) >= 2 and path[0] == "rule" and type(path[1]) is int else None
                nac.append({"policy": row.get("device"), "policy_id": row["source"],
                            "rule_position": row.get("rule_position"), "rule_index": row.get("rule_index"),
                            "captured_rule_index": occurrence,
                            "role": target, "identity_qualified": qualified_conditional_role_target(row),
                            "complete_attributes_qualified": row.get("enforcement_qualified") is True,
                            "default_profile_state": row.get("nac_default_profile_state", "unknown"),
                            "actual_authorization_verified": False})
            continue
        if row.get("source_module") == "roles" and row.get("target_module") == "layer2-vlan":
            if isinstance(row.get("source"), str) and row["source"]:
                roles.add(row["source"])
        elif row.get("target_module") == "roles" and isinstance(row.get("target"), str) and row["target"]:
            roles.add(row["target"])
        configuration.append({"category": category, "source_module": row["source_module"],
            "source": row["source"], "scope": row["scope"], "device": row.get("device"),
            "persona": row["persona"], "view": row.get("source_view"), "path": row.get("path"),
            "target_module": row["target_module"], "target": row.get("target"),
            "name_review": row.get("role_vlan_name_review", {}),
            "gateway_role_context": row.get("default_gateway_role_context", []),
            "recommended_review": action})
    return roles, configuration, nac


def captured_rule_name(rule):
    """Use the documented Central NAC rule-name field, not the policy name.

    https://www.postman.com/hpe-aruba-networking/new-hpe-aruba-networking-central/request/32717089-c4bc68cf-fa65-45ae-a960-c7ed4c63ee4b
    """
    if not isinstance(rule, dict):
        return None
    value = rule.get("rule-name")
    if not isinstance(value, str) or not value.strip():
        return None
    if "name" in rule and rule["name"] != value:
        return None
    return value


def attach_rule_names(bundle, candidates):
    """Match the exact captured occurrence, not a position-only or fuzzy name."""
    from .nac_authorization import nac_collection
    from .central_tool import profile_body
    view = nac_collection(bundle, "authz-policies")
    profiles = view.get("profiles", {}) if view.get("status") == "list_parsed" else {}
    for row in candidates:
        row["rule_name"] = None
        profile = profiles.get(row["policy_id"])
        if not isinstance(profile, dict):
            continue
        rules = profile_body(profile).get("rule")
        index = row.get("captured_rule_index")
        if not isinstance(rules, list) or type(index) is not int or not 0 <= index < len(rules):
            continue
        raw = rules[index]
        if isinstance(raw, dict) and raw.get("position") == row.get("rule_position"):
            row["rule_name"] = captured_rule_name(raw)


def candidate_vlan_names(bundle, identity):
    """Explicit operator-selected ID, never inferred from a configured name."""
    from .advanced_review import effective_views
    from .central_tool import configuration_operational_vlan
    if identity is None:
        return []
    if parse_reference_ids(identity) != {identity}:
        raise ValueError("Select one VLAN ID")
    def configured(view):
        body = view.get("profiles", {}).get(identity)
        return body.get("name") if view.get("status") == "list_parsed" and isinstance(body, dict) and isinstance(body.get("name"), str) else None
    result = [{"persona": "Library", "scope": "Library", "vlan_id": identity,
               "configured_name": configured(bundle.get("library", {}).get("modules", {}).get("layer2-vlan", {}))}]
    for persona, entry in sorted(bundle["results"].items()):
        if persona not in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH"):
            continue
        views = effective_views(entry).get("layer2-vlan", {})
        for scope in entry["scopes"]:
            if scope["kind"] != "device":
                continue
            sid = scope["id"]
            monitor = configuration_operational_vlan(bundle, persona, sid, identity)
            cli = bundle.get("switch_vlan_cli", {}).get(persona, {}).get(sid, {})
            observed = cli.get("vlans", {}).get(identity, {}) if cli.get("status") == "observed" else {}
            result.append({"persona": persona, "scope": sid, "device": scope.get("name"),
                "vlan_id": identity, "configured_name": configured(views.get(sid, {})),
                "monitoring_name": monitor.get("fields", {}).get("name") if monitor.get("status") == "observed" else None,
                "switch_table_name": observed.get("name") if isinstance(observed, dict) else None})
    return result


def runtime_probe(client, bundle, roles, *, budget=60, discover=qualified_scopes, max_pages=3):
    if client.base != bundle["region"] or type(budget) is not int or not 10 <= budget <= 100:
        raise ValueError("Unqualified region or GET budget")
    if type(max_pages) is not int or not 1 <= max_pages <= 5:
        raise ValueError("Invalid page bound")
    safe = sorted(r for r in roles if isinstance(r, str) and SAFE_ROLE.fullmatch(r) and r.strip())
    if not safe or len(safe) > 32:
        raise ValueError("Select one to 32 qualified exact roles")
    reader = ReadBudget(client, budget)
    current = discover(reader, bundle)
    sites = set()
    for persona, entry in current.items():
        for scope in entry["scopes"]:
            if scope["kind"] != "device":
                continue
            serial = health_serial(scope.get("metadata"))
            context = device_context(bundle, current, serial)
            if context is not None:
                site = correlated_client_site(bundle, current, context)
                if site:
                    sites.add(site)
    results, duplicates = {}, set()
    counts = Counter()
    filt = "status eq 'Connected' and role in (" + ", ".join("'" + role + "'" for role in safe) + ")"
    for site in sorted(sites)[:12]:
        cursor = "1"
        staged = []
        outcome = "page_limit"
        for _ in range(max_pages):
            if reader.attempted >= reader.limit:
                outcome = "budget_limit"
                break
            try:
                payload = reader.get("/network-monitoring/v1/clients", **{
                    "site-id": site, "filter": filt, "limit": 100, "next": cursor, "sort": "macAddress asc"})
            except APIError as exc:
                if exc.status in (401, 429):
                    raise
                outcome = "request_rejected"
                break
            except (RuntimeError, ValueError, OSError):
                outcome = "read_failed"
                break
            counts["client_pages"] += 1
            if not isinstance(payload, dict):
                outcome = "schema_unqualified"
                break
            lists = [payload[k] for k in ("items", "clients") if k in payload]
            if len(lists) != 1 or not isinstance(lists[0], list) or len(lists[0]) > 100 or any(not isinstance(r, dict) for r in lists[0]):
                outcome = "schema_unqualified"
                break
            rows = lists[0]
            counts["rows_returned"] += len(rows)
            # An ignored role/status filter must not contribute positive evidence.
            if any(r.get("role") not in safe or r.get("status") != "Connected" for r in rows):
                outcome = "filter_unqualified"
                staged = []
                break
            for row in rows:
                mac = normalized_mac(row.get("macAddress"))
                context = device_context(bundle, current, row.get("connectedDeviceSerial"))
                if not mac or context is None or correlated_client_site(bundle, current, context) != site:
                    counts["client_identity_unqualified"] += 1
                    continue
                vid = row.get("vlanId")
                vid = str(vid) if type(vid) in (str, int) and parse_reference_ids(vid) == {str(vid)} else None
                staged.append({"mac": mac, "role": row["role"], "vlan_id": vid, "site_id": site,
                               **context, "actual_authorization_verified": False})
            next_cursor = payload.get("next")
            if next_cursor in (None, ""):
                outcome = "bounded_list_end"
                break
            if type(next_cursor) not in (str, int) or not str(next_cursor).isascii() or not str(next_cursor).isdigit() or int(next_cursor) <= int(cursor):
                outcome = "cursor_unqualified"
                break
            cursor = str(next_cursor)
        counts[outcome] += 1
        # Discard contradictory/invalid collections; bounded lists may retain
        # exact positive observations but cannot establish absence.
        if outcome not in ("bounded_list_end", "page_limit", "budget_limit"):
            continue
        for row in staged:
            mac = row["mac"]
            if mac in results:
                duplicates.add(mac)
            else:
                results[mac] = row
    clients = [row for mac, row in sorted(results.items()) if mac not in duplicates]
    observed = Counter(r["role"] for r in clients)
    report = {"role_targets": len(roles), "queryable_roles": len(safe),
        "qualified_sites": len(sites), "site_contexts_reviewed": sum(counts[k] for k in
            ("bounded_list_end", "page_limit", "budget_limit", "request_rejected", "read_failed", "schema_unqualified", "filter_unqualified", "cursor_unqualified")),
        "site_outcomes": dict(counts), "duplicate_client_identities": len(duplicates),
        "distinct_roles_observed": len(observed), "clients_observed": len(clients),
        "roles_without_observed_clients": len(set(safe) - set(observed)),
        "roles_with_observed_vlan_id": len({r["role"] for r in clients if r["vlan_id"] is not None}),
        "logical_get_attempts": reader.attempted, "central_mutations": 0,
        "authorization_decisions_verified": 0, "complete": False, "safe_to_apply": False}
    return report, clients


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--output", type=Path, required=True, help="Anonymous report suitable for sharing")
    parser.add_argument("--private-output", type=Path, required=True, help="Local worklist; keep private")
    parser.add_argument("--candidate-vlan", help="Explicit operator-selected VLAN ID for name comparison")
    parser.add_argument("--live", action="store_true", help="Read current site-scoped clients using exact role filters")
    args = parser.parse_args()
    if args.output == args.private_output or any(p.exists() or p.is_symlink() for p in (args.output, args.private_output)):
        parser.error("Choose two distinct new report files")
    from .config_app import Workspace, audit_files
    from .review_dispositions import snapshot_binding
    from .reference_gap_probe import qualification
    client = None
    try:
        w = Workspace(args.directory)
        files = audit_files(w.directory)
        if not files:
            raise ValueError("No saved capture")
        name = args.snapshot or files[0].name
        bundle = w.reviewed_snapshot(name)
        binding = snapshot_binding(w, name, bundle)
        references = w.advanced_snapshot(bundle)["references"]
        report = qualification(bundle, references)
        roles, configuration, nac = residual_targets(references)
        attach_rule_names(bundle, nac)
        private = {"schema": 1, "kind": "private_residual_role_worklist",
                   "configuration_capture_time": bundle.get("captured_at"),
                   "configuration_findings": configuration, "nac_rule_candidates": nac,
                   "candidate_vlan_names": candidate_vlan_names(bundle, args.candidate_vlan),
                   "observed_clients": [], "safe_to_apply": False}
        if args.live and roles:
            token = os.getenv("CENTRAL_ACCESS_TOKEN")
            client_id = os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
            secret = os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
            client = Central(bundle["region"], token, client_id, secret)
            runtime, clients = runtime_probe(client, bundle, roles)
            report["runtime_role_evidence"] = runtime
            report["logical_get_attempts"] = runtime["logical_get_attempts"]
            observed_roles = {r["role"] for r in clients}
            report["runtime_role_evidence"]["nac_rule_candidates_with_observed_role"] = sum(r["role"] in observed_roles for r in nac)
            private["observed_clients"] = clients
            private["runtime_observed_at"] = datetime.now(timezone.utc).isoformat()
        if snapshot_binding(w, name, bundle) != binding:
            raise ValueError("Saved capture changed")
        report["same_capture_verified"] = True
        write_private(args.private_output, private)
        write_private(args.output, report)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError):
        parser.exit(1, "Residual evidence collection blocked; verify capture, output paths and Central access.\n")
    finally:
        if client is not None:
            client.client_id = client.client_secret = client.token = None


if __name__ == "__main__":
    main()
