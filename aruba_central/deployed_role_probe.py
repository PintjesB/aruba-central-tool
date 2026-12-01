"""Bounded read-only inspection of unresolved switch role VLAN settings.

https://arubanetworking.hpe.com/techdocs/AOS-CX/10.15/HTML/security_4100i-6000-6100/Content/Chp_Port_acc/Port_acc_rol_cmds/sho-por-acc-rol-fl-10.htm
The output identifies deployed local role attributes, not client forwarding.
"""
import argparse
from collections import Counter, defaultdict
import getpass
import json
import os
from pathlib import Path
import re

from .central_tool import Central, APIError, extract_command_output, supported_show_commands, parse_reference_ids, write_private
from .dependency_evidence import reference_review
from .live_collection_probe import qualified_scopes
from .targeted_device_review import ReadBudget, target_scope

COMMAND = "show port-access role local"
CONFIG_COMMANDS = ("show running-config", "show running-config all")


def parse_local_role(output, identity):
    if not isinstance(output, str) or not any(line.strip() == "Role Information:" for line in output.splitlines()):
        return {"status": "schema_unqualified"}
    blocks = []
    current = None
    for line in output.splitlines():
        match = re.fullmatch(r"\s*(Name|Type|Access VLAN|Access VLAN Name|VLAN Group Name)\s*:\s*(.*?)\s*", line)
        if not match:
            continue
        key, value = match.groups()
        if key == "Name":
            current = {"Name": value}
            blocks.append(current)
        elif current is not None:
            if key in current:
                current["ambiguous"] = True
            current[key] = value
    matches = [b for b in blocks if b["Name"] == identity]
    if len(matches) != 1:
        return {"status": "identity_ambiguous" if matches else "role_not_observed"}
    block = matches[0]
    if block.get("Type") != "local" or block.get("ambiguous"):
        return {"status": "identity_unqualified"}
    vid = block.get("Access VLAN") or None
    if vid is not None and parse_reference_ids(vid) != {vid}:
        return {"status": "access_vlan_unqualified"}
    return {"status": "role_observed", "access_vlan_id": vid,
            "access_vlan_name": block.get("Access VLAN Name") or None,
            "vlan_group_name": block.get("VLAN Group Name") or None}


def parse_running_role(output, identity):
    """Extract explicit local role fields only; absence is never qualified."""
    if not isinstance(output, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", identity):
        return {"status": "identity_unqualified"}
    blocks = []
    current = None
    for line in output.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            current = None
            if line.rstrip() in (f"port-access role {identity}", f'port-access role "{identity}"'):
                current = []
                blocks.append(current)
        elif current is not None:
            current.append(line.strip())
    if len(blocks) != 1:
        return {"status": "identity_ambiguous" if blocks else "role_not_observed"}
    fields = {}
    for line in blocks[0]:
        if not line.startswith("vlan access "):
            continue
        value = line.removeprefix("vlan access ")
        if re.fullmatch(r"[0-9]{1,4}", value) and parse_reference_ids(value) == {value}:
            key = "access_vlan_id"
        elif value.startswith("name ") and re.fullmatch(r"[A-Za-z0-9_.-]+", value[5:]):
            key, value = "access_vlan_name", value[5:]
        else:
            return {"status": "access_vlan_unqualified"}
        if key in fields:
            return {"status": "access_vlan_unqualified"}
        fields[key] = value
    if not fields:
        return {"status": "access_vlan_unqualified"}
    return {"status": "running_role_observed", "access_vlan_id": fields.get("access_vlan_id"),
            "access_vlan_name": fields.get("access_vlan_name"), "vlan_group_name": None}


def probe(client, bundle, references, *, discover=qualified_scopes):
    if client.base != bundle["region"]:
        raise ValueError("Region mismatch")
    by_scope = defaultdict(list)
    for r in references:
        if (r.get("persona") in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH")
                and r.get("source_scope_kind") == "device" and r.get("source_view") == "effective"
                and r.get("source_module") == "roles" and r.get("target_module") == "layer2-vlan"
                and tuple(r.get("path", ())) == ("vlan-parameters", "access-vlan-name")
                and not reference_review(r)[1]
                and (r.get("role_vlan_name_review") or {}).get("numeric_wired_access_vlan")):
            by_scope[r["persona"], str(r["scope"])].append(r)
    counts = Counter()
    reader = ReadBudget(client, 40)
    submissions = 0
    if by_scope:
        current = discover(reader, bundle)
        for (persona, sid), rows in sorted(by_scope.items())[:8]:
            try:
                _, saved = target_scope(bundle["results"], persona, sid)
                _, live = target_scope(current, persona, sid)
                if saved != live:
                    counts["scope_changed"] += len(rows)
                    continue
                allowed = supported_show_commands(reader.get("/network-troubleshooting/v1/cx/" + live + "/show-commands"))
                command = COMMAND if COMMAND in allowed else next((c for c in CONFIG_COMMANDS if c in allowed), None)
                if COMMAND not in allowed:
                    counts["command_not_listed"] += len(rows)
                if command is None:
                    counts["no_supported_role_inspection"] += len(rows)
                    continue
                submissions += 1
                counts["running_config_fallback_submissions"] += command in CONFIG_COMMANDS
                response = client.show_vlan_command(live, command)
            except APIError as exc:
                if exc.status in (401, 429):
                    raise
                counts["request_rejected"] += len(rows)
                continue
            except (ValueError, KeyError, RuntimeError, OSError):
                counts["read_unqualified"] += len(rows)
                continue
            if response.get("status") != "completed":
                counts["command_unqualified"] += len(rows)
                continue
            output = extract_command_output(response.get("result"), command)
            for row in rows:
                result = (parse_local_role if command == COMMAND else parse_running_role)(output, row["source"])
                counts[result["status"]] += 1
                if result["status"] == "running_role_observed":
                    name = row["role_vlan_name_review"]
                    counts["running_config_numeric_id_matches"] += result["access_vlan_id"] == name["numeric_wired_access_vlan"]
                    counts["running_config_name_matches"] += bool(result["access_vlan_name"]) and result["access_vlan_name"] == name.get("configured_name")
                    continue
                if result["status"] != "role_observed":
                    continue
                name = row["role_vlan_name_review"]
                counts["numeric_id_matches_wired_field"] += result["access_vlan_id"] == name["numeric_wired_access_vlan"]
                counts["name_matches_generic_field"] += bool(result["access_vlan_name"]) and result["access_vlan_name"] == name.get("configured_name")
                numeric_only = bool(result["access_vlan_id"] and not result["access_vlan_name"] and not result["vlan_group_name"])
                counts["numeric_id_without_name_or_group"] += numeric_only
                counts["matching_wired_id_without_name_or_group"] += numeric_only and result["access_vlan_id"] == name["numeric_wired_access_vlan"]
                counts["both_id_and_name"] += bool(result["access_vlan_id"] and result["access_vlan_name"])
                counts["name_without_numeric_id"] += bool(result["access_vlan_name"] and not result["access_vlan_id"])
    return {"schema": 1, "kind": "anonymous_deployed_port_access_role_evidence",
            "device_contexts_planned": len(by_scope), "observations_planned": sum(map(len, by_scope.values())),
            "outcomes": dict(counts), "logical_discovery_and_command_list_get_attempts": reader.attempted,
            "read_only_troubleshooting_submissions": submissions, "central_mutations": 0,
            "complete": False, "safe_to_apply": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new report filename")
    from .config_app import Workspace, audit_files
    from .review_dispositions import snapshot_binding
    client = None
    try:
        w = Workspace(args.directory)
        files = audit_files(w.directory)
        if not files:
            raise ValueError("No saved capture")
        name = args.snapshot or files[0].name
        bundle = w.reviewed_snapshot(name)
        binding = snapshot_binding(w, name, bundle)
        refs = w.advanced_snapshot(bundle)["references"]
        token = os.getenv("CENTRAL_ACCESS_TOKEN")
        client_id = os.getenv("CENTRAL_CLIENT_ID") or (None if token else getpass.getpass("Central client ID: "))
        secret = os.getenv("CENTRAL_CLIENT_SECRET") or (None if token else getpass.getpass("Central client secret: "))
        client = Central(bundle["region"], token, client_id, secret)
        report = probe(client, bundle, refs)
        if snapshot_binding(w, name, bundle) != binding:
            raise ValueError("Saved capture changed")
        report["same_capture_verified"] = True
        write_private(args.output, report)
        print(json.dumps(report, indent=2))
    except (ValueError, KeyError, TypeError, RuntimeError, OSError):
        parser.exit(1, "Role evidence blocked; verify capture and Central access.\n")
    finally:
        if client is not None:
            client.client_id = client.client_secret = client.token = None


if __name__ == "__main__":
    main()
