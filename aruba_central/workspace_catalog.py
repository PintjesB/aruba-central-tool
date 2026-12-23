"""Static engineering tool catalog shared by navigation and task launchers.

No customer configuration, session preferences or identifiers are stored here.
"""
# Each entry: route, display label, icon, purpose, search aliases, fixed query.
NAVIGATION = (
    ("Workspace", (
        ("", "Overview", "overview", "Start here: common tasks, findings and every tool.", "dashboard home", {}),
        ("find", "Find devices and profiles", "search", "Find a device, site, VLAN, role or profile by name.", "search inventory object finder", {"mode":"entities"}),
    )),
    ("Explore configuration", (
        ("scopes", "Inventory", "scopes", "Every device, site and group in this snapshot.", "sites switches access points", {}),
        ("report", "Configuration", "report", "See the settings at one device, site or group.", "configuration explorer profiles", {}),
        ("library", "Library", "library", "See the shared profiles and where they are used.", "shared profiles", {}),
        ("compare", "Compare", "compare", "Pick two devices to see which settings differ.", "diff settings", {}),
        ("sources", "Configuration sources", "sources", "Pick a device and profile to see which scope its settings come from.", "inheritance precedence", {}),
    )),
    ("Engineering", (
        ("overrides", "Device overrides", "overrides", "See which device settings differ from the inherited standard, and which may be removable.", "redundancy local settings", {}),
        ("advanced", "Engineering", "advanced", "Check profile references, repeated ports and duplicate profiles.", "optimization dependencies", {}),
        ("nac", "NAC identities", "shield", "See registered clients, their tags and the policies that apply.", "mac authentication radius access policy", {}),
        ("impact", "Dependency impact", "impact", "Pick a profile to see what uses it and what it needs.", "reference graph impact", {}),
    )),
    ("Change planning", (
        ("advisor", "Consolidation", "advisor", "Find copies of the same profile that could become one.", "migration promotion remove override", {}),
        ("assignments", "Library assignments", "assignments", "See where each Library profile is assigned and which devices it reaches.", "assignment planning migration", {}),
        ("remediation", "Remediation verification", "remediation", "Check a change you made in Central against a before and after snapshot.", "preflight rollback verification", {}),
    )),
    ("Assurance", (
        ("assessment", "Configuration assessment", "assessment", "Work through the findings in this snapshot, most useful first.", "health worklist risk", {}),
        ("standards", "Standards compliance", "standards", "Compare devices with a reference you trust.", "reference baseline", {}),
        ("drift", "Configuration drift", "drift", "See what changed between two snapshots.", "history changes", {}),
        ("trends", "Compliance trends", "trends", "See how results against one standard change over time.", "history compliance", {}),
        ("coverage", "Coverage", "coverage", "See what could not be read, so you know what the results leave out.", "diagnostics evidence", {}),
        ("filters", "Saved filters", "filters", "Reopen filters you saved on other pages.", "presets shortcuts", {}),
    )),
)

WORKBENCHES = (
    ("scopes", "Switch security", "shield", "See the access security settings captured for each switch.", "switch ports aaa security", {"mode":"security"}),
    ("scopes", "Wireless access", "wireless", "See the SSIDs on each AP and where their settings differ.", "wifi wlan ssid access point", {"mode":"wireless"}),
    ("scopes", "Routing configuration", "routing", "See routed interfaces, VRFs and routing profiles for each device.", "ip ospf bgp vlan interfaces", {"mode":"routing"}),
    ("scopes", "Device groups", "scopes", "See what each group configures and what changes if a device moves.", "group move rename", {"mode":"groups"}),
    ("scopes", "Site and group members", "scopes", "See which devices belong to each site, group and collection.", "hierarchy site collection inventory scope membership", {"mode":"membership"}),
    ("compare", "Compare several scopes", "compare", "Compare one profile across two to five devices, sites or groups.", "matrix diff multi-scope comparison", {"mode":"matrix"}),
    ("advanced", "Repeated port settings", "advanced", "Find ports with the same settings that could share one port profile.", "port interface access trunk", {"workflow":"ports"}),
    ("advanced", "Duplicate Library profiles", "library", "Find Library profiles with the same settings under different names.", "library duplicates consolidation duplicate shared profiles", {"workflow":"duplicates"}),
    ("advanced", "Unresolved references", "impact", "Find profiles that point to something this snapshot could not confirm.", "dependency evidence gaps", {"workflow":"references"}),
    ("library", "Service port overlaps", "compare", "Find service definitions that cover the same TCP or UDP ports.", "acl services overlap service overlap", {"mode":"services"}),
    ("assignments", "Plan several assignments", "assignments", "Pick Library profiles and scopes, then see which devices they reach.", "library batch assignment multi-profile placement", {"mode":"batch"}),
    ("report", "Find a setting", "search", "Search every captured setting by name or value.", "search configuration settings configuration field search", {"mode":"search"}),
    ("assessment", "Conflicting profile reads", "coverage", "Find profiles where Central returned different answers in one capture.", "keyed evidence diagnostics individual profile evidence", {"mode":"keyed"}),
)

# Secondary workflows searchable without expanding default dashboard cards.
QUICK_WORKBENCHES = (
    ("scopes", "Live checks", "scopes", "Get a read-only command that checks one device, client or migration in Central now.", "live refresh monitoring client authorization preflight guided practical review", {"mode":"practical"}),
    ("assessment", "Combined cleanup plan", "advisor", "Combine several cleanup suggestions and see their total effect.", "optimizer combined architecture migration combined consolidation scenario", {"mode":"combined-optimizer"}),
    ("assessment", "Saved projects", "advisor", "Reopen cleanup work and notes you saved for this snapshot.", "project change set plan engineering projects", {"mode":"projects"}),
    ("assessment", "Saved audit rules", "shield", "Save setting checks and run them again on any snapshot.", "security audit collection rules audit rule collections", {"mode":"audit-collections"}),
    ("scopes", "Inheritance preview", "sources", "Compare what a device uses now with the same profile at a higher scope.", "scope inheritance candidate source prospective inheritance review", {"mode":"prospective"}),
    ("advanced", "Destination rule check", "shield", "Pick a role and an address to see which captured ACL rules cover it.", "acl destination ip vrf flow role acl destination analyzer", {"workflow":"acl-flow"}),
    ("scopes", "Scope map", "scopes", "See how devices, sites, groups and assignments connect.", "topology inheritance site group configuration topology", {"mode":"topology"}),
    ("library", "Library profiles by device", "assignments", "See which devices use each Library profile, side by side.", "heatmap device profile visibility matrix library assignment matrix", {"mode":"assignment-matrix"}),
    ("assessment", "Placement ranking", "advisor", "Rank where a repeated profile could live: Global, site, group or Library.", "optimization consolidation architecture configuration placement optimizer", {"mode":"optimizer"}),
    ("assessment", "Check a setting everywhere", "shield", "Pick a setting and the value you expect to see which devices match.", "security audit rule compliance custom configuration audit", {"mode":"audit-rules"}),
    ("advanced", "Traffic rule check", "shield", "Pick two roles and a port to see which captured policy rules match.", "traffic flow tcp udp acl policy policy flow analyzer", {"workflow":"flow"}),
    ("scopes", "VLAN usage", "routing", "Pick a VLAN to see where it is defined, what uses it and what protects it.", "vlan usage retirement lifecycle vlan lifecycle review", {"mode":"vlan-lifecycle"}),
    ("advanced", "Port profile designer", "advanced", "Pick ports, compare their settings and draft one shared profile.", "port template reusable interface profile", {"workflow":"port-designer"}),
    ("drift", "Profile history", "drift", "Follow one profile through your saved snapshots.", "profile history changes timeline profile history timeline", {"mode":"timeline"}),
    ("assessment", "Network documentation", "report", "Create a private, printable inventory of the captured network.", "documentation architecture report pdf network architecture documentation", {"mode":"architecture"}),
    ("library", "Network groups", "library", "See the addresses in each network group and how groups overlap.", "address object network group exclusions network group definitions", {"mode":"network-groups"}),
    ("advanced", "Replaced settings", "sources", "See where a lower scope replaces a setting from a higher scope.", "shadow inheritance override precedence scope precedence review", {"workflow":"shadow"}),
    ("advanced", "Same name, different settings", "compare", "Find profiles that share a name but have different settings.", "policy differences cross function policy variants", {"workflow":"variants"}),
    ("advanced", "Policy rule overlaps", "shield", "Find policy rules that duplicate, overlap or contradict each other.", "acl rules security predicates policy rule review", {"workflow":"rules"}),
    ("advanced", "Profile references", "impact", "See which profiles use which other profiles.", "resolved dependencies consumers observed references", {"workflow":"resolved"}),
    ("assignments", "Plan one assignment", "assignments", "Pick one Library profile and its scopes, then see which devices it reaches.", "bulk assignment single library placement single-profile placement", {"mode":"plan"}),
    ("assessment", "Similar profile names", "compare", "Find profile names that differ only in case or spacing.", "identity collision profile name profile identity review", {"mode":"identities"}),
    ("assessment", "Site and group health", "assessment", "See which sites, groups or devices have conflicts or missing data.", "health deployment issue scope scope health", {"mode":"health"}),
    ("assessment", "Cleanup progress", "drift", "Compare how much cleanup work remains between snapshots.", "historical optimization workload optimization workload history", {"mode":"history"}),
    ("assessment", "Customer report", "report", "Open the private, printable assessment for this customer.", "print customer report assessment customer assessment report", {"mode":"customer-report"}),
)

# Task-oriented entry points reuse existing routes and preserve snapshot context.
ENGINEERING_WORKFLOWS = (
    ("Read-only live investigation", ("Live checks","Site and group members","Conflicting profile reads")),
    ("Investigate configuration", ("Find a setting","Compare several scopes","Conflicting profile reads")),
    ("Consolidate profiles", ("Duplicate Library profiles","Combined cleanup plan","Saved projects")),
    ("Review access policy", ("Switch security","Traffic rule check","Policy rule overlaps")),
    ("Standardize and document", ("Saved audit rules","Network documentation","Customer report")),
)

# Each focused workbench appears once in the task launcher.
TOOL_GROUPS = (
    ("Devices and sites", ("Live checks", "Site and group members", "Device groups", "Scope map", "Site and group health")),
    ("Switching and routing", ("Repeated port settings", "Port profile designer", "VLAN usage", "Routing configuration", "Switch security")),
    ("Wireless and policy", ("Wireless access", "Same name, different settings", "Policy rule overlaps", "Traffic rule check", "Destination rule check", "Network groups", "Service port overlaps")),
    ("Search and compare", ("Find a setting", "Compare several scopes", "Unresolved references", "Profile references", "Replaced settings", "Inheritance preview", "Similar profile names", "Conflicting profile reads")),
    ("Cleanup and assignments", ("Duplicate Library profiles", "Combined cleanup plan", "Saved projects", "Placement ranking", "Plan several assignments", "Plan one assignment", "Library profiles by device")),
    ("Audit and reports", ("Saved audit rules", "Check a setting everywhere", "Network documentation", "Customer report", "Profile history", "Cleanup progress")),
)

# Patch-cord jacket colour that identifies each drawer wherever its tools appear.
TOOL_JACKETS = dict(zip((group for group, _ in TOOL_GROUPS),
                        ("blue", "aqua", "orange", "yellow", "green", "slate"), strict=True))
