"""Static engineering tool catalog shared by navigation and task launchers.

No customer configuration, session preferences or identifiers are stored here.
"""
# Each entry: route, display label, icon, purpose, search aliases, fixed query.
NAVIGATION = (
    ("Workspace", (
        ("", "Overview", "overview", "Capture readiness and engineering opportunities", "dashboard home", {}),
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
        ("advisor", "Consolidation", "advisor", "Prepare review-only profile consolidation", "migration promotion remove override", {}),
        ("assignments", "Library assignments", "assignments", "Review shared profile placement and recipients", "assignment planning migration", {}),
        ("remediation", "Remediation verification", "remediation", "Revalidate and compare manual change outcomes", "preflight rollback verification", {}),
    )),
    ("Assurance", (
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
    ("advanced", "Scope precedence review", "sources", "Inspect observed higher-scope shadowing and conflicts.", "shadow inheritance override precedence", {"workflow":"shadow"}),
    ("advanced", "Policy variants", "compare", "Compare same-identity effective policy variants.", "policy differences cross function", {"workflow":"variants"}),
    ("advanced", "Policy rule review", "shield", "Investigate ordered rule conditions, overlaps and policy groups.", "acl rules security predicates", {"workflow":"rules"}),
    ("advanced", "Observed references", "impact", "Review positively observed reference targets.", "resolved dependencies consumers", {"workflow":"resolved"}),
    ("assignments", "Single-profile placement", "assignments", "Review one shared profile at selected destinations.", "bulk assignment single library placement", {"mode":"plan"}),
    ("assessment", "Profile identity review", "compare", "Inspect distinct names with case or whitespace similarities.", "identity collision profile name", {"mode":"identities"}),
    ("assessment", "Scope health", "assessment", "Inspect captured configuration consistency and evidence gaps.", "health deployment issue scope", {"mode":"health"}),
    ("assessment", "Optimization workload history", "drift", "Compare review workload across saved captures.", "historical optimization workload", {"mode":"history"}),
    ("assessment", "Customer assessment report", "report", "Open the private printable customer assessment.", "print customer report assessment", {"mode":"customer-report"}),
)
