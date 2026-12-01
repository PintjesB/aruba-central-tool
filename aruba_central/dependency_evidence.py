"""Qualify captured reference edges without guessing reference semantics."""
from .central_tool import canonical, profile_body


REFERENCE_ALTERNATIVE_CONTEXTS = ("library_definition", "other_function_same_scope", "same_site_observation")


def positive_reference_contexts(row):
    return {obs.get("context") for obs in row.get("target_alternative_observations", [])
            if obs.get("status") == "identity_observed" and obs.get("context") in REFERENCE_ALTERNATIVE_CONTEXTS}


def named_target_without_positive_context(row):
    """Scalar named configuration reference, separate from conditional NAC."""
    return (row.get("status") == "unresolved" and row.get("target") is not None
            and isinstance(row.get("target_module"), str) and bool(row["target_module"])
            and not row.get("target_member_ranges") and row.get("source_evidence") != "nac_enforcement"
            and not positive_reference_contexts(row))


def reference_semantics(ref):
    """Classify documented set membership separately from direct references.

    Keep each exact member edge for reverse lookup and removal safety. A
    member absent from a captured view is not by itself a broken dependency.
    Do not treat VLAN selection pools as permission lists.
    """
    if ref.get("target_module") != "layer2-vlan":
        return "direct_or_unclassified"
    module = ref.get("source_module")
    path = tuple(ref.get("path", []))
    if module == "named-vlan" and path == ("vlan", "vlan-id-ranges"):
        return "vlan_selection_member"
    if module == "wlan-ssids" and path == ("vlan-id-range",):
        return "vlan_selection_member"
    if module == "stp" and len(path) == 3 and path[0] == "mstp" and type(path[1]) is int and path[2] in ("mstp-vlans", "vlans"):
        return "vlan_stp_member"
    if module in ("ap-port-profiles","sw-port-profiles","ethernet-interfaces","portchannels") and path in (
        ("switchport","trunk-vlan-ranges"), ("switchport","trunk-vlans"), ("switchport","allowed-vlans"), ("allowed-vlans",)):
        return "vlan_allowed_member"
    if module == "roles" and path == ("vlan-parameters","trunk-allowed-vlans"):
        return "vlan_allowed_member"
    return "direct_or_unclassified"


REFERENCE_SEMANTICS = ("direct_or_unclassified", "vlan_selection_member", "vlan_stp_member", "vlan_allowed_member")



def default_gateway_policy_role(row):
    path = tuple(row.get("path", ()))
    return (row.get("status") == "unresolved" and row.get("source_module") == "policies"
            and row.get("source") in ("System Default GW Policy", "sys_allow_all_gw")
            and row.get("target_module") == "roles"
            and isinstance(row.get("target"), str) and bool(row["target"].strip())
            and len(path) == 6 and path[:2] == ("security-policy", "policy-rule")
            and type(path[2]) is int and path[3:] == ("condition", "source", "role")
            and row.get("persona") == "Library" and row.get("source_view") == "library"
            and row.get("source_scope_kind") == "library")


def gateway_lifecycle_candidate(row):
    """Documented lifecycle pattern, not a verified historical deletion."""
    evidence = row.get("gateway_lifecycle_evidence") or {}
    return (default_gateway_policy_role(row)
            and evidence.get("library_wlan_state") == "count_confirmed_absence"
            and evidence.get("role_definition_observations") == 0
            and evidence.get("wlan_definition_observations") == 0
            and evidence.get("conflicting_observations") == 0
            and evidence.get("exact_wlan_role_edges") == 0
            and not row.get("target_alternative_observations")
            and row.get("target_individual_status") != "identity_observed"
            and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous")))


def qualified_conditional_role_target(row):
    """Qualify the literal role identity independently of runtime selection.

    No graph promotion, inference of policy enablement, or recipient
    applicability. An observed Library definition is sufficient for
    identity; a contradictory device/individual observation blocks this
    narrow qualification.
    """
    visibility = row.get("nac_target_visibility") or {}
    states = visibility.get("device_states") or {}
    return (row.get("source_evidence") == "nac_enforcement"
            and row.get("status") == "conditional_enforcement_candidate"
            and row.get("target_module") == "roles"
            and isinstance(row.get("target"), str) and bool(row["target"].strip())
            and row.get("attribute_status") == "explicit_role_attribute"
            and row.get("nac_source_attributes_qualified") is True
            and visibility.get("library_status") == "observed"
            and states.get("individual_evidence_conflict", 0) == 0
            and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous")))


def wired_vlan_name_discrepancy(row):
    """Identify a literal mismatch, not an inactive field or safe change."""
    review = row.get("role_vlan_name_review") or {}
    return (row.get("status") == "unresolved" and row.get("source_module") == "roles"
            and row.get("target_module") == "layer2-vlan"
            and tuple(row.get("path", ())) == ("vlan-parameters", "access-vlan-name")
            and row.get("target") is None
            and review.get("status") == "no_observed_candidate"
            and review.get("wired_numeric_target_state") == "different_configured_name"
            and not review.get("named_vlan_observations")
            and not review.get("operational_name_observations")
            and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous")))


def reference_review(row):
    """Assess positive evidence separately from graph traversal status.

    Contextual identities never establish effective binding, adjacency or
    permission to remove a dependency. Keep the original edge unchanged.
    Return (category, context_only, next_step) for operator worklists.
    """
    state = row.get("status")
    semantics = row.get("reference_semantics") or reference_semantics(row)
    membership = semantics in ("vlan_allowed_member", "vlan_selection_member", "vlan_stp_member")
    alternatives = row.get("target_alternative_observations", [])
    name_review = row.get("role_vlan_name_review") or {}
    # Exact root servers-count omission is already qualified by the shared
    # comparator. Only classify when every reported conflict has that cause.
    # Preserve the literal graph contradiction for existing safety consumers.
    conflict_kinds = [row.get(k) for k in ("source_conflict_kind", "target_conflict_kind")
                      if row.get(k) is not None]
    projection_only = (
        state == "conflicting_observation" and bool(conflict_kinds)
        and all(k == "server_count_consistent_omission" for k in conflict_kinds)
        and not any(row.get(k) for k in ("scope_identity_ambiguous", "source_collection_ambiguous",
                                         "target_collection_ambiguous"))
        and (not row.get("source_body_conflict") or row.get("source_conflict_kind") == "server_count_consistent_omission")
        and (not row.get("target_body_conflict") or row.get("target_conflict_kind") == "server_count_consistent_omission")
        and (not row.get("source_conflict_kind") or row.get("source_module") == "server-groups")
        and (not row.get("target_conflict_kind") or row.get("target_module") == "server-groups")
        and row.get("target_evidence") == "identity_observed"
        and not any(o.get("status") == "individual_evidence_conflict" for o in alternatives)
        and name_review.get("status") != "conflicting_evidence"
    )
    if projection_only:
        return ("Consistent API count omission", True,
                "Server list and remaining body match; the omitted count is consistent. No configuration discrepancy indicated; retain raw evidence.")
    if state == "conflicting_observation" or any(
        o.get("status") == "individual_evidence_conflict" for o in alternatives
    ) or name_review.get("status") == "conflicting_evidence":
        return ("Conflicting evidence", False,
                "Reconcile source and target collection/individual observations before changing configuration.")
    if row.get("source_evidence") == "nac_enforcement" or state == "conditional_enforcement_candidate":
        return ("Conditional NAC", False,
                "Verify the actual authorization decision; a policy candidate is not enforcement evidence.")
    if state in ("observed", "definition_observed"):
        return ("Identity observed", True, "No missing identity indicated by this observation.")
    if state == "not_observed":
        # Central permits explicit ranges of VLAN IDs in an MST instance.
        # A compact interval records an instance mapping, not a requirement
        # to create every VLAN. Preserve the count-confirmed absence and
        # all removal safeguards; review region consistency independently.
        # https://arubanetworking.hpe.com/techdocs/new-central/content/cfg/profiles/stp-prof.htm
        if (reference_semantics(row) == "vlan_stp_member"
                and row.get("target") is None and row.get("target_member_ranges")
                and row.get("target_evidence") == "set_count_confirmed_absence"
                and row.get("persona") in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH")
                and row.get("source_scope_kind") == "device"
                and row.get("source_view") in ("effective", "saved")
                and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                            "target_body_conflict", "scope_identity_ambiguous",
                            "source_collection_ambiguous", "target_collection_ambiguous"))):
            return ("MSTP mapped VLAN ranges absent from captured inventory", True,
                    "Review intended instance membership and region digest. A configured range is not a request to create every VLAN; runtime MSTP mapping and forwarding remain unverified.")
        if membership:
            return ("VLAN member absent from captured view", False,
                    "Check intended VLAN set and applicable forwarding context; absence is not a broken reference.")
        return ("Target absent from qualified view", False,
                "Verify target applicability and scope before treating this as a missing dependency.")
    # HPE documents root access-vlan-id/name as gateway-only role fields.
    # Limit the applicability assessment to observed effective device context;
    # shared and ancestor profiles can have other consumers.
    # https://developer.arubanetworks.com/new-central-config/reference/updaterolesrolebyid
    if (state == "unresolved" and row.get("source_module") == "roles"
            and row.get("target_module") == "layer2-vlan"
            and tuple(row.get("path", ())) in (("access-vlan-id",), ("access-vlan-name",))
            and row.get("source_view") == "effective" and row.get("source_scope_kind") == "device"
            and row.get("persona") in ("CAMPUS_AP", "MICROBRANCH_AP", "ACCESS_SWITCH",
                                       "AGG_SWITCH", "CORE_SWITCH")):
        return ("Gateway-only field on non-gateway device", True,
                "This field is documented for gateways. Do not treat it as a missing VLAN on this device; shared-profile consumers still require review.")
    # A compact allowed set is a literal permission list, not a requirement
    # that every member has a local VLAN definition. Preserve exact ranges
    # and reverse dependencies, and do not infer availability or forwarding.
    if (state == "unresolved" and semantics == "vlan_allowed_member"
            and row.get("target_member_ranges") and row.get("target") is None
            and row.get("target_evidence") in ("set_target_view_unqualified", "set_target_collection_incomplete")):
        return ("Explicit allowed VLAN range; availability unknown", True,
                "Review intended allowed range and actual trunk path; individual VLAN creation is not required merely because an ID is allowed.")
    # Explicit interface mode determines which configured VLAN field applies.
    # Preserve inactive field values in the graph for profile edits and impact
    # analysis; never assume a mode from a missing or unqualified selector.
    if (state == "unresolved" and row.get("source_module") == "ap-port-profiles"
            and row.get("target_module") == "layer2-vlan"
            and row.get("target") is not None
            and ((tuple(row.get("path", ())) == ("switchport", "access-vlan")
                  and row.get("ap_port_interface_mode") == "TRUNK")
                 or (tuple(row.get("path", ())) == ("switchport", "native-vlan")
                     and row.get("ap_port_interface_mode") == "ACCESS"))):
        return ("VLAN field inactive in configured AP port mode", True,
                "The explicit interface mode selects the other VLAN field. Retain the configured value for mode changes; not an active VLAN requirement in this body.")
    # The factory downlink wired-SetMeUp profile uses the AP guest VLAN.
    # HPE identifies 3333 as reserved for Instant APs. Match only the
    # documented default identity and exact captured ACCESS field; do not
    # infer that arbitrary VLAN 3333 uses are internal or that the port is unused.
    # https://arubanetworking.hpe.com/techdocs/aos/aos10/design/ap-ports/
    # https://arubanetworking.hpe.com/techdocs/hpe-central/content/release-notes/resolved-issues-october-9th-2024.html
    if (state == "unresolved" and row.get("source_module") == "ap-port-profiles"
            and row.get("source") == "wired-SetMeUp"
            and row.get("target_module") == "layer2-vlan" and row.get("target") == "3333"
            and tuple(row.get("path", ())) == ("switchport", "access-vlan")
            and row.get("ap_port_interface_mode") == "ACCESS"
            and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous"))
            and ((row.get("persona") == "CAMPUS_AP" and row.get("source_view") == "effective"
                  and row.get("source_scope_kind") == "device"
                  and row.get("target_evidence") == "target_view_unqualified")
                 or (row.get("persona") == "Library" and row.get("source_view") == "library"
                     and row.get("source_scope_kind") == "library"
                     and row.get("target_evidence") == "target_collection_incomplete"))):
        return ("Default AP guest/provisioning VLAN candidate", True,
                "This matches the documented factory downlink profile and reserved AP guest VLAN. Verify actual port assignment and forwarding before changes; do not create an upstream VLAN solely from this reference.")
    contexts = positive_reference_contexts(row)
    if row.get("target_individual_status") == "identity_observed":
        return ("Exact individual target observed", True,
                "Identity exists in the individual response; verify effective source binding before any change.")
    # Root gateway name and ID use the documented vlan-type selector.
    # An explicitly selected, valid ID makes the name inactive in this
    # body. Never apply this to nested switch names or missing selectors.
    # https://developer.arubanetworks.com/new-central-config/reference/updaterolesrolebyid
    if (state == "unresolved" and row.get("source_module") == "roles"
            and row.get("target_module") == "layer2-vlan"
            and tuple(row.get("path", ())) == ("access-vlan-name",)
            and name_review.get("gateway_vlan_selector") == "VLAN_ID"
            and isinstance(name_review.get("gateway_access_vlan_id"), str)
            and name_review["gateway_access_vlan_id"].isascii()
            and name_review["gateway_access_vlan_id"].isdigit()
            and len(name_review["gateway_access_vlan_id"]) <= 4
            and 1 <= int(name_review["gateway_access_vlan_id"]) <= 4094
            and name_review.get("status") != "conflicting_evidence"
            and not any(o.get("status") == "individual_evidence_conflict"
                        for o in name_review.get("named_vlan_observations", []))
            and not any(row.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous",
                        "source_collection_ambiguous", "target_collection_ambiguous"))):
        return ("Gateway VLAN name inactive in selected ID mode", True,
                "The explicit gateway selector uses the returned numeric VLAN ID. Retain the name for mode changes and verify the separate numeric dependency; no deployment inferred.")
    if wired_vlan_name_discrepancy(row):
        return ("Role VLAN name differs from verified wired VLAN ID", False,
                "The numeric VLAN exists in the exact configuration context with a different name. Review the shared role's intended name and deployed behavior; do not rename, remove, or infer inactive fields.")
    if name_review.get("status") == "multiple_candidate_ids":
        return ("Ambiguous VLAN name", False,
                "Determine the applicable VLAN ID; multiple observed IDs match the configured name.")
    if name_review.get("status") == "single_candidate_id":
        return ("Named VLAN candidate observed", False,
                "Verify the observed name-to-ID candidate in the applicable function and scope.")
    named_profiles = name_review.get("named_vlan_observations", [])
    if named_profiles and name_review.get("status") == "no_observed_candidate":
        if any(o.get("status") == "individual_evidence_conflict" for o in named_profiles):
            return ("Named VLAN profile evidence conflict", False,
                    "Reconcile the exact Named VLAN profile observations; role binding remains unverified.")
        if any(o.get("status") == "identity_observed" for o in named_profiles):
            return ("Exact Named VLAN profile candidate", False,
                    "A separate Named VLAN profile has the configured name. Verify the applicable role field, device function, scope and forwarding context; do not infer a Layer2 VLAN ID or gateway binding.")
    if name_review.get("status") == "no_observed_candidate" and name_review.get("operational_name_observations"):
        if any(o.get("status") == "operational_name_conflict" for o in name_review["operational_name_observations"]):
            return ("Conflicting operational VLAN names", False,
                    "Central monitoring and the saved switch VLAN table disagree for the same ID. Reconcile capture time and actual name before changing the role.")
        if any(o.get("status") == "identity_observed" for o in name_review["operational_name_observations"]):
            return ("Exact operational VLAN name candidate", False,
                    "Central monitoring or the saved switch VLAN table reports the name. Verify the configured role binding and VLAN ID in the applicable scope; operational name evidence is not a configuration definition.")
    if membership and row.get("target") is not None and contexts.intersection(
        ("same_site_observation", "other_function_same_scope")
    ):
        if semantics == "vlan_allowed_member":
            action = "Verify actual forwarding/trunk path if needed; an allowed member need not be locally defined on the AP."
        elif semantics == "vlan_selection_member":
            action = "Verify VLAN selection and forwarding context; a matching ID does not prove assignment or reachability."
        else:
            action = "Verify the intended spanning-tree instance mapping; membership alone does not establish forwarding."
        return ("VLAN member observed in related scope", True, action)
    # AP bridged VLAN provisioning belongs to the forwarding network.
    # HPE assigns VLAN profiles to relevant switch/gateway functions:
    # https://arubanetworking.hpe.com/techdocs/CNX-CNXOP-NewHelp/HPE%20Aruba%20Networking%20Central/GUID-FF459E44-410A-4914-A625-7D4E05F07196.html
    # Require positive same-site or exact shared-scope network-side evidence.
    # This is not a claim that the observed switch is physically adjacent.
    if (state == "unresolved" and row.get("persona") in ("CAMPUS_AP", "MICROBRANCH_AP")
            and row.get("source_scope_kind") == "device" and row.get("source_view") == "effective"
            and row.get("target_module") == "layer2-vlan"
            and row.get("target") is not None
            and row.get("target_evidence") == "target_view_unqualified"
            and (row.get("source_module"), tuple(row.get("path", ()))) in (
                ("ap-port-profiles", ("switchport", "native-vlan")),
                ("ap-port-profiles", ("switchport", "access-vlan")),
                ("roles", ("vlan-parameters", "access-vlan")))
            and any(o.get("status") == "identity_observed"
                    and o.get("context") in ("same_site_observation", "other_function_same_scope")
                    and o.get("persona") in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH", "BRANCH_GW", "MOBILITY_GW")
                    for o in alternatives)):
        return ("AP VLAN observed in network-side context", True,
                "The referenced VLAN exists in the related switch/gateway configuration. Verify actual port mode, forwarding path and policy assignment separately; no AP-local VLAN definition is established.")
    # Central's overlay WLAN custom modifier can generate scoped roles and
    # retain the global default policy even after a WLAN scope is removed.
    # This documents a possible cause, not proof that this role was generated.
    # https://arubanetworking.hpe.com/techdocs/hpe-central/content/get-started-with-hpe-aruba-networking-central/system-default-gateway-policy-and-auto-created-role-behavior.html
    if gateway_lifecycle_candidate(row):
        return ("Possible retained system gateway policy role", False,
                "The exact role and WLAN are not observed in captured contexts, and the WLAN Library count confirms absence. Central documents retained global policies after scope removal. Historical origin, runtime applicability and safe removal remain unverified.")
    if default_gateway_policy_role(row):
        return ("Default gateway policy role requires scope review", False,
                "Central may generate or scope WLAN roles independently of this global policy. Verify the exact WLAN role and gateway scope; do not infer a stale rule or remove it.")
    if contexts:
        return ("Target observed in another context", False,
                "Verify that the observed definition is applicable to the source; do not infer scope binding.")
    if row.get("target_member_ranges"):
        return ("VLAN member range unqualified", False,
                "Qualify the compact member set in the applicable scope; do not expand unrestricted ranges into missing VLANs.")
    if row.get("target") is None:
        return ("Target identity unqualified", False,
                "Qualify field semantics and the exact target identity before additional reads.")
    return ("Target evidence unavailable", False,
            "Obtain the exact target in its applicable scope; incomplete capture is not proof of absence.")


def qualify_reference_edges(bundle, references, effective):
    direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {})
    library = (bundle.get("library") or {}).get("modules", {})
    # Index committed views as well as effective views. A committed direct
    # read does not qualify an effective observation, or the reverse.
    from .advanced_review import unique_scope_views
    local = {persona: {module: unique_scope_views(data["scope_results"], "local_view")
                       for module, data in entry["modules"].items()}
             for persona, entry in bundle["results"].items()}
    cache = {}
    conflict_kinds={}
    from .standard_evidence import profile_conflict_kind, collection_count_qualified
    def individual(persona, sid, module, identity, side):
        if identity is None:
            return {}
        return direct.get(persona, {}).get("" if persona == "Library" else str(sid), {}).get(
            module, {}).get(identity, {}).get(side, {})

    def contradiction(persona, sid, module, identity, side):
        if identity is None:
            return False
        key = persona, sid, module, identity, side
        if key in cache:
            return cache[key]
        read = individual(persona, sid, module, identity, side)
        if read.get("status") != "identity_observed" or not isinstance(read.get("profile"), dict):
            cache[key] = False
            return False
        collection = (library.get(module, {}) if persona == "Library" else
                      (local if side == "local" else effective).get(persona, {}).get(module, {}).get(sid, {}))
        if collection.get("status") != "list_parsed":
            cache[key] = False
            return False
        profile = collection.get("profiles", {}).get(identity)
        # Positive evidence can contradict only an observed body or a
        # count-confirmed absence, never an unqualified collection gap.
        kind = ("count_confirmed_absence" if collection_count_qualified(collection) else None) if profile is None else profile_conflict_kind(module,profile_body(profile),profile_body(read["profile"]))
        conflict_kinds[key]=kind
        cache[key] = kind is not None
        return cache[key]

    from collections import Counter, defaultdict
    from .consolidation import scope_memberships
    kinds, sites = {}, {}
    ambiguous_scopes=set()
    for persona, entry in bundle["results"].items():
        counts=Counter(str(scope["id"]) for scope in entry["scopes"])
        ambiguous_scopes.update((persona,sid) for sid,count in counts.items() if count>1)
        for scope in entry["scopes"]:
            sid = scope["id"]
            if (persona,str(sid)) in ambiguous_scopes:
                continue
            kinds[persona,sid] = scope["kind"]
            if scope["kind"] == "site":
                sites[persona,sid] = sid
        for sid, membership in scope_memberships(entry["scopes"]).items():
            if membership["site"] is not None and (persona,str(sid)) not in ambiguous_scopes:
                sites[persona,sid] = membership["site"]

    # Index only positive target identities needed by unresolved references.
    # Exact same-site membership is contextual evidence, not physical adjacency.
    needed = defaultdict(set)
    for ref in references:
        if ref["status"] == "unresolved" and ref.get("target") is not None:
            needed[ref["target_module"]].add(ref["target"])
    by_scope, by_site = defaultdict(list), defaultdict(list)
    for persona, modules in effective.items():
        for module, identities in needed.items():
            for sid, view in modules.get(module, {}).items():
                if view.get("status") != "list_parsed":
                    continue
                kind = kinds.get((persona,sid))
                site = sites.get((persona,sid))
                for identity in identities.intersection(view.get("profiles", {})):
                    status = "individual_evidence_conflict" if contradiction(persona,sid,module,identity,"effective") else "identity_observed"
                    observation = {"persona":persona,"scope":sid,"scope_kind":kind or "unknown","status":status}
                    if kind is not None:
                        by_scope[module,identity,sid,kind].append(observation)
                    if site is not None:
                        by_site[module,identity,site].append(observation)

    # Root role access-vlan-name is documented for gateways. A captured
    # name can be compared with explicit Layer2 VLAN display names, but
    # neither a Library match nor a same-site match proves gateway binding.
    # https://developer.arubanetworks.com/new-central-config/reference/updaterolesrolebyid
    from .central_tool import parse_reference_ids
    role_paths = (("access-vlan-name",), ("vlan-parameters","access-vlan-name"),
                  ("vlan-parameters","wired-access-vlan-name"))
    def role_body(ref):
        path = tuple(ref.get("path", []))
        if ref["source_module"] != "roles" or ref["target_module"] != "layer2-vlan" or path not in role_paths:
            return None
        persona, sid = ref["persona"], ref["scope"]
        side = {"saved":"local","effective":"effective","library":"library"}.get(ref.get("source_view"))
        if side is None:
            return None
        if ref.get("source_evidence") == "individual":
            read = individual(persona,sid,"roles",ref["source"],side)
            profile = read.get("profile") if read.get("status") == "identity_observed" else None
        else:
            view = (library.get("roles",{}) if persona == "Library" else
                    (local if side == "local" else effective).get(persona,{}).get("roles",{}).get(sid,{}))
            profile = view.get("profiles",{}).get(ref["source"]) if view.get("status") == "list_parsed" else None
        if not isinstance(profile,dict):
            return None
        return profile_body(profile)

    def role_name(ref):
        value = role_body(ref)
        if value is None:
            return None
        for key in ref["path"]:
            if not isinstance(value,dict):
                return None
            value = value.get(key)
        return value if isinstance(value,str) and value.strip() else None

    name_needed = {name for ref in references if ref["status"] == "unresolved" and ref.get("target") is None
                   if (name := role_name(ref)) is not None}
    names_by_site, library_names = defaultdict(list), defaultdict(list)
    def index_names(view,persona,sid,index,site=None):
        if view.get("status") != "list_parsed":
            return
        for vid,profile in view.get("profiles",{}).items():
            if not isinstance(profile,dict) or parse_reference_ids(vid) != {vid}:
                continue
            name = profile.get("name")
            if not isinstance(name,str) or name not in name_needed:
                continue
            status = "individual_evidence_conflict" if contradiction(persona,sid,"layer2-vlan",vid,"library" if persona=="Library" else "effective") else "identity_observed"
            key = name if site is None else (site,name)
            index[key].append({"context":"library_vlan_name" if persona=="Library" else "same_site_vlan_name",
                               "persona":persona,"scope":sid,"vlan_id":vid,"status":status})
    if name_needed:
        index_names(library.get("layer2-vlan",{}),"Library","",library_names)
        for persona,modules in effective.items():
            for sid,view in modules.get("layer2-vlan",{}).items():
                site=sites.get((persona,sid))
                if site is not None:
                    index_names(view,persona,sid,names_by_site,site)

    # Exact captured local and individual names can be absent from effective
    # list projections. Keep these contexts separate: local intent and
    # individual evidence never prove deployment or override contradictions.
    additional_names = defaultdict(list)
    def additional_name(persona, sid, vid, profile, side, context):
        if not isinstance(profile, dict) or parse_reference_ids(vid) != {vid}:
            return
        name = profile_body(profile).get("name")
        if not isinstance(name, str) or name not in name_needed:
            return
        status = ("individual_evidence_conflict"
                  if contradiction(persona, sid, "layer2-vlan", vid, side)
                  else "identity_observed")
        additional_names[name].append({"context": context, "persona": persona,
            "scope": sid, "vlan_id": vid, "status": status})
    if name_needed:
        for persona, modules in local.items():
            for sid, view in modules.get("layer2-vlan", {}).items():
                if (persona, sid) not in kinds or view.get("status") != "list_parsed":
                    continue
                for vid, profile in view.get("profiles", {}).items():
                    additional_name(persona, sid, vid, profile, "local", "saved_vlan_name")
        for persona, scopes in direct.items():
            for sid, modules in scopes.items():
                if persona != "Library" and (persona, sid) not in kinds:
                    continue
                sides = ("library",) if persona == "Library" else ("local", "effective")
                for vid, reads in modules.get("layer2-vlan", {}).items():
                    for side in sides:
                        read = reads.get(side, {})
                        if read.get("status") == "identity_observed":
                            profile = read.get("profile")
                            if isinstance(profile, dict) and parse_reference_ids(profile.get("vlan")) == {vid}:
                                additional_name(persona, sid, vid, profile, side, "individual_" + side + "_vlan_name")

    # A Named VLAN profile is a separate identity namespace. An exact
    # name is useful evidence but does not establish a role-to-VLAN binding,
    # particularly for gateway-only fields or another device function.
    named_library, named_sites = defaultdict(list), defaultdict(list)
    def index_named_profiles(view, persona, sid, index, site=None):
        if view.get("status") != "list_parsed":
            return
        profiles = view.get("profiles", {})
        for name in sorted(name_needed.intersection(profiles)):
            if not isinstance(profiles[name], dict):
                continue
            status = ("individual_evidence_conflict"
                      if contradiction(persona, sid, "named-vlan", name,
                                       "library" if persona == "Library" else "effective")
                      else "identity_observed")
            key = name if site is None else (site, name)
            index[key].append({"context": "library_named_vlan_profile" if persona == "Library" else "same_site_named_vlan_profile",
                               "persona": persona, "scope": sid, "profile": name, "status": status})
    if name_needed:
        index_named_profiles(library.get("named-vlan", {}), "Library", "", named_library)
        for persona, modules in effective.items():
            for sid, view in modules.get("named-vlan", {}).items():
                site = sites.get((persona, sid))
                if site is not None:
                    index_named_profiles(view, persona, sid, named_sites, site)

    # Monitoring names may differ from configuration display names. Index
    # only unique observed VLAN IDs on qualified switch devices; a name
    # match does not establish a configured role binding.
    from .central_tool import configuration_operational_vlan
    operational_names = defaultdict(list)
    if name_needed:
        for persona, scopes in (bundle.get("operational_vlans") or {}).items():
            if persona not in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH"):
                continue
            for sid, read in scopes.items():
                if kinds.get((persona, sid)) != "device" or read.get("status") != "response_received":
                    continue
                payload = read.get("payload")
                if not isinstance(payload, dict):
                    continue
                lists = [v for k, v in payload.items() if k != "metadata" and isinstance(v, list)]
                if len(lists) != 1 or not all(isinstance(v, dict) for v in lists[0]):
                    continue
                for item in lists[0]:
                    name = item.get("name")
                    if not isinstance(name, str) or name not in name_needed:
                        continue
                    ids = parse_reference_ids(item.get("id"))
                    if len(ids) != 1:
                        continue
                    vid = next(iter(ids))
                    evidence = configuration_operational_vlan(bundle, persona, sid, vid)
                    if evidence["status"] == "observed" and evidence["fields"].get("name") == name:
                        operational_names[name].append({"context": "operational_vlan_name",
                            "persona": persona, "scope": sid, "vlan_id": vid, "status": "identity_observed"})
    # Reuse the existing Central-collected show vlan table, without
    # running a new command. Keep disagreement with monitoring explicit.
    if name_needed:
        for persona, scopes in (bundle.get("switch_vlan_cli") or {}).items():
            if persona not in ("ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH"):
                continue
            for sid, read in scopes.items():
                if kinds.get((persona, sid)) != "device" or read.get("status") != "observed":
                    continue
                vlans = read.get("vlans")
                if not isinstance(vlans, dict):
                    continue
                for vid, profile in vlans.items():
                    if parse_reference_ids(vid) != {vid} or not isinstance(profile, dict):
                        continue
                    name = profile.get("name")
                    if not isinstance(name, str) or name not in name_needed:
                        continue
                    monitoring = configuration_operational_vlan(bundle, persona, sid, vid)
                    monitored_name = monitoring.get("fields", {}).get("name") if monitoring.get("status") == "observed" else None
                    status = ("operational_name_conflict" if isinstance(monitored_name, str) and monitored_name != name
                              else "identity_observed")
                    operational_names[name].append({"context": "central_show_vlan_name",
                        "persona": persona, "scope": sid, "vlan_id": vid, "status": status})
        for name, observations in operational_names.items():
            for obs in observations:
                if obs["context"] != "operational_vlan_name":
                    continue
                cli = (bundle.get("switch_vlan_cli") or {}).get(obs["persona"], {}).get(obs["scope"], {})
                vlans = cli.get("vlans", {})
                profile = vlans.get(obs["vlan_id"], {}) if cli.get("status") == "observed" and isinstance(vlans, dict) else {}
                if isinstance(profile, dict) and isinstance(profile.get("name"), str) and profile["name"] != name:
                    obs["status"] = "operational_name_conflict"
    alternatives_cache = {}
    def alternatives(persona,sid,module,identity):
        key = persona,sid,module,identity
        if key in alternatives_cache:
            return alternatives_cache[key]
        observations, seen = [], set()
        if persona != "Library":
            view = library.get(module,{})
            if view.get("status") == "list_parsed" and identity in view.get("profiles",{}):
                status = "individual_evidence_conflict" if contradiction("Library","",module,identity,"library") else "identity_observed"
                observations.append({"context":"library_definition","persona":"Library","scope":"","status":status})
            kind = kinds.get((persona,sid))
            site = sites.get((persona,sid))
            if kind is not None:
                for obs in by_scope[module,identity,sid,kind]:
                    if obs["persona"] != persona:
                        seen.add((obs["persona"],obs["scope"]))
                        observations.append({**obs,"context":"other_function_same_scope"})
            if site is not None:
                for obs in by_site[module,identity,site]:
                    context = (obs["persona"],obs["scope"])
                    if context != (persona,sid) and context not in seen:
                        seen.add(context)
                        observations.append({**obs,"context":"same_site_observation"})
        alternatives_cache[key] = observations
        return observations

    for ref in references:
        ref["reference_semantics"] = reference_semantics(ref)
        persona, sid = ref["persona"], ref["scope"]
        side = {"saved": "local", "effective": "effective", "library": "library"}.get(ref.get("source_view"))
        if side is None:
            continue
        if (persona,str(sid)) in ambiguous_scopes:
            ref["previous_status"]=ref["status"]
            ref["status"]="conflicting_observation"
            ref["scope_identity_ambiguous"]=True
            ref["collection_conflict"]=True
            ref["target_evidence"]="ambiguous_scope"
            continue
        source_conflict = contradiction(persona, sid, ref["source_module"], ref["source"], side)
        target_side = "library" if persona == "Library" else "effective"
        target_read = individual(persona, sid, ref["target_module"], ref["target"], target_side)
        if target_read:
            # A positive individual response can add target evidence, but does
            # not establish collection completeness or deployment. Preserve
            # the original traversal state, including confirmed contradictions.
            target_status = target_read.get("status")
            if target_status == "identity_observed" and not isinstance(target_read.get("profile"), dict):
                target_status = "schema_unresolved"
            ref["target_individual_status"] = target_status or "unqualified"
        target_conflict = contradiction(persona, sid, ref["target_module"], ref["target"], target_side)
        source_collection = (library.get(ref["source_module"], {}) if persona == "Library" else
            (local if side == "local" else effective).get(persona, {}).get(ref["source_module"], {}).get(sid, {}))
        target_collection = (library.get(ref["target_module"], {}) if persona == "Library" else
            effective.get(persona, {}).get(ref["target_module"], {}).get(sid, {}))
        # Read the exact source observation, not an arbitrary matching profile
        # elsewhere in the hierarchy. HPE's published AP port profile schema
        # uses switchport.interface-mode (ACCESS/TRUNK).
        if (ref["source_module"] == "ap-port-profiles" and ref["target_module"] == "layer2-vlan"
                and tuple(ref.get("path", ())) in (("switchport", "access-vlan"), ("switchport", "native-vlan"))
                and ref.get("target") is not None):
            if ref.get("source_evidence") == "individual":
                source_read = individual(persona, sid, ref["source_module"], ref["source"], side)
                profile = source_read.get("profile") if source_read.get("status") == "identity_observed" else None
            else:
                profile = (source_collection.get("profiles", {}).get(ref["source"])
                           if source_collection.get("status") == "list_parsed" else None)
            port = profile.get("switchport") if isinstance(profile, dict) else None
            if isinstance(port, dict) and parse_reference_ids(port.get(ref["path"][-1])) == {ref["target"]}:
                if port.get("interface-mode") in ("ACCESS", "TRUNK"):
                    ref["ap_port_interface_mode"] = port["interface-mode"]
                if type(profile.get("enable")) is bool:
                    ref["ap_port_enable"] = profile["enable"]
                if profile.get("forward-mode") in ("BRIDGE", "L2", "L3", "MIXED"):
                    ref["ap_port_forward_mode"] = profile["forward-mode"]
        source_ambiguous = source_collection.get("status") == "ambiguous_collection"
        target_ambiguous = target_collection.get("status") == "ambiguous_collection"
        if source_ambiguous or target_ambiguous:
            ref["previous_status"] = ref["status"]
            ref["status"] = "conflicting_observation"
            ref["collection_conflict"] = True
            ref["source_collection_ambiguous"] = source_ambiguous
            ref["target_collection_ambiguous"] = target_ambiguous
            ref["target_evidence"] = "ambiguous_collection"
        elif source_conflict or target_conflict:
            ref["previous_status"] = ref["status"]
            ref["status"] = "conflicting_observation"
            ref["collection_conflict"] = True
            ref["source_body_conflict"] = source_conflict
            ref["target_body_conflict"] = target_conflict
            if source_conflict:
                ref["source_conflict_kind"]=conflict_kinds[persona,sid,ref["source_module"],ref["source"],side]
            if target_conflict:
                ref["target_conflict_kind"]=conflict_kinds[persona,sid,ref["target_module"],ref["target"],target_side]
        elif ref["status"] == "unresolved" and ref.get("target") is None:
            name = role_name(ref)
            if name is not None:
                site = sites.get((persona,sid))
                observations = library_names.get(name,[]) + (names_by_site.get((site,name),[]) if site is not None else [])
                extra = [o for o in additional_names.get(name, [])
                    if o["persona"] == "Library" or persona == "Library"
                    or (o["persona"], o["scope"]) == (persona, sid)
                    or (site is not None and sites.get((o["persona"], o["scope"])) == site)]
                observations = observations + extra
                positive = {obs["vlan_id"] for obs in observations if obs["status"] == "identity_observed"}
                conflicted = any(obs["status"] == "individual_evidence_conflict" for obs in observations)
                state = ("conflicting_evidence" if conflicted else "multiple_candidate_ids" if len(positive)>1 else
                         "single_candidate_id" if positive else "no_observed_candidate")
                ref["role_vlan_name_review"] = {"status":state,"configured_name":name,
                    "field_context": {("access-vlan-name",): "gateway_access_vlan_name",
                        ("vlan-parameters", "access-vlan-name"): "nested_access_vlan_name",
                        ("vlan-parameters", "wired-access-vlan-name"): "wired_access_vlan_name"}[tuple(ref["path"])],
                    "observations":observations,"safe_to_apply":False}
                named_candidates = named_library.get(name, []) + (named_sites.get((site, name), []) if site is not None else [])
                if named_candidates:
                    ref["role_vlan_name_review"]["named_vlan_observations"] = named_candidates
                # Limit device name matches to exact scope or known same-site
                # contexts. Library definitions may have multiple consumers.
                operational = [o for o in operational_names.get(name, [])
                    if persona == "Library" or (o["persona"], o["scope"]) == (persona, sid)
                    or (site is not None and sites.get((o["persona"], o["scope"])) == site)]
                if operational:
                    ref["role_vlan_name_review"]["operational_name_observations"] = operational
                body = role_body(ref)
                if isinstance(body, dict) and tuple(ref["path"]) == ("access-vlan-name",):
                    selector = body.get("vlan-type")
                    if selector in ("VLAN_ID", "VLAN_NAME"):
                        ref["role_vlan_name_review"]["gateway_vlan_selector"] = selector
                    sibling = body.get("access-vlan-id")
                    if type(sibling) in (str, int) and str(sibling).isascii() and str(sibling).isdigit():
                        if parse_reference_ids(sibling) == {str(sibling)}:
                            ref["role_vlan_name_review"]["gateway_access_vlan_id"] = str(sibling)
                if isinstance(body, dict) and tuple(ref["path"]) in (
                        ("vlan-parameters", "access-vlan-name"),
                        ("vlan-parameters", "wired-access-vlan-name")):
                    parameters = body.get("vlan-parameters")
                    if isinstance(parameters, dict):
                        # Preserve the two literal field families separately.
                        # HPE Central exposes both access and wired access names;
                        # a wired ID is not a generic access-name binding.
                        # https://arubanetworking.hpe.com/techdocs/hpe-central/content/get-started-with-hpe-aruba-networking-central/create-a-role.html
                        for key, label in (("access-vlan", "numeric_access_vlan"),
                                           ("wired-access-vlan-id", "numeric_wired_access_vlan")):
                            sibling = parameters.get(key)
                            if type(sibling) in (str, int) and str(sibling).isascii() and str(sibling).isdigit():
                                if parse_reference_ids(sibling) == {str(sibling)}:
                                    ref["role_vlan_name_review"][label] = str(sibling)
                        # Compare the exact observed numeric target, without
                        # treating the generic name as a resolved numeric edge.
                        vid = ref["role_vlan_name_review"].get("numeric_wired_access_vlan")
                        if (vid and tuple(ref["path"]) == ("vlan-parameters", "access-vlan-name")
                                and persona in ("Library", "ACCESS_SWITCH", "AGG_SWITCH", "CORE_SWITCH")
                                and target_collection.get("status") == "list_parsed"
                                and not contradiction(persona, sid, "layer2-vlan", vid, target_side)):
                            numeric = target_collection.get("profiles", {}).get(vid)
                            if isinstance(numeric, dict):
                                actual = profile_body(numeric).get("name")
                                if isinstance(actual, str) and actual.strip():
                                    ref["role_vlan_name_review"]["wired_numeric_target_name"] = actual
                                    ref["role_vlan_name_review"]["wired_numeric_target_state"] = (
                                        "same_configured_name" if name == actual else "different_configured_name")
        elif ref["status"] == "unresolved" and ref.get("target") is not None:
            observations = alternatives(persona,sid,ref["target_module"],ref["target"])
            if observations:
                ref["target_alternative_observations"] = observations
    # Reuse actual WLAN role edges, not a guessed role inferred from an
    # SSID name. Different scope observations never establish GW binding.
    policy_targets = {r["target"] for r in references if default_gateway_policy_role(r)}
    if policy_targets:
        wlan_context = defaultdict(set)
        for ref in references:
            path = tuple(ref.get("path", ()))
            if (ref.get("source_module") == "wlan-ssids" and ref.get("target_module") == "roles"
                    and ref.get("target") in policy_targets and path
                    and path[-1] in ("default-role", "auto-default-role")
                    and ref.get("source_view") in ("effective", "saved", "library")
                    and ref.get("status") != "conflicting_observation"
                    and not any(ref.get(k) for k in ("collection_conflict", "source_body_conflict",
                        "target_body_conflict", "scope_identity_ambiguous", "source_collection_ambiguous",
                        "target_collection_ambiguous"))):
                wlan_context[ref["target"]].add((ref["persona"], str(ref["scope"]),
                    ref["source"], ref["source_view"], path[-1]))
        for ref in references:
            if default_gateway_policy_role(ref):
                ref["default_gateway_role_context"] = [
                    {"persona": p, "scope": s, "profile": name, "view": view, "field": field}
                    for p, s, name, view, field in sorted(wlan_context[ref["target"]])]
    # Compare exact WLAN and role identities across captured contexts.
    # No name similarity, deletion inference or graph promotion.
    for ref in references:
        if not default_gateway_policy_role(ref):
            continue
        target = ref["target"]
        evidence = {"library_wlan_state": "unqualified", "role_definition_observations": 0,
                    "wlan_definition_observations": 0, "conflicting_observations": 0,
                    "unqualified_views": 0,
                    "exact_wlan_role_edges": len(ref.get("default_gateway_role_context", []))}
        def observe(view, persona, sid, module, side):
            if view.get("status") != "list_parsed":
                evidence["unqualified_views"] += 1
                return "unqualified"
            if contradiction(persona, sid, module, target, side):
                evidence["conflicting_observations"] += 1
                return "conflicting"
            if isinstance(view.get("profiles", {}).get(target), dict):
                key = "role_definition_observations" if module == "roles" else "wlan_definition_observations"
                evidence[key] += 1
                return "observed"
            if individual(persona, sid, module, target, side).get("status") == "identity_observed":
                key = "role_definition_observations" if module == "roles" else "wlan_definition_observations"
                evidence[key] += 1
                return "individual_observed"
            return "count_confirmed_absence" if collection_count_qualified(view) else "unqualified"
        for module in ("roles", "wlan-ssids"):
            state = observe(library.get(module, {}), "Library", "", module, "library")
            if module == "wlan-ssids":
                evidence["library_wlan_state"] = state
            for side, index in (("local", local), ("effective", effective)):
                for persona, modules in index.items():
                    for sid, view in modules.get(module, {}).items():
                        if (persona, str(sid)) in ambiguous_scopes:
                            evidence["conflicting_observations"] += 1
                            continue
                        observe(view, persona, sid, module, side)
            # A positive keyed observation may exist without a collection view.
            for persona, scopes in direct.items():
                for sid, modules in scopes.items():
                    for read in modules.get(module, {}).get(target, {}).values():
                        if isinstance(read, dict) and read.get("status") == "identity_observed":
                            key = "role_definition_observations" if module == "roles" else "wlan_definition_observations"
                            evidence[key] += 1
        ref["gateway_lifecycle_evidence"] = evidence
    return references
