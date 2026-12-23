"""Private detailed engineering annexes backed by the same cached assessment.

No raw profile bodies or arbitrary configuration values are exported. Named
identities and scopes remain private customer information. Literal comparisons
are not intended configuration, behavioral equivalence or deployment approval.
"""
import json
from ipaddress import ip_address, ip_interface
import re
from collections import Counter, defaultdict
from pathlib import Path
from .workspace_ui import e, module_label, persona_label
from .customer_assessment import REPORT_CSS, PRINT_CSS
from .central_tool import field_differences, canonical, classify_vlan_difference
from .private_xlsx import workbook
from .dependency_evidence import reference_review, qualified_conditional_role_target
from .variant_review_evidence import expanded_differences, variant_pairs, consistent_count_omission, zero_count_only_omission

# Only explicitly reviewed scalar fields are eligible for literal value output.
# Everything else retains its path, type and comparison state.
VALUE_FIELDS = {"name", "profile-name", "vlan", "vlan-id", "enable", "voice-enable",
                "protocol", "type", "action", "src-role", "dst-role", "role",
                "src-port", "dst-port", "port", "direction", "routing", "is-l3-vlan",
                "access-vlan", "native-vlan", "allowed-vlans", "sequence", "priority",
                "metric", "mode", "vrf", "vrf-forwarding", "ip-version", "family"}
HTML_ROW_LIMIT = 150
WORKBOOK_CELL_LIMIT = 200000


def literal(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def cell(value):
    """Bound oversized Excel strings explicitly, not silently."""
    if value is None:
        return ""
    if type(value) is int:
        return value
    text = str(value)
    return text if len(text.encode("utf-16-le")) <= 60000 else text[:12000] + " [value shortened; inspect saved capture]"


def path_label(path):
    return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in path)


def sensitive_path(path):
    return any(any(marker in str(part).casefold() for marker in ("password","secret","credential","token","private-key","passphrase","psk","community")) for part in path)


def alias_address_value(module, path, value):
    """Expose validated address literals only in the known alias address field."""
    if (module != "aliases" or len(path) != 5 or path[0] != "default-value"
            or type(path[3]) is not int or path[4] != "address" or type(value) is not str):
        return False
    family = {("ipv4-address-type-value", "ipv4-addresses"): 4,
              ("ipv6-address-type-value", "ipv6-addresses"): 6}.get(tuple(path[1:3]))
    if family is None or len(value) > 160:
        return False
    # Interface addresses can include a prefix and IPv6 zone. Preserve the
    # original returned text, not the normalized host/network address.
    candidate = value.strip()
    address, separator, prefix = candidate.partition("/")
    if separator and not re.fullmatch(r"[0-9]{1,3}", prefix):
        return False
    host, zone_separator, zone = address.partition("%")
    if zone_separator and (family != 6 or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,32}", zone)):
        return False
    try:
        parsed = ip_interface(host + separator + prefix) if separator else ip_address(host)
        return parsed.version == family
    except ValueError:
        return False


def system_ipv6_alias_text(module, path, value, body):
    """Show the exact system VLAN IPv6 address field even if syntax is unfamiliar.

    Private annex only. Never expand this exception to arbitrary aliases,
    credentials, other paths, or arbitrary bodies.
    """
    return (module == "aliases" and isinstance(body, dict)
            and body.get("name") == "sys_vlan_1_ipv6"
            and body.get("type") in (None, "ALIAS_IPV6_SYSTEM_VLAN", "ALIAS_IPV6_ADDRESS_TYPE",
                                     "ALIAS_IPV6_ADDRESS", "ALIAS_IPV6_ADDRESSES", "ALIAS_IPV6_LINK_LOCAL_ADDRESS")
            and len(path) == 5 and tuple(path[:3]) == ("default-value", "ipv6-address-type-value", "ipv6-addresses")
            and type(path[3]) is int and path[4] == "address"
            and type(value) is str and 0 < len(value) <= 160 and value.isprintable())


def display_value(diff, side, module=None, body=None):
    if side + "_value" not in diff:
        return "Not returned"
    value = diff[side + "_value"]
    if value is None:
        return "Null"
    path = diff["path"]
    sensitive = sensitive_path(path)
    if path and not sensitive and ((path[-1] in VALUE_FIELDS and type(value) in (str, int, bool, float))
                                   or (tuple(path) in (("igmp", "snooping"), ("mld", "snooping")) and type(value) is bool)
                                   or (module == "server-groups" and tuple(path) == ("servers-count",) and type(value) is int)
                                   or alias_address_value(module, path, value)):
        return literal(value)
    if not sensitive and system_ipv6_alias_text(module, path, value, body):
        if value in ("DHCP", "NO_DHCP"):
            return literal(value) + " [DHCP mode token]"
        return literal(value) + " [address format unverified]"
    if isinstance(value, (list, dict)):
        return f"{type(value).__name__} ({len(value)} items; body omitted)"
    return f"{type(value).__name__} (value omitted)"


def variant_evidence_rows(module, left, right):
    """Preserve omissions as evidence; reveal safe nested scalar observations.

    A documented default is a candidate, never a substitution into a body.
    Keep missing empty containers, ordered arrays and sensitive subtrees intact.
    """
    def expand_missing(diff):
        side = "reference" if diff["kind"] == "missing_local" else "local"
        value = diff.get(side + "_value")
        if (diff["kind"] in ("missing_local", "missing_reference")
                and isinstance(value, dict) and value and not sensitive_path(diff["path"])):
            for key, child in sorted(value.items()):
                yield from expand_missing({"path": [*diff["path"], key],
                                          "kind": diff["kind"], side + "_value": child})
        else:
            yield diff

    for raw in expanded_differences(left, right):
        for diff in expand_missing(raw):
            kind = diff["kind"]
            uncertain = kind in ("missing_local", "missing_reference", "null_vs_value")
            if uncertain:
                classification = "Field omitted; effective value unknown" if kind != "null_vs_value" else "Null versus value; semantics unverified"
                if module == "layer2-vlan":
                    hint = classify_vlan_difference(diff, left, right)
                    classification = {
                        "documented_default_candidate": "Documented default candidate; not verified",
                        "verify_multicast_default": "Multicast state/default unverified",
                        "verify_l3_state": "Verify observed L3 state",
                        "unresolved_alias": "Voice VLAN alias unverified",
                    }.get(hint, classification)
            else:
                classification = "Different returned types" if kind == "type_difference" else "Different returned values"
            values = [display_value(diff, side, module, body) if side + "_value" in diff
                      else "Omitted by API; unknown" for side, body in (("local", left), ("reference", right))]
            yield uncertain, [path_label(diff["path"]), kind, *values, classification]


def variant_conflict_rows(group_id, group):
    """Explain raw collection/keyed conflicts without changing the engine."""
    for observation in group["individual_conflicts"]:
        module = group["module"]
        left = observation.get("collection_body")
        right = observation.get("individual_body")
        base = [group_id, observation.get("persona", group["persona"]),
                observation["scope"], observation["name"]]
        if observation.get("collection_state") == "count_confirmed_absent":
            yield [*base, "Profile identity absent from count-qualified collection",
                   "/", "Profile not observed", "Exact keyed identity observed",
                   "Investigate contradictory identity evidence"]
            continue
        if not isinstance(left, dict) or not isinstance(right, dict):
            yield [*base, "Unqualified conflict", "/", "Body unavailable", "Body unavailable",
                   "Inspect saved response evidence"]
            continue
        if consistent_count_omission(module, observation):
            yield [*base, "Consistent API count omission", "/servers-count",
                   literal(left["servers-count"]), "Omitted by API; unknown",
                   "Count matches the returned server list; remaining bodies match exactly"]
            continue
        if zero_count_only_omission(module, observation):
            yield [*base, "Zero count; membership unverified", "/servers-count",
                   "0", "Omitted by API; unknown",
                   "Only the count differs; neither response returned a server list. Verify intended RADIUS membership; no confirmed empty group or differing configuration."]
            continue
        for _, row in variant_evidence_rows(module, left, right):
            path, _, collection, individual, explanation = row
            yield [*base, "Unresolved response discrepancy", path, collection, individual, explanation]


def assignment_recipient_review(assignment, recipient):
    """Explain projection-only conflicts without changing assignment safety."""
    state = recipient["status"]
    if state != "individual_evidence_conflict":
        return state, "Verify the assigned and effective definitions."
    conflicts = [c for c in (assignment.get("library_individual_conflict"),
                             recipient.get("individual_conflict")) if c is not None]
    if conflicts and all(consistent_count_omission(assignment["module"], c) for c in conflicts):
        return ("Consistent API count omission; raw conflict retained",
                "Collection and keyed bodies match except the count, which agrees with the returned list. Assignment binding and raw conflict safeguards remain unverified.")
    if conflicts and all(consistent_count_omission(assignment["module"], c)
                         or zero_count_only_omission(assignment["module"], c) for c in conflicts):
        return ("Count-only evidence; membership unverified",
                "A zero count without a membership list is not proof of an empty group. Verify intended membership and assignment; raw conflict retained.")
    return state, "Reconcile the actual collection and keyed response differences before changing the assignment."


def row_id(prefix, *parts):
    import hashlib
    return prefix + "-" + hashlib.sha256(canonical(parts).encode()).hexdigest()[:16]


def reference_action_groups(references):
    """Group investigation records without merging identity kinds or evidence contexts.

    The exact per-observation annex remains the source of scope evidence.
    An incoming configuration reference is not proof of traffic or deployment.
    """
    incoming = defaultdict(set)
    template_incoming = defaultdict(set)
    template_definitions = defaultdict(set)
    for r in references:
        if (r.get("status") in ("observed", "definition_observed")
                and r.get("source_module") == "ethernet-interfaces"
                and r.get("target_module") == "ap-port-profiles"
                and tuple(r.get("path", ())) == ("ap-profile",)
                and r.get("target") is not None
                and r.get("source_view") == "effective"
                and r.get("source_scope_kind") == "device"
                and not r.get("collection_conflict")
                and not r.get("source_body_conflict") and not r.get("target_body_conflict")):
            incoming[r.get("persona"), r.get("scope"), r["target"]].add(r["source"])
        path = tuple(r.get("path", ()))
        if (r.get("status") in ("observed", "definition_observed")
                and r.get("source_module") == "interface-profiles"
                and r.get("target_module") == "ap-port-profiles"
                and (path == ("ap", "uplink-port-profile") or
                     (len(path) == 4 and path[:2] == ("ap", "ap-downlink-port-map")
                      and type(path[2]) is int and path[3] == "port-profile"))
                and r.get("target") is not None
                and not r.get("collection_conflict")
                and not r.get("source_body_conflict") and not r.get("target_body_conflict")):
            if r.get("source_view") == "effective" and r.get("source_scope_kind") == "device":
                template_incoming[r.get("persona"), r.get("scope"), r["target"]].add((r["source"], path))
            elif r.get("source_view") in ("library", "saved"):
                template_definitions[r["target"]].add((r.get("persona"), r.get("scope"), r["source"], path))

    groups = {}
    membership = {}
    for i, r in enumerate(references):
        if r.get("source_evidence") != "nac_enforcement" and r["status"] in ("observed", "definition_observed"):
            continue
        category, contextual, action = reference_review(r)
        if contextual:
            continue
        target = r.get("target")
        name = (r.get("role_vlan_name_review") or {}).get("configured_name")
        if target is not None:
            kind, value = "Exact identity", target
        elif r.get("target_member_ranges"):
            kind, value = "VLAN intervals", literal(r["target_member_ranges"])
        elif isinstance(name, str) and name:
            kind, value = "Configured name", name
        else:
            kind, value = "Unqualified identity", ""
        # Unknown values and conditional policy decisions must not become
        # shared target defects merely because their module and path match.
        boundary = (r.get("persona"), r.get("scope"), r.get("source_view"), r.get("source")) if (
            kind == "Unqualified identity" or category == "Conditional NAC") else ()
        key = (category, r["source_module"], tuple(r.get("path", ())),
               r["target_module"], kind, value, boundary)
        if key not in groups:
            groups[key] = {"id": row_id("RG", *key), "rows": 0, "devices": set(),
                           "sources": set(), "definitions": 0, "ports": set(),
                           "settings": set(), "templates": set(), "template_definitions": set(), "action": action}
        group = groups[key]
        group["rows"] += 1
        group["sources"].add(r["source"])
        membership[i] = group["id"]
        if r.get("source_view") == "effective" and r.get("source_scope_kind") == "device":
            group["devices"].add((r.get("persona"), r.get("scope")))
            if r["source_module"] == "ap-port-profiles":
                for port in incoming[r.get("persona"), r.get("scope"), r["source"]]:
                    group["ports"].add((r.get("persona"), r.get("scope"), port))
                for template, mapping in template_incoming[r.get("persona"), r.get("scope"), r["source"]]:
                    group["templates"].add((r.get("persona"), r.get("scope"), template, mapping))
        elif r.get("source_view") in ("library", "saved"):
            group["definitions"] += 1
        if r["source_module"] == "ap-port-profiles":
            group["template_definitions"].update(template_definitions[r["source"]])
            enabled = r.get("ap_port_enable")
            group["settings"].add(" / ".join((
                "Enabled" if enabled is True else "Disabled" if enabled is False else "Enable not returned",
                r.get("ap_port_interface_mode", "Interface mode unknown"),
                r.get("ap_port_forward_mode", "Forwarding mode unknown"))))
    output = []
    for key, group in sorted(groups.items(), key=lambda item: (-item[1]["rows"], canonical(item[0]))):
        category, source_module, path, target_module, kind, value, _ = key
        action = group["action"]
        if source_module == "ap-port-profiles" and target_module == "layer2-vlan" and path == ("switchport", "access-vlan"):
            action = ("Check direct Ethernet and interface-profile mappings, enable state and forwarding mode. "
                      "For bridged traffic verify the upstream switch VLAN; for tunneled traffic verify the gateway scope. "
                      "Missing attachment evidence is not proof that the profile is unused.")
        output.append([group["id"], category, source_module, path_label(path), target_module, kind, value,
                       group["rows"], len(group["devices"]), group["definitions"],
                       "; ".join(sorted(group["sources"])), "; ".join(sorted(group["settings"])),
                       len(group["ports"]) if source_module == "ap-port-profiles" else "", action,
                       len(group["templates"]) if source_module == "ap-port-profiles" else "",
                       len(group["template_definitions"]) if source_module == "ap-port-profiles" else ""])
    return output, membership


def detailed_sections(workspace, bundle):
    engineering = workspace.advanced_snapshot(bundle)
    findings = workspace.consolidation_snapshot(bundle)
    variants = workspace.policy_snapshot(bundle, "variants")
    rules = workspace.policy_snapshot(bundle, "rules")
    assignments = workspace.assignment_snapshot(bundle)
    collisions = workspace.identity_snapshot(bundle)
    vg, vm, vd, cg, cs, ld, ports, refs, contexts, ag, nc, pr, ve, vc = ([] for _ in range(14))
    for group in variants:
        gid = row_id("PV", group["persona"], group["module"], group["identity"])
        cross = group.get("comparison_kind") == "cross_function"
        vc.extend(variant_conflict_rows(gid, group))
        vg.append([gid, group["module"], group["identity"], group["persona"], group["status"],
                   len(group["variants"]), group["present_count"], len(group["absent"]), len(group["unknown"]),
                   len(group["individual_conflicts"]),
                   "Review function-specific applicability; do not merge across functions." if cross else
                   "Review explicit returned differences separately from missing or null field evidence."])
        for n, variant in enumerate(group["variants"], 1):
            for device in variant["devices"]:
                vm.append([gid, n, device.get("persona", variant.get("persona", group["persona"])),
                           "device", device["scope"], device["name"], "body observed"])
        for key, state in (("absent", "count-confirmed absence"), ("unknown", "unknown"),
                           ("individual_conflicts", "contradictory individual evidence")):
            for device in group[key]:
                label = state
                if key == "individual_conflicts":
                    if consistent_count_omission(group["module"], device):
                        label = "Consistent count omission; raw conflict retained"
                    elif zero_count_only_omission(group["module"], device):
                        label = "Zero count; membership unverified; raw conflict retained"
                vm.append([gid, "", device.get("persona", group["persona"]), "device", device["scope"],
                           device["name"], label])
        for kind, members in group.get("membership_distribution", {}).items():
            for member in members:
                for n in member["variant_numbers"]:
                    vm.append([gid, n, group["persona"], kind, member["scope"], member["name"],
                               "membership unknown" if member["scope"] is None else "observed member scope"])
        for left, right in variant_pairs(group):
            for uncertain, evidence in variant_evidence_rows(group["module"],
                    group["variants"][left-1]["body"], group["variants"][right-1]["body"]):
                (ve if uncertain else vd).append([gid, left, right, *evidence])
    actions = {"remove_override": "Matching local overrides", "promote_local": "Repeated local profiles",
               "reuse_library": "Matching Library profiles"}
    for f in findings:
        if f["action"] not in actions:
            continue
        gid = f["id"]
        cg.append([gid, actions[f["action"]], f["persona"], f["module"], f["identity"], len(f["sources"]),
                   "Preview eligible" if f.get("preview_selectable") else "Preview blocked",
                   "; ".join(f.get("blockers", [])), "; ".join(f.get("steps", []))])
        for source in f["sources"]:
            cs.append([gid, f["persona"], source["kind"], source["scope"], source["name"], "local source", source["status"]])
        for state, devices in f.get("observed_devices", {}).items():
            for device in devices:
                cs.append([gid, f["persona"], "device", device["scope"], device["name"], "effective observation", state])
        for source in f.get("scope_references", []):
            cs.append([gid, f["persona"], source["kind"], source["scope"], source["name"], "ancestor observation", source["effective"]])
    for g in engineering["library_duplicates"]:
        gid = row_id("LD", g["module"], *g["identities"])
        for identity in g["identities"]:
            u = g["usage"][identity]
            ld.append([gid, g["module"], identity, "Suggested retained name" if identity == g["suggested_keep"] else "Review alternative",
                       u["assignment_count"], u["reference_count"], len(u["shared_devices"]), len(u["unknown_devices"]),
                       g["recommendation"]])
    for g in engineering["port_groups"]:
        gid = row_id("PG", g["persona"], *sorted((p["scope"],p["port"]) for p in g["ports"]))
        for p in g["ports"]:
            ports.append([gid, g["persona"], p["device"], p["scope"], p["port"],
                          ", ".join(m["identity"] for m in g["matching_library_profiles"]),
                          ", ".join(g["unsupported_fields"]), "Contradictory evidence" if p.get("individual_conflicts") else "Review",
                          g["recommendation"], "; ".join(g["blockers"])])
    reference_actions, reference_membership = reference_action_groups(engineering["references"])
    for i, r in enumerate(engineering["references"]):
        conditional = r.get("source_evidence") == "nac_enforcement"
        if not conditional and r["status"] in ("observed", "definition_observed"):
            continue
        category, context_only, action = reference_review(r)
        target = r.get("target")
        if target is None and r.get("target_member_ranges"):
            target = literal(r["target_member_ranges"])
        name_review = r.get("role_vlan_name_review") or {}
        if target is None and name_review.get("configured_name"):
            target = name_review["configured_name"]
        alternatives = []
        for o in r.get("target_alternative_observations", []):
            alternatives.append(" / ".join(str(o.get(k, "")) for k in ("context", "persona", "scope", "status")))
        for o in name_review.get("observations", []):
            alternatives.append(" / ".join(str(o.get(k, "")) for k in ("context", "persona", "scope", "vlan_id", "status")))
        for o in name_review.get("named_vlan_observations", []):
            alternatives.append(" / ".join(str(o.get(k, "")) for k in ("context", "persona", "scope", "profile", "status")))
        for o in name_review.get("operational_name_observations", []):
            alternatives.append(" / ".join(str(o.get(k, "")) for k in ("context", "persona", "scope", "vlan_id", "status")))
        if name_review.get("gateway_vlan_selector") is not None:
            alternatives.append("Gateway VLAN selector / " + name_review["gateway_vlan_selector"])
        if name_review.get("gateway_access_vlan_id") is not None:
            alternatives.append("Explicit gateway access VLAN ID / " + name_review["gateway_access_vlan_id"])
        if name_review.get("numeric_access_vlan") is not None:
            alternatives.append("Explicit sibling access VLAN ID / " + name_review["numeric_access_vlan"])
        if name_review.get("numeric_wired_access_vlan") is not None:
            alternatives.append("Explicit wired access VLAN ID / " + name_review["numeric_wired_access_vlan"])
        if name_review.get("wired_numeric_target_name") is not None:
            alternatives.append("Exact wired VLAN configuration name / " + name_review["wired_numeric_target_name"])
        for o in r.get("default_gateway_role_context", []):
            alternatives.append("WLAN role reference / " + " / ".join(str(o.get(k, "")) for k in ("persona", "scope", "profile", "view", "field")))
        if conditional:
            def enable_label(value):
                return "Enabled" if value is True else "Disabled" if value is False else "Not returned or unqualified"
            alternatives.append("NAC policy: " + enable_label(r.get("policy_enabled")))
            alternatives.append("NAC rule: " + (enable_label(r.get("rule_enabled"))
                if r.get("rule_index") is not None else "Default enforcement"))
            alternatives.append("Literal source attributes: " + ("Qualified" if r.get("nac_source_attributes_qualified") is True else "Unqualified"))
            alternatives.append("Default enforcement profile: " + r.get("nac_default_profile_state", "unknown"))
            alternatives.append("Combined candidate attributes: " + ("Qualified" if r.get("enforcement_qualified") is True else "Unqualified"))
            visibility = r.get("nac_target_visibility") or {}
            alternatives.append("Library target: " + visibility.get("library_status", "unverified"))
            states = visibility.get("device_states") or {}
            alternatives.append("Device target visibility: " + (", ".join(
                f"{state}: {count}" for state, count in sorted(states.items())) if states else "No device observations"))
            alternatives.append("Literal role target identity: " + ("Qualified" if qualified_conditional_role_target(r) else "Unqualified"))
            alternatives.append("Actual authorization: unverified")
        conflicts = []
        for key in ("source_conflict_kind", "target_conflict_kind", "source_collection_ambiguous",
                    "target_collection_ambiguous", "scope_identity_ambiguous", "source_body_conflict",
                    "target_body_conflict"):
            if r.get(key):
                conflicts.append(f"{key}: {r[key]}")
        row = [category, r["persona"], r.get("device", ""), r["scope"], r.get("source_view", ""),
               r["source_module"], r["source"], path_label(r.get("path", [])), r["target_module"], target,
               r["status"], r.get("target_evidence", ""), r.get("reference_semantics", "") + ((" / interface-mode: " + r["ap_port_interface_mode"]) if r.get("ap_port_interface_mode") in ("ACCESS", "TRUNK") else ""),
               r.get("target_individual_status", "not_requested"), "; ".join(sorted(set(alternatives))),
               "; ".join(conflicts), name_review.get("status", ""), action, reference_membership.get(i, "")]
        (contexts if context_only else refs).append(row)
    for worklist in (refs, contexts):
        worklist.sort(key=lambda r: (r[0] != "Conflicting evidence", r[0], str(r[5]), str(r[6]), str(r[3])))
    reference_headers = ["Review category","Function","Device","Scope ID","View","Source module",
                         "Source profile","Field path","Target module","Target identity or range",
                         "Graph status","Target evidence","Reference semantics","Individual target status",
                         "Related target observations (context / function / scope / status)",
                         "Conflict details","VLAN name review","Recommended review","Investigation ID"]
    def reference_counts(rows):
        return "; ".join(f"{name}: {count:,}" for name, count in sorted(Counter(r[0] for r in rows).items()))
    for a in assignments["rows"]:
        if not a["scope_resolved"]:
            ag.append([a["persona"], a["module"], a["identity"], a["scope"], a["scope_name"], "", "",
                       a["scope_resolution"], "Resolve exact scope and intended recipients.", a["scope_resolution"]])
        for d in a["recipients"]:
            if d["status"] != "matching_shared":
                category, action = assignment_recipient_review(a, d)
                ag.append([a["persona"], a["module"], a["identity"], a["scope"], a["scope_name"],
                           d["scope"], d["device"], category, action, d["status"]])
    for g in collisions:
        gid = row_id("NC", g["module"], *g["identities"])
        for r in g["observations"]:
            nc.append([gid, g["module"], r["identity"], r["persona"], r["scope"], r["scope_name"], r["view"],
                       g["relationship"], "", "Preserve exact identities; investigate similar names."])
        for r in g["unresolved_individual_responses"]:
            nc.append([gid, g["module"], r["requested_identity"], r["persona"], r["scope"], r["scope_name"], r["view"],
                       r["relationship"], r["returned_identity"], "Resolve requested and returned identity mismatch."])
    for r in rules:
        if not r["findings"] and not r["unsupported_rules"] and r["status"] not in ("rule_schema_unqualified","individual_evidence_conflict","ambiguous_collection"):
            continue
        locations = r.get("locations", [])
        for location in locations or [{}]:
            base = [r["persona"], r["module"], r["identity"], location.get("scope"), location.get("name"), r["status"]]
            pr.append([*base, "Group summary", "", "", r["rules"], r["unsupported_rules"], len(r["findings"]),
                       "Comparison truncated" if r.get("truncated") else "Inspect captured evidence; no enforcement verdict."])
            for candidate in r["findings"]:
                pr.append([*base, candidate.get("status", "Review candidate"),
                           candidate.get("earlier_position", candidate.get("earlier_index")),
                           candidate.get("later_position", candidate.get("later_index")),
                           "", "", "", "Review literal rule relationship and action evidence before changing rule order."])
            for reason, count in sorted(r.get("unsupported_reasons", {}).items()):
                if count:
                    pr.append([*base, reason, "", "", "", count, "", "Qualify the unsupported rule evidence."])
    sections = [
        ("Policy variants", "Divergent policy variants", "One row per observed same-name body group, including evidence-only omissions and cross-function comparisons. Review the evidence classification before treating a group as divergent settings. Variant 1 is not the desired configuration.",
         ["Group ID","Module","Profile","Function","Evidence","Variants","Observed device pairs","Count-confirmed absent","Unknown","Raw response conflicts","Recommended review"], vg),
        ("Variant members", "Variant membership", "Join by group ID and variant number. Absence, unknown and conflicting observations are separate; ancestor rows show membership distribution, not deployment.",
         ["Group ID","Variant","Function","Scope kind","Scope ID","Scope or device","Evidence"], vm),
        ("Variant differences", "Explicit returned field differences", "Both variants returned non-null values. Differences are literal, not proof of different behavior. Arrays compare literal positions; sensitive values remain masked.",
         ["Group ID","Left variant","Right variant","Field path (JSON pointer)","Difference","Left observation","Right observation","Interpretation"], vd),
        ("Variant field evidence", "Omitted or null variant fields", "These are evidence gaps, not confirmed configuration discrepancies. Documented VLAN defaults are candidates only; IGMP and MLD require independent state evidence. Nested object fields are shown when safe. No missing value is substituted.",
         ["Group ID","Left variant","Right variant","Field path (JSON pointer)","Difference","Left observation","Right observation","Interpretation"], ve),
        ("Variant conflicts", "Collection versus keyed response evidence", "Exact per-device discrepancies. A consistent servers-count omission is a qualified API representation difference. A zero count without a server list is incomplete membership evidence, not confirmed emptiness or a configuration discrepancy. Raw conflict exclusions and safety safeguards remain unchanged.",
         ["Group ID","Function","Scope ID","Device","Evidence classification","Field path","Collection response","Keyed response","Interpretation"], vc),
        ("Consolidation", "Local profile consolidation", "Three existing optimization categories, one row per review proposal. Preview eligibility is not change approval.",
         ["Proposal ID","Opportunity","Function","Module","Profile","Local copies","Preview evidence","Blockers","Next steps"], cg),
        ("Source context", "Consolidation sources and visibility", "Join by proposal ID. Effective visibility is not proof of actual usage.",
         ["Proposal ID","Function","Scope kind","Scope ID","Scope or device","Context","Evidence"], cs),
        ("Library duplicates", "Duplicate Library definitions", "One row per exact name in a duplicate group. Usage counts are captured lower bounds; a suggested name is not authorized retention or deletion.",
         ["Group ID","Module","Profile","Candidate","Assignment count","Reference count","Shared device observations","Unknown devices","Recommended review"], ld),
        ("Repeated ports", "Repeated port settings", "One row per port in an existing group. Preserve port identities and review hardware, dependencies and lab evidence.",
         ["Group ID","Function","Device","Scope ID","Port","Matching Library profiles","Unsupported fields","Evidence","Recommended review","Blockers"], ports),
        ("Reference actions", "Grouped reference investigations", "Grouped by exact source field, target identity and evidence category. Counts are observations, not broken configurations. Device contexts, explicit Ethernet-port references and interface-profile template mappings are distinct. A template mapping does not prove a physical port binding, and a zero count does not prove non-use. Join the investigation ID to the full reference evidence table.",
         ["Investigation ID","Review category","Source module","Field path","Target module","Identity kind","Target","Observations","Device contexts","Definition observations","Source profiles","AP profile settings","Observed port references","Recommended action","Effective template mappings","Template definition mappings"], reference_actions),
        ("Reference gaps", "Reference evidence requiring investigation", "One row per graph observation, not a unique defect. Count-confirmed absence is limited to the captured view. Conditional NAC is not an authorization outcome. " + reference_counts(refs),
         reference_headers, refs),
        ("Reference context", "References with positive contextual evidence", "Separate review of positive target evidence, documented field applicability, literal allowed ranges and qualified API representation differences. Allowed ranges do not require a VLAN definition for every member. Related-scope evidence does not establish effective binding or forwarding. Original graph status and removal safeguards are unchanged. " + reference_counts(contexts),
         reference_headers, contexts),
        ("Assignment gaps", "Assignments requiring review", "Unresolved scope and non-matching recipient observations are distinct rows, not unique assignment counts. Exact count omissions have a separate review label; original assignment evidence and safety checks remain unchanged.",
         ["Function","Module","Profile","Assignment scope ID","Assignment scope","Recipient scope ID","Recipient","Evidence","Recommended review","Raw evidence status"], ag),
        ("Name collisions", "Similar profile identities", "Exact strings are retained. Similar spelling is not alias equivalence.",
         ["Group ID","Module","Profile","Function","Scope ID","Scope","View","Evidence","Returned identity","Recommended review"], nc),
        ("Policy rules", "Policy rule evidence requiring review", "Summary and actual candidate rule positions per captured location. Positions and indices retain the review engine’s reported values; counts can repeat across locations. Truncated comparisons remain identified.",
         ["Function","Module","Profile","Scope ID","Scope","Evidence","Finding","Earlier position/index","Later position/index","Rules","Unsupported rules","Review candidates","Recommended review"], pr),
    ]
    return [(name,title,note,headers,[[cell(v) for v in row] for row in rows]) for name,title,note,headers,rows in sections]


def workbook_parts(sections, captured_at):
    """Keep all rows in bounded workbooks; repeat headers when a table is split."""
    overview = [["Capture", captured_at or "Unknown", "Private saved configuration evidence"],
                ["Use", "Engineering review only", "No deployment approval; counts overlap"]]
    overview.extend([name, len(rows), note] for name,_,note,_,rows in sections)
    sheets = [("Overview", ["Section","Rows or value","Interpretation"], overview)]
    parts = []
    used = sum(len(h)*(len(r)+1) for _,h,r in sheets)
    for name,_,_,headers,rows in sections:
        capacity = max(1, WORKBOOK_CELL_LIMIT//len(headers)-1)
        for offset in range(0, max(1,len(rows)), capacity):
            chunk = rows[offset:offset+capacity]
            needed = len(headers)*(len(chunk)+1)
            if sheets and (len(sheets)>=12 or used+needed>WORKBOOK_CELL_LIMIT):
                parts.append(sheets)
                sheets, used = [], 0
            sheets.append((name, headers, chunk))
            used += needed
    if sheets:
        parts.append(sheets)
    return parts


def variant_cards(sections):
    """Prioritize returned differences; collapse uncertainty-only groups."""
    groups, members, differences, omissions = (sections[i][-1] for i in range(4))
    by_member, by_diff, by_omission = defaultdict(list), defaultdict(list), defaultdict(list)
    by_conflict = defaultdict(list)
    for row in next((s[-1] for s in sections if s[0] == "Variant conflicts"), []):
        by_conflict[row[0]].append(row)
    def conflict_counts(g):
        rows = by_conflict[g[0]]
        projected = {(r[1], r[2]) for r in rows if r[4] == "Consistent API count omission"}
        zero = {(r[1], r[2]) for r in rows if r[4] == "Zero count; membership unverified"}
        other = {(r[1], r[2]) for r in rows if r[4] not in ("Consistent API count omission", "Zero count; membership unverified")}
        return len(projected - other - zero), max(0, g[9] - len((projected | zero) - other)), len(zero - other - projected)

    for row in members:
        if row[3] == "device":
            by_member[row[0]].append(row)
    for row in differences:
        by_diff[row[0]].append(row)
    for row in omissions:
        by_omission[row[0]].append(row)

    def field_rows(rows, limit=8):
        result = ""
        for row in rows[:limit]:
            result += '<div class="variant-diff"><strong>'+e(row[3])+'</strong><small>Variant '+e(row[1])+' vs '+e(row[2])+' · '+e(row[7])+'</small><div class="variant-values"><span>'+e(row[5])+'</span><span>'+e(row[6])+'</span></div></div>'
        if len(rows) > limit:
            result += '<p class="report-muted">Additional '+str(len(rows)-limit)+' rows in Excel.</p>'
        return result

    def render_card(g, collapsed=False):
        gid,module,identity,persona,status,number,present,absent,unknown,conflicts,recommendation = g
        explicit, omitted = by_diff[gid], by_omission[gid]
        projection_count, unresolved_count, zero_count = conflict_counts(g)
        heading = '<div class="variant-heading"><div><small>'+e(module_label(module))+' on '+e(persona_label(persona))+'</small><h3>'+e(identity)+'</h3></div><span class="variant-count">'+e(str(number)+' comparable bodies' if number else 'No comparable bodies')+'</span></div>'
        totals = '<p><strong>'+e(len(explicit))+'</strong> returned field differences · '+e(len(omitted))+' omitted/null fields · '+e(unresolved_count)+' unresolved conflicts · '+e(projection_count)+' consistent count omissions · '+e(zero_count)+' zero-count membership gaps</p>'
        body = '<div class="variant-card">'
        if collapsed:
            body += '<details class="variant-evidence-only"><summary>'+e(module_label(module))+' '+e(identity)+' on '+e(persona_label(persona))+' · '+e(len(omitted))+' omitted/null fields · '+e(projection_count)+' count omissions · '+e(zero_count)+' zero-count membership gaps</summary>'
        body += heading + totals
        body += '<p class="report-muted">'+e(gid)+' · '+e(status.replace("_"," "))+' · '+e(present)+' observed device pairs · '+e(absent)+' absent · '+e(unknown)+' unknown</p>'
        body += '<div class="variant-grid"><div><h4>Device observations</h4>'
        for row in by_member[gid][:12]:
            body += '<div class="variant-member"><span>'+e("Variant "+str(row[1]) if row[1]!="" else row[6])+'</span><strong>'+e(row[5])+'</strong><small>'+e(persona_label(row[2]))+'</small></div>'
        if len(by_member[gid])>12:
            body += '<p class="report-muted">Additional '+str(len(by_member[gid])-12)+' device observations in Excel.</p>'
        body += '</div><div><h4>Explicit returned differences</h4>'
        if number < 2:
            body += '<p>No comparable variant pair. Inspect collection versus keyed response evidence below.</p>'
        else:
            body += field_rows(explicit) if explicit else '<p>No differing non-null returned values in the compared pairs. This does not establish behavioral equality.</p>'
        if by_conflict[gid]:
            body += '<h4>Collection versus keyed responses</h4>'
            if zero_count:
                body += '<p class="report-muted">Zero reported count without a server list is incomplete membership evidence, not a confirmed configuration difference. Raw conflict exclusions remain in effect.</p>'
            if projection_count:
                body += '<p class="report-muted">Consistent count omissions are API representation differences. Raw conflict exclusions remain in effect.</p>'
            for row in by_conflict[gid][:8]:
                body += '<div class="variant-diff"><strong>'+e(row[3])+' · '+e(row[5])+'</strong><small>'+e(row[4])+' · '+e(row[8])+'</small><div class="variant-values"><span>Collection: '+e(row[6])+'</span><span>Keyed: '+e(row[7])+'</span></div></div>'
            if len(by_conflict[gid])>8:
                body += '<p class="report-muted">Additional '+str(len(by_conflict[gid])-8)+' response evidence rows in Excel.</p>'
        if omitted:
            counts = Counter(row[7] for row in omitted)
            body += '<details class="variant-omissions"><summary>'+str(len(omitted))+' omitted or null fields</summary><p class="report-muted">'+e("; ".join(f"{n} × {reason}" for reason,n in sorted(counts.items())))+'</p>'+field_rows(omitted)+'</details>'
        body += '</div></div><p class="report-muted">'+e(recommendation)+'</p>'
        return body+('</details>' if collapsed else '')+'</div>'

    review = [g for g in groups if by_diff[g[0]] or conflict_counts(g)[1]]
    uncertain = [g for g in groups if not by_diff[g[0]] and not conflict_counts(g)[1]]
    body = '<section class="customer-section"><h2>Policy variant profiles</h2><p class="report-muted">Returned differences are shown first. Missing or null fields alone do not prove a configuration discrepancy. Cross-function comparisons require separate applicability review. Full membership and evidence are in Excel.</p>'
    body += '<p><strong>'+str(len(review))+'</strong> groups with returned differences or unresolved conflicts · <strong>'+str(len(uncertain))+'</strong> evidence-only groups</p>'
    for g in review[:30]:
        body += render_card(g)
    if len(review)>30:
        body += '<p class="report-notice">Additional '+str(len(review)-30)+' groups with returned differences or conflicts in Excel.</p>'
    if uncertain:
        body += '<details class="variant-evidence-only"><summary>Evidence-only variant groups ('+str(len(uncertain))+')</summary><p class="report-muted">Expand to inspect omitted fields, default candidates and count-only API evidence. No comparable pair does not establish equality.</p>'
        for g in uncertain[:30]:
            body += render_card(g, collapsed=True)
        if len(uncertain)>30:
            body += '<p class="report-notice">Additional '+str(len(uncertain)-30)+' evidence-only groups in Excel.</p>'
        body += '</details>'
    if not groups:
        body += '<p>No observed variant groups in this capture; not proof of uniform behavior.</p>'
    return body+'</section>'


def detailed_html(sections, captured_at, filenames):
    body = '<article class="customer-report"><div class="report-actions"><button type="button" onclick="window.print()">Print / save PDF</button></div>'
    body += '<header class="customer-masthead"><h1>Detailed configuration assessment</h1><p>Every finding with the profiles, scopes and settings it affects. Contains private customer data.</p><small>Capture: '+e(captured_at or "Unknown")+'</small></header>'
    body += '<section class="customer-section"><h2>Review index</h2><p>This private annex includes real profile and device names. Share only with authorized recipients. No raw profile bodies or arbitrary field values are exported. Findings are evidence, not deployment approval.</p><p>HTML displays the first '+str(HTML_ROW_LIMIT)+' rows per table. All rows are in the Excel annex'+('es' if len(filenames)>1 else '')+'. Oversized text cells are marked if shortened.</p>'
    body += '<p>Excel: '+', '.join('<a href="'+e(name)+'">'+e(name)+'</a>' for name in filenames)+'</p><div class="detail-index">'
    for i,(_,title,_,_,rows) in enumerate(sections):
        body += f'<a href="#detail-{i}"><strong>{len(rows):,}</strong><span>{e(title)}</span></a>'
    body += '</div></section>' + variant_cards(sections)
    for i,(_,title,note,headers,rows) in enumerate(sections):
        body += f'<section class="customer-section" id="detail-{i}"><h2>{e(title)} <small>({len(rows):,} rows)</small></h2><p class="report-muted">{e(note)}</p>'
        if not rows:
            body += '<p>No observations in this category in the saved capture. Not proof of absence.</p></section>'
            continue
        if len(rows)>HTML_ROW_LIMIT:
            body += f'<p class="report-notice">Showing {HTML_ROW_LIMIT:,} of {len(rows):,} rows. See Excel for the complete table.</p>'
        body += (f'<div class="detail-filter" hidden><label for="filter-{i}">Search this displayed table</label>'
                 f'<input id="filter-{i}" type="search" autocomplete="off" placeholder="Search any displayed column">'
                 f'<span role="status" aria-live="polite">{min(len(rows), HTML_ROW_LIMIT):,} displayed rows</span></div>')
        body += '<div class="detail-table-scroll"><table class="detail-table"><thead><tr>'+''.join('<th scope="col">'+e(h)+'</th>' for h in headers)+'</tr></thead><tbody>'
        for row in rows[:HTML_ROW_LIMIT]:
            body += '<tr>'+''.join('<td>'+e(v)+'</td>' for v in row)+'</tr>'
        body += '</tbody></table></div></section>'
    body += '</article>'
    return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Detailed configuration assessment</title><style>'+REPORT_CSS+PRINT_CSS+DETAIL_CSS+'</style></head><body class="standalone-report"><main>'+body+'</main><script>'+DETAIL_SCRIPT+'</script></body></html>'


DETAIL_SCRIPT = """
document.querySelectorAll('.detail-filter').forEach(function (bar) {
    const input = bar.querySelector('input');
    const status = bar.querySelector('[role="status"]');
    const rows = Array.from(bar.nextElementSibling.querySelectorAll('tbody tr'));
    const texts = rows.map(row => row.textContent.toLowerCase());
    input.addEventListener('input', function () {
        const query = input.value.trim().toLowerCase();
        let visible = 0;
        rows.forEach(function (row, index) {
            const match = texts[index].includes(query);
            row.classList.toggle('detail-filtered', !match);
            if (match) visible++;
        });
        status.textContent = visible + ' of ' + rows.length + ' displayed rows';
    });
    bar.hidden = false;
});
"""


DETAIL_CSS = """
.standalone-report main { max-width:1440px; }
.detail-index { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr)); gap:0 28px; }
.detail-index a { display:flex; align-items:center; gap:12px; text-decoration:none; color:var(--r-ink); padding:8px 0; border-bottom:1px solid var(--r-border); align-items:baseline; }
.detail-index a:hover span { color:var(--r-accent); text-decoration:underline; }
.detail-index strong { min-width:48px; text-align:right; font:600 18px/1.3 var(--r-label); font-variant-numeric:tabular-nums; }
.customer-report h2 small { font-size:13px; font-weight:normal; color:#566171; }
.variant-card { border-top:1px solid var(--r-border); padding:16px 0; margin:14px 0 0; }
.variant-heading { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; }
.variant-heading>div { min-width:0; overflow-wrap:anywhere; }
.variant-heading h3 { font-size:19px; margin:3px 0; overflow-wrap:anywhere; }
.variant-heading small { color:#566171; }
.variant-count { color:#8a2768; background:#f8edf4; border-radius:5px; padding:6px 10px; white-space:nowrap; }
.variant-grid { display:grid; grid-template-columns:1fr 1.4fr; gap:20px; }
.variant-grid>div { min-width:0; }
.variant-grid h4 { margin:8px 0; color:#1c2430; }
.variant-member,.variant-diff { border-bottom:1px solid var(--r-border); padding:8px 0; font-size:12px; overflow-wrap:anywhere; }
.variant-member { display:grid; grid-template-columns:1fr 1.5fr; gap:4px; }
.variant-member small { grid-column:2; color:#566171; }
.variant-member span,.variant-diff small { color:#566171; }
.variant-diff small { display:block; margin:3px 0; }
.variant-values { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:6px; }
.variant-values span { min-width:0; overflow-wrap:anywhere; padding:5px; background:#fcf0d8; border-left:2px solid #855310; }
.variant-values span+span { background:#f8edf4; border-left-color:#8a2768; }
.variant-omissions,.variant-evidence-only { margin:10px 0; }
.variant-omissions summary,.variant-evidence-only summary { cursor:pointer; font-weight:600; color:#566171; padding:6px; }
.variant-omissions .variant-values span { background:#edf2f7; border-left-color:#94a3b8; }
@media(max-width:700px) { .variant-grid { grid-template-columns:1fr; } }
@media print { .variant-member,.variant-diff { break-inside:avoid; } }
.detail-filter:not([hidden]) { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin:10px 0; font-size:13px; }
.detail-filter input { min-width:0; max-width:100%; flex:1 1 200px; border:1px solid #7c8797; border-radius:5px; padding:7px 10px; color:#1c2430; background:white; }
.detail-filter span { color:#566171; font-variant-numeric:tabular-nums; }
.detail-filtered { display:none; }
.detail-table-scroll { overflow-x:auto; }
.detail-table { border-collapse:collapse; width:100%; font-size:12px; table-layout:auto; }
.detail-table th { background:#f1f3f6; color:var(--r-ink); text-align:left; font-weight:600; border-bottom:1px solid #7c8797; }
.detail-table td,.detail-table th { padding:9px; vertical-align:top; border-bottom:1px solid #d9dee5; overflow-wrap:anywhere; min-width:80px; }
.detail-table td:first-child { font-weight:600; }
@media print { .detail-filter { display:none !important; } .detail-filtered { display:table-row !important; } .detail-table-scroll { overflow:visible; } .detail-table { table-layout:fixed; font-size:7pt; } .detail-table td,.detail-table th { padding:3px; min-width:0; } .detail-table thead { display:table-header-group; } @page { size:A4 landscape; } }
"""


def write_detailed_exports(workspace, bundle, directory):
    from .central_tool import write_private_text
    from .private_xlsx import write_private_workbook
    sections = detailed_sections(workspace, bundle)
    parts = workbook_parts(sections, bundle.get("captured_at"))
    filenames = ["engineering-assessment.xlsx"] if len(parts)==1 else [f"engineering-assessment-{i:02}.xlsx" for i in range(1,len(parts)+1)]
    for filename,sheets in zip(filenames,parts):
        write_private_workbook(Path(directory) / filename, workbook(sheets, customer=True))
    write_private_text(Path(directory) / "engineering-assessment.html",
                       detailed_html(sections, bundle.get("captured_at"), filenames))
    return {"detailed_html_written": True, "detailed_workbooks_written": len(parts),
            "detailed_tables": len(sections), "detailed_rows": sum(len(r) for _,_,_,_,r in sections)}
