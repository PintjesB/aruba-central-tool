"""Static engineering tool catalog shared by navigation and task launchers.

No customer configuration, session preferences or identifiers are stored here.
"""
OPERATION_TOOLS = {
    "replace": ("Replace a switch", "scopes", "Prepare a cutover checklist and verify the replacement against a later snapshot.", "switch replacement rma cutover migrate"),
    "reconcile": ("Reconcile inventory", "compare", "Compare an asset CSV with captured Central inventory by serial number.", "asset cmdb serial inventory mismatches"),
    "rollout": ("Site rollout readiness", "assignments", "Compare selected site requirements against a reference site.", "staging baseline site rollout readiness"),
    "inbox": ("Drift inbox", "drift", "Review grouped changes against a maintenance window and track decisions.", "drift review change window triage"),
    "ticket": ("Change ticket builder", "report", "Build a private draft and preview a redacted copy for sharing.", "change ticket cab rollback redaction"),
}

# Each entry: route, display label, icon, purpose, search aliases, fixed query.
NAVIGATION = (
    ("Workspace", (
        ("", "Overview", "overview", "Capture readiness and engineering opportunities", "dashboard home", {}),
        ("network-twin", "Network twin", "scopes", "Trace links, investigate incidents and simulate outages", "digital twin health telemetry monitoring topology VLAN wireless map outage rollback client MAC trace reports", {}),
        ("local-network", "Local network", "scopes", "Read device inventory and map LLDP neighbors", "SNMPv3 SSH local switches WLC wireless controllers topology network map neighbours", {}),
        ("find", "Find devices and profiles", "search", "Find captured objects by name or identity", "search inventory object finder", {"mode":"entities"}),
    )),
    ("Explore configuration", (
        ("scopes", "Inventory", "scopes", "Review devices, groups and scope membership", "sites switches access points", {}),
        ("report", "Configuration", "report", "Inspect saved, effective and inherited settings", "configuration explorer profiles", {}),
        ("library", "Library", "library", "Inspect shared definitions and observed usage", "shared profiles", {}),
        ("compare", "Compare", "compare", "Compare captured configuration between scopes", "diff settings", {}),
        ("sources", "Configuration sources", "sources", "Trace observed configuration origins", "inheritance precedence", {}),
    )),
    ("Engineering", (
        ("overrides", "Device overrides", "overrides", "Review local differences and inherited fallbacks", "redundancy local settings", {}),
        ("advanced", "Engineering", "advanced", "Find duplicate profiles, port patterns and references", "optimization dependencies", {}),
        ("nac", "NAC identities", "shield", "Inspect registrations, tags and authorization contexts", "mac authentication radius access policy", {}),
        ("impact", "Dependency impact", "impact", "Trace observed consumers and prerequisites", "reference graph impact", {}),
    )),
    ("Change planning", (
        ("operations", "Operations", "remediation", "Run cutover, inventory, rollout, drift and ticket workflows", "site change operations", {}),
        ("advisor", "Consolidation", "advisor", "Prepare review-only profile consolidation", "migration promotion remove override", {}),
        ("assignments", "Library assignments", "assignments", "Review shared profile placement and recipients", "assignment planning migration", {}),
        ("remediation", "Remediation verification", "remediation", "Revalidate and compare manual change outcomes", "preflight rollback verification", {}),
    )),
    ("Assurance", (
        ("log-tasks", "Log tasks", "assessment", "Investigate log errors and track fixes", "syslog events failures warnings local central tasks", {}),
        ("assessment", "Configuration assessment", "assessment", "Review engineering findings and dispositions", "health worklist risk", {}),
        ("standards", "Standards compliance", "standards", "Compare captured settings against a chosen baseline", "reference baseline", {}),
        ("drift", "Configuration drift", "drift", "Investigate differences between saved captures", "history changes", {}),
        ("trends", "Compliance trends", "trends", "Review historical standards evidence", "history compliance", {}),
        ("coverage", "Coverage", "coverage", "Inspect API reads, gaps and qualification", "diagnostics evidence", {}),
        ("filters", "Saved filters", "filters", "Reopen saved workspace filter selections", "presets shortcuts", {}),
    )),
)

WORKBENCHES = (
    ("scopes", "Switch security", "shield", "Review captured access security, authentication and dependencies.", "switch ports aaa security", {"mode":"security"}),
    ("scopes", "Wireless access", "wireless", "Compare SSID settings, AP variants and access dependencies.", "wifi wlan ssid access point", {"mode":"wireless"}),
    ("scopes", "Routing configuration", "routing", "Review SVI, VRF and routing profile evidence across devices.", "ip ospf bgp vlan interfaces", {"mode":"routing"}),
    ("scopes", "Device groups", "scopes", "Inspect group configuration and review-only membership or rename impact.", "group move rename", {"mode":"groups"}),
    ("scopes", "Scope membership", "scopes", "Check captured site, group and collection membership evidence.", "hierarchy site collection inventory", {"mode":"membership"}),
    ("compare", "Multi-scope comparison", "compare", "Compare exact profiles and fields across selected scopes.", "matrix diff", {"mode":"matrix"}),
    ("advanced", "Repeated port settings", "advanced", "Find recurring port configurations and mapping candidates.", "port interface access trunk", {"workflow":"ports"}),
    ("advanced", "Duplicate shared profiles", "library", "Review identical Library settings, usage and retention candidates.", "library duplicates consolidation", {"workflow":"duplicates"}),
    ("advanced", "Unresolved references", "impact", "Inspect missing or unqualified configuration reference targets.", "dependency evidence gaps", {"workflow":"references"}),
    ("library", "Service overlap", "compare", "Compare captured service definitions and explicit port sets.", "acl services overlap", {"mode":"services"}),
    ("assignments", "Multi-profile placement", "assignments", "Review several Library profiles at common destination scopes.", "library batch assignment", {"mode":"batch"}),
    ("report", "Configuration field search", "search", "Search captured field paths and exact values.", "search configuration settings", {"mode":"search"}),
    ("assessment", "Individual profile evidence", "coverage", "Investigate keyed collection and individual read evidence.", "keyed evidence diagnostics", {"mode":"keyed"}),
)

# Secondary workflows searchable without expanding default dashboard cards.
QUICK_WORKBENCHES = (
    ("scopes", "Guided practical review", "scopes", "Prepare targeted device, client and migration preflight commands.", "live refresh monitoring client authorization preflight", {"mode":"practical"}),
    ("assessment", "Combined consolidation scenario", "advisor", "Build bounded review scenarios using existing proposal gates.", "optimizer combined architecture migration", {"mode":"combined-optimizer"}),
    ("assessment", "Engineering projects", "advisor", "Reopen private snapshot-bound consolidation selections and notes.", "project change set plan", {"mode":"projects"}),
    ("assessment", "Audit rule collections", "shield", "Save and evaluate reusable declarative configuration checks.", "security audit collection rules", {"mode":"audit-collections"}),
    ("scopes", "Prospective inheritance review", "sources", "Review an existing ancestor definition and precedence boundaries.", "scope inheritance candidate source", {"mode":"prospective"}),
    ("advanced", "Role ACL destination analyzer", "shield", "Investigate captured IPv4 and IPv6 prefix criteria.", "acl destination ip vrf flow", {"workflow":"acl-flow"}),
    ("scopes", "Configuration topology", "scopes", "Explore captured scope membership and assignment observations.", "topology inheritance site group", {"mode":"topology"}),
    ("library", "Library assignment matrix", "assignments", "Compare Library profile bodies across captured device contexts.", "heatmap device profile visibility matrix", {"mode":"assignment-matrix"}),
    ("assessment", "Configuration placement optimizer", "advisor", "Rank candidate placements against explicit review objectives.", "optimization consolidation architecture", {"mode":"optimizer"}),
    ("assessment", "Custom configuration audit", "shield", "Evaluate typed literal field expectations in captured profiles.", "security audit rule compliance", {"mode":"audit-rules"}),
    ("advanced", "Policy flow analyzer", "shield", "Investigate hypothetical role and transport predicates.", "traffic flow tcp udp acl policy", {"workflow":"flow"}),
    ("scopes", "VLAN lifecycle review", "routing", "Review VLAN definitions, references, SVI protection and monitoring.", "vlan usage retirement lifecycle", {"mode":"vlan-lifecycle"}),
    ("advanced", "Port profile designer", "advanced", "Compare chosen shared fields across exact selected interfaces.", "port template reusable interface profile", {"workflow":"port-designer"}),
    ("drift", "Profile history timeline", "drift", "Track exact captured profile evidence through multiple snapshots.", "profile history changes timeline", {"mode":"timeline"}),
    ("assessment", "Network architecture documentation", "report", "Generate private printable captured configuration inventory.", "documentation architecture report pdf", {"mode":"architecture"}),
    ("library", "Network group definitions", "library", "Inspect address group definitions, exclusion chains and literal relationships.", "address object network group exclusions", {"mode":"network-groups"}),
    ("advanced", "Scope precedence review", "sources", "Inspect observed higher-scope shadowing and conflicts.", "shadow inheritance override precedence", {"workflow":"shadow"}),
    ("advanced", "Policy variants", "compare", "Compare same-identity effective policy variants.", "policy differences cross function", {"workflow":"variants"}),
    ("advanced", "Policy rule review", "shield", "Investigate ordered rule conditions, overlaps and policy groups.", "acl rules security predicates", {"workflow":"rules"}),
    ("advanced", "Observed references", "impact", "Review positively observed reference targets.", "resolved dependencies consumers", {"workflow":"resolved"}),
    ("assignments", "Single-profile placement", "assignments", "Review one shared profile at selected destinations.", "bulk assignment single library placement", {"mode":"plan"}),
    ("assessment", "Profile identity review", "compare", "Inspect distinct names with case or whitespace similarities.", "identity collision profile name", {"mode":"identities"}),
    ("assessment", "Scope health", "assessment", "Inspect captured configuration consistency and evidence gaps.", "health deployment issue scope", {"mode":"health"}),
    ("assessment", "Optimization workload history", "drift", "Compare review workload across saved captures.", "historical optimization workload", {"mode":"history"}),
    ("assessment", "Customer assessment report", "report", "Open the private printable customer assessment.", "print customer report assessment", {"mode":"customer-report"}),
) + tuple(("operations", title, glyph, description, aliases, {"mode": mode})
          for mode, (title, glyph, description, aliases) in OPERATION_TOOLS.items())

# Task-oriented entry points reuse existing routes and preserve snapshot context.
ENGINEERING_WORKFLOWS = (
    ("Read-only live investigation", ("Guided practical review","Scope membership","Individual profile evidence")),
    ("Investigate configuration", ("Configuration field search","Multi-scope comparison","Individual profile evidence")),
    ("Consolidate profiles", ("Duplicate shared profiles","Combined consolidation scenario","Engineering projects")),
    ("Review access policy", ("Switch security","Policy flow analyzer","Policy rule review")),
    ("Standardize and document", ("Audit rule collections","Network architecture documentation","Customer assessment report")),
)

# Each focused workbench appears once in the task launcher.
TOOL_GROUPS = (
    ("Inventory and troubleshooting", ("Guided practical review", "Scope membership", "Device groups", "Configuration topology", "Scope health")),
    ("Operations", tuple(tool[0] for tool in OPERATION_TOOLS.values())),
    ("Switching and routing", ("Repeated port settings", "Port profile designer", "VLAN lifecycle review", "Routing configuration", "Switch security")),
    ("Wireless and access policy", ("Wireless access", "Policy variants", "Policy rule review", "Policy flow analyzer", "Role ACL destination analyzer", "Network group definitions", "Service overlap")),
    ("Configuration analysis", ("Configuration field search", "Multi-scope comparison", "Unresolved references", "Observed references", "Scope precedence review", "Prospective inheritance review", "Profile identity review", "Individual profile evidence")),
    ("Consolidation and planning", ("Duplicate shared profiles", "Combined consolidation scenario", "Engineering projects", "Configuration placement optimizer", "Multi-profile placement", "Single-profile placement", "Library assignment matrix")),
    ("Audit, history and reporting", ("Audit rule collections", "Custom configuration audit", "Network architecture documentation", "Customer assessment report", "Profile history timeline", "Optimization workload history")),
)
