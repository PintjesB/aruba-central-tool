# Aruba Central Tool

Private, Central-only engineering toolbox for investigating saved configuration, comparing device functions and scopes, preparing consolidation reviews and checking changes. The browser workspace is read-only with respect to Central; it runs locally and can be used without credentials once a snapshot exists. A separate, restricted laboratory-only VLAN adapter is not production-qualified.

**Windows:** double-click `launch.cmd` in the repository root. It locates Python 3.11+, creates or reuses `%USERPROFILE%\.aruba-central-tool`, and opens the full local web workspace in your default browser. Keep the command window open; press Ctrl+C to stop. No dependency installation, repository update or Central collection is triggered automatically.

The equivalent manual PowerShell command is:

```powershell
python -m aruba_central app --directory "$env:USERPROFILE\.aruba-central-tool"
```

On Linux/macOS, use a private directory such as `~/.aruba-central-tool`. Select an existing snapshot, or enter transient API credentials to collect one. See [workspace workflows](#engineering-evidence-workflows), [safety boundary](#safety-boundary), and [the active product roadmap](docs/ACTIVE_ROADMAP.md).

## Repository layout

- `aruba_central/`: application package, collection and transport, configuration analysis, web UI, CLI implementations and pinned API catalog. Internal modules use package-relative imports.
- `tests/`: regression and browser tests.
- `.github/workflows/`: CI.
- `docs/`: development roadmap, functional audit and qualification notes.
- `launch.cmd`: Windows browser workspace launcher. `README.md` and Git metadata remain in the root.
- Use `python -m aruba_central` and package diagnostic modules. The redundant root Python compatibility launchers have been removed; use `python -m aruba_central.coverage_diagnostics`, `python -m aruba_central.live_collection_probe`, `python -m aruba_central.probe_vlan` and `python -m aruba_central.vlan_change` instead. No installation or third-party runtime dependencies are required.


The first deployment milestone remains safe Layer 2 VLAN consolidation in New Central. Broader engineering workflows are available for captured switch, gateway and wireless evidence. Tenant-specific authority, coverage and write/rollback qualification remain open.

## Quick start

Python 3.11+; no third-party dependencies. Run from a trusted workstation. Create a Central-scoped Personal API client with read-only permissions (GreenLake > Manage Workspace > Personal API clients). For EU tenants, omit CENTRAL_BASE_URL to detect de1/de2/de3 automatically. If configured, the preferred region is tried first; only a 401 triggers EU fallback. Ambiguous or other failures stop the scan. For non-EU tenants, set the exact regional API URL. Use scan --region-file /path/outside/repo/region.txt to load and save the selected region locally (CENTRAL_BASE_URL takes precedence). This is a read-only inventory probe, not a tenant identity check. Never put credentials into Git or chat.

Linux/macOS:
```bash
export CENTRAL_BASE_URL=https://de1.api.central.arubanetworks.com
read -r -p "Client ID: " CENTRAL_CLIENT_ID; export CENTRAL_CLIENT_ID
read -r -s -p "Client secret: " CENTRAL_CLIENT_SECRET; export CENTRAL_CLIENT_SECRET; echo
python -m aruba_central scan --output snapshot.json
python -m aruba_central report snapshot.json --output report.json
unset CENTRAL_CLIENT_ID CENTRAL_CLIENT_SECRET
```

Alternatively set CENTRAL_ACCESS_TOKEN instead of the client ID and secret. For PowerShell, set the environment variables locally using a secure secret prompt. Both commands refuse to overwrite existing output. The relative output names in CLI examples are illustrative; use absolute paths under your private workspace (outside the repository) for all customer captures, reports and region files. A scan writes raw profile and scope data locally, so treat the snapshot and report as confidential. The repository is public; do not commit customer data.

The scan discovers Global, site collections, sites, groups and device inventory, reads Library VLANs and shared assignments, and obtains committed local, effective and annotated effective VLAN views at discovered scopes for the selected switch persona (default ACCESS_SWITCH). The report compares full unannotated VLAN bodies and shows global deviations, exact duplicate local definitions, and potential redundant overrides. It does not assert that removal is safe. Array order, absent fields and explicit defaults are intentionally preserved. Unknown personas are listed separately. API failures are fatal rather than interpreted as empty configuration. Device-group reads may be restricted on dual-interface accounts; if so the scan stops.

## Review a saved snapshot

Run the report command again with a new output filename after upgrading. No API credentials or requests are required. The JSON includes a review entry for every local VLAN (even singletons), matching Global and Library content, per-device matching/missing/different coverage, and available effective annotations. The terminal displays anonymized aggregate counts. These are review suggestions, not migration plans. Exact equality does not prove equivalence; device coverage is limited to the scanned persona and does not authorize Global assignment.

### Default-aware review

The second-stage assessment distinguishes documented default candidates, explicit differences, multicast defaults requiring model/firmware validation, unresolved omissions, and the GET-only is-l3-vlan indicator. It does not rewrite profiles or treat omitted fields as proven equivalent. Verify actual SVI state and device behavior before migration. Library-only VLANs are reviewed at their existing scope, not automatically promoted globally. The terminal can display aggregate boolean values for allowlisted VLAN settings, but never names or customer identifiers.

## Device compatibility and dependency discovery

Use `python -m aruba_central inventory --region-file region.txt --output inventory.json` to discover all inventory entries (including APs, gateways and unknown personas). Use `python -m aruba_central scan-all --region-file region.txt --output all.json` to automatically scan every discovered qualified switch persona in one file. Use `--persona ACCESS_SWITCH` with `report` or `dependencies` to select a view from that file when multiple personas are present. Switch VLAN scanning currently supports ACCESS_SWITCH, AGG_SWITCH and CORE_SWITCH; other configuration adapters are not qualified. Known firmware defaults are resolved by a documented model/release ruleset; unlisted combinations remain unknown rather than inheriting another model's defaults.

Use `python -m aruba_central dependencies snapshot.json --output dependencies.json` with credentials to probe the dependency modules of a saved scan. Empty responses, permission failures and rejected requests are distinct; none proves a feature is unsupported. Then run `python -m aruba_central report snapshot.json --dependencies dependencies.json --output report.json` offline. Raw inventory and snapshots stay private.

## Unified tenant audit

Run `python -m aruba_central audit --region-file region.txt --output audit.json` to discover inventory, scan all qualified switch personas, probe dependencies and generate per-persona reviews in one read-only operation. The audit collects fresh configuration and dependencies in the same run to avoid combining stale or different-tenant snapshots. The output bundles the inventory, configuration snapshots, dependency evidence and reports. Unqualified device functions remain explicitly listed, and the bundle is never an executable migration plan.

### VLAN reference and monitoring evidence

The audit probes interface profiles, roles and port channels in addition to the original dependency modules. It indexes explicitly VLAN-shaped configuration fields, keeping wildcard, unknown and ambiguous expressions unresolved. Candidate paths and values remain in the private report; this is not a complete dependency graph. The audit also attempts the documented switch VLAN monitoring endpoint using the discovered inventory serial or stack identity. Responses are saved as evidence; schema and completeness must be validated before deriving operational equivalence. No profile is marked migration eligible.

### Offline audit comparison and reference preview

Run `python -m aruba_central review-audit audit.json --previous earlier-audit.json --output review.json` to regenerate the review and compare two captures without credentials or network requests. Omit `--previous` to review just one capture. Match scopes by ID and compare exact local, effective and Library bodies. The private report includes before/reference field differences and blockers per profile. Reference bodies are not predictions of actual post-change inheritance and no preview is executable. Region and Global scope checks are not independent proof of tenant identity; compare only captures from the same tenant.

### Inheritance evidence

Offline reference previews include observed Library assignments matching the VLAN endpoint, numeric instance and persona. They do not infer intermediate scope precedence or guarantee that deleting a local profile restores a Library assignment. Historical local removals include effective field differences and comparisons of available monitoring fields; exact or default-only differences are not proof of operational equivalence.

## Broader configuration audit

Run `python -m aruba_central config-audit --region-file region.txt --output config-audit.json` to discover the device functions and probe documented profile modules using committed local and annotated effective views. An optional `--persona ACCESS_SWITCH` limits the run. The catalog covers switch, AP, gateway and bridge candidate modules; unsupported requests, unknown shapes, duplicate profile identities and contradictory annotations are recorded as unqualified. Ethernet interface configuration is device-scoped. Profile keys and applicable personas are explicit documented adapters, not a universal API catalog. Global matches/differences are comparison evidence, not proof of a specific ancestor or of redundant configuration. Raw responses and per-field values remain private; the terminal shows counts. This audit is read-only and does not replace the VLAN dependency audit.

### Inspect this installation offline

Run `python -m aruba_central capabilities` to print the commands and workspace entries shipped in the package you are running. Add `--output private-capabilities.json` to save a new private JSON file instead. No capture, credentials, subprocess or tenant connection is needed.

The report distinguishes offline commands from live read-only collection and other explicit modes. For example, `dependencies` requires a live connection even though it takes a saved snapshot, while `compare-inventory` is offline. The local workspace can optionally refresh from Central. Selected separate module entrypoints are listed as present, not verified to run or authorized for production. The pinned main/qualification comparison is historical branch evidence, not a guess about your checkout's branch. The capability fingerprint identifies these inventory declarations, not a Git commit or full source build. No mode or count certifies tenant access, complete evidence, device behavior or writes.

### Offline configuration browser

Run `python -m aruba_central review-config config-audit.json --output review.html` and open the generated HTML locally. The dashboard includes coverage and finding counters, color-coded status, quick views, device function/module/scope/status filters, searchable and sortable paginated findings, side-by-side field differences, raw evidence and filtered CSV export. The offline review reparses saved raw responses using current adapters; explicitly zero metadata-only local responses can be qualified without new API requests. Ambiguous nonempty responses remain unresolved. Unqualified scopes are displayed explicitly, and the terminal reports anonymous response shapes for further adapter qualification. No API calls, credentials, server or external assets are needed. Both the input and HTML report contain confidential configuration evidence; keep them outside the repository and do not publish or upload them.

### Local configuration workspace

**Saved site comparison (offline):** Pick a persona and use its site IDs from the first report below (for example `2` and `12`). The second compares effective evidence at the reference and up to 50 distinct target sites within **one saved capture**; no Central connection, hardware or changes required.

```console
python -m aruba_central.site_comparison config-audit.json --persona ACCESS_SWITCH --list-sites --output private-sites.json
python -m aruba_central.site_comparison config-audit.json --persona ACCESS_SWITCH --reference 2 --target 12 --checks vlans --output private-site-review.json
```

Check groups: `switching`, `vlans`, `routing`, `wireless`, `services`. A `match` is limited to the requested captured modules. Partial, conflicted or mixed-time matches remain `unresolved`; an observed `different` can still have evidence gaps. A site with missing membership evidence is not proof of zero devices: valid devices without a known site and unusable/duplicate device-scope rows are reported separately. Keep reports private (0600 on POSIX; choose a protected destination on Windows). This is not a change plan or evidence of live service behavior.

**Saved switch replacement review (offline):** With two existing captures from the same tenant, list the captured switches of the same function in each. Use their exact scope IDs in the comparison. A scope ID may be reused, but the serials must identify different switches.

```console
python -m aruba_central.switch_replacement before.json --persona ACCESS_SWITCH --list-switches --output private-before-switches.json
python -m aruba_central.switch_replacement after.json --persona ACCESS_SWITCH --list-switches --output private-after-switches.json
python -m aruba_central.switch_replacement before.json --after after.json --persona ACCESS_SWITCH --source 3 --target 8 --confirm-same-tenant --output private-replacement-review.json
```

The comparison needs a later timezone-aware capture, matching API region and Global scope, and at least one other unambiguous device serial in both captures. These checks support continuity; they do not prove tenant identity. It compares captured local and effective VLAN, port, link aggregation, logical interface and port-profile settings separately, and switch system settings if captured. Exact saved VLAN-by-ID reads can supply missing fields in that same view. Contradictions or unresolved VLAN name/admin state remain evidence gaps; observed differences elsewhere can still be useful. No raw configuration values are exported, but identities, names and field paths remain private (0600 on POSIX; choose a protected destination on Windows). This does not collect data, configure devices or verify forwarding, uptime or cutover readiness.

Run `python -m aruba_central app --directory <private-audit-directory>` to open a loopback-only browser application. It lists saved configuration audit snapshots, opens the existing explorer, and compares two devices of the same persona within one snapshot. Device comparisons exclude infrastructure by default; explicitly select a module to include it. Exact differences do not prove behavioral equivalence.

Use a separate directory per customer. Existing workspaces require matching region, Global scope identity and common observed device serials before scoped collection and publication. These continuity checks are not authoritative tenant identification. Enter client ID, client secret and region directly in the browser and select Connect and refresh. Credentials and access tokens are held in process memory only for the audit and are not deliberately persisted, logged, or returned to the browser. The application cannot control browser password managers, OS paging or crash dumps; decline save prompts. For legacy automation, environment credentials with `--enable-refresh --region-file <region-file>` remain supported. Module coverage lists fully qualified modules first, distinguishes partial from unqualified scopes, and links to evidence. No scope is authorized for writes. Refresh creates a new private audit file; only one refresh can run at a time. The server binds to 127.0.0.1 on a random port, uses a random session URL, validates Host, refresh Origin/fetch metadata and a separate anti-CSRF form token, disables caching and framing, and does not log request URLs. Keep the local session URL private. Press Ctrl+C to stop. No dependencies or database are required.

### Deep catalog collection

The browser's Connect and refresh form defaults to Deep catalog. This adds committed and effective unfiltered reads at every discovered scope for documented profile collections without a qualified adapter, including modules not observed in assignments or Global configuration. Optimized Deep collection retains all collection-level reads and uses two representative individual reads for identical inherited, shared or default device profile bodies and annotations. A mismatch or failed verification expands the group. Exhaustive individual verification remains available (`--exhaustive-details` together with `--deep-catalog`). Fast catalog (`--targeted-catalog`) retains the structured scope reads, but expands supplemental unfiltered scope surveys only when current assignments, scoped data, Library or Global responses indicate settings. Unobserved supplemental device-local configuration can be missed in Fast mode; use full Deep collection for comprehensive discovery. Standard collection remains available for faster refreshes. For command-line audits, add `--deep-catalog` to `config-audit`; for environment-credential workspace refreshes, add it to `app`. Large tenants may require substantially longer refreshes. The terminal estimates additional requests before pagination, and Coverage distinguishes attempted scope surveys from count-confirmed responses. A rejected or unqualified read is not evidence of absence. Deep collection supports checkpoint recovery for qualified structured scope pairs, Library collections, raw catalog collections and keyed profile details. It does not qualify new write adapters or cover every keyed or specialized API operation.

### Additional module qualification and Library inventory

New captures retry ambiguous committed local responses with an unfiltered annotated committed view. Recovery requires complete count evidence and explicit non-inherited LOCAL or SHARED annotations on every returned object; conflicting or bare empty responses remain unqualified. Shared Library profiles are read once per applicable non-device-only module, with a separate assignment capture. Central NAC authentication profiles use the default tenant-level query, not per-device or per-persona queries. Library records and assignment responses are review evidence, not proof of assignment completeness or write authorization.

### Tenant-driven profile type discovery

The extended catalog adds DNS, NTP, SNMP, SNMP traps, logging, system information, MAC authentication, QoS queues, multicast membership, DHCP pools and gateway system/STP profiles, plus authentication servers. Applicability is a candidate adapter until live views qualify. Configuration assignments and the vendor SDK's read-only scope-maps evidence are captured once per audit to discover profile types and explicitly observed device functions. Missing or rejected scope-map responses remain unknown; observed modules without an identity adapter are reported separately, never queried using guessed identifiers. This catalog is not exhaustive. See the [PyCentral scope-map implementation](https://github.com/aruba/pycentral/blob/v2/pycentral/scopes/scope_maps.py) and [HPE configuration API reference](https://developer.arubanetworks.com/new-central-config/reference/).

### Unadapted profile evidence and Library comparison

When the observed assignment or scope-map inventories identify a module without a dedicated adapter, the audit attempts read-only Library and annotated committed/effective queries at the observed source scopes. Scope IDs, function selectors and module names are validated and repeated source queries are deduplicated. Raw evidence is available under Module coverage, explicitly unqualified and excluded from migration candidates. The Library browser also joins exact observed assignment identities and compares qualified local bodies of matching identities; absent assignments do not prove a profile is unused. All values remain in private local snapshots.

## Development roadmap

See [functional capability audit](docs/FEATURE_AUDIT.md) for implemented workflows and historical technical evidence. The sidebar toolbox holds every focused workbench in six colour-coded drawers on every page. **Find a tool or setting** (Ctrl K) also exposes secondary policy, precedence, reference, single-profile placement, identity, health, workload history and customer-report workbenches without adding more default dashboard cards.

See [ACTIVE_ROADMAP.md](docs/ACTIVE_ROADMAP.md) for current product delivery, usability priorities and acceptance. The original engineering roadmap is retained for historical reference.

### Audit progress and performance

The local workspace shows authentication/discovery, scoped configuration, Library, additional profile types and snapshot publication progress. It polls only the loopback server once per second while an audit is running, refreshes the snapshot list on completion, and displays sanitized failures. Current-phase counts and elapsed time are separate from estimated overall progress. When comparable completed captures exist, the application displays an approximate overall percentage and remaining duration; otherwise the overall estimate remains unavailable.

Scoped reads across modules within a persona, Library collections and additional profile types start with twelve concurrent read workers. At phase boundaries the collector may increase this budget to at most twenty-four based on successful GET latency, while retaining the shared nine-request-per-second limit. Direct Central HTTPS GET connections are reused per worker when supported; proxies and non-GET requests retain standard transport. Throttling causes shared cooldown and gradual rate recovery. OAuth token renewal is serialized; HTTP 429 retries share a cooldown across workers. Scope review occurs after capture so the Global baseline is available independently of request completion order. No modules or applicable scopes are skipped for speed. Actual latency and throughput depend on Central and its rate limits; validate against a live capture.

### Saved standards and exceptions

From Standards compliance, choose an approved baseline snapshot, reference device, module or all standard modules, and target scope. Run the assessment and save a named local version. The version pins the original snapshot checksum and module set; keep that snapshot in the private workspace. Select the saved version and a newer current snapshot to reassess it. Confirm same-tenant identity for historical comparisons. Use one workspace directory per customer.

Open a device result to approve an exact, complete observed profile deviation with a reason and expiry date. Missing reads cannot be approved. An approval applies only to the same standard version, device serial and exact before/after field values (or complete profile presence deviations). Legacy whole-profile approvals remain supported. Changed values or expiry require review again. Exception history preserves approvals and reasoned revocations; expired, revoked and currently unobserved approvals remain visible. The files contain private customer configuration: keep them with the audit snapshots and out of source control. They are local review records, not centrally authenticated approvals.

Bulk consolidation previews summarize selected proposals, source and destination recipients, scope/Library overlaps and preparation, verification and cleanup phases. Resolve overlaps and select destinations before export. Duplicate Library migration previews show assignment and reference worklists plus the retained profile's visibility for affected devices. These are review-only plans, not executable API operations.

### Interrupted collection recovery

The browser offers a new resumable collection, a fresh collection without checkpoints, or an eligible interrupted collection. Select the same collection depth and enter credentials again to resume. For CLI use, add `--checkpoint <private-path.db>` to `config-audit`, then repeat with `--resume` and a new output filename if interrupted. Checkpoint files contain private customer configuration, never credentials. Recovery is limited to 24 hours and checks region, inventory identities, firmware, scopes, membership, and the collection catalog. Failed or unqualified reads are retried; inventory, operational monitoring and configuration health are always collected live. Completed checkpoints are sealed after snapshot publication. Keep checkpoint files private and remove them manually when no longer needed.

Recovered evidence may have mixed capture times. Such captures cannot qualify fresh remediation verification. They are suitable only for inspection with the stated evidence limits.

### Engineering evidence workflows

- **API catalog reconciliation:** Coverage includes the separate May-November 2026 release-note register and pinned-catalog presence, including removed certificate families, new DAP contracts and excluded owned-MPSK endpoints. Run `python -m aruba_central.catalog_reconciliation` for the offline register, or add `--candidate <sanitized-catalog.json>` to compare configuration GET path templates and query-key variants against the pinned catalog. Catalog comparisons report rejected row counts and input qualification without retaining rejected values; differences from unqualified inputs require review. Coverage and the offline CLI also compare documented query-key variants across exact resource and selector paths in different API versions, and flag same-version selector changes and cross-version route-shape candidates without asserting equivalence. Add `--public-postman-collection <public-vendor-export.json>` to compare a structured public Postman v2.0/v2.1 collection offline; never supply a tenant collection. Only configuration GET path templates and enabled query-key names are extracted. This does not refresh the vendor collection or enable any new API call. The public Configuration APIs collection metadata was checked on 2026-11-29 and still reported revision 2026-04-14T09:49:57Z; newer release notes remain separate. The endpoint backlog reflects documented removal and privacy exclusions independently of historical request outcomes.
- **Dependency cycle evidence:** Impact reports observed directed cycle witnesses separately from shortest paths and unresolved boundaries, within the same captured context. Each witness retains the exact observed entry path from the selected object, distinguishing a cycle involving that object from a reachable cycle. Cycles are not automatically defects or proof of migration cycles. Duplicate scope collection records are ambiguous and cannot qualify dependency traversal, port reuse or inheritance recommendations. Duplicate scope IDs and mismatched source kinds also prevent exact recipient qualification in placement and migration worklists. Explicit interface VRF references are indexed for Ethernet, portchannel, VLAN and loopback interfaces; missing defaults remain unknown.
- **Review continuation:** After whole-plan revalidation or verification, continue with the same reconstructed selection manifest and explicitly confirm a saved same-tenant comparison capture. The continuation form checks its encoded submission against the server request limit; oversized selections require the offline CLI. The server independently validates the manifest and chronology each time. No approval is reused. Changed preflight evidence identifies affected scope/view contexts and prerequisite targets, with links to the original proposal and current dependency evidence. Assignment revalidation also compares collection qualification, relevant scoped read outcomes and keyed assignment identity evidence.
- **Actionable blockers:** Assessment identifies specific protected SVI, contradictory read, destination and inherited fallback blockers while retaining exact finding identities and local dispositions. Partially blocked promotion candidates also identify excluded destinations, remaining scoped options and captured conflict categories.

- **Configuration sources:** select a device, module and effective profile to compare saved and effective definitions through the scope chain and inspect Library assignment observations. A matching body alone does not prove the winning source.
- **Library assignments:** filter captured assignment tuples; preview single-profile and multi-profile placement, known and uncertain recipients, effective visibility, committed destination conflicts and candidate dependency order. Atomic-module collisions and cycles are explicit. Overlap may be intentional; neither assignment compatibility nor combined deployment is simulated.
- **Port consolidation:** compare saved and effective per-port settings, candidate shared fields and fields to retain locally before considering a reusable profile. No executable conversion is generated.
- **Policy variants:** group same-identity effective configuration bodies within one device function and compare device populations and differing fields. The largest group is not automatically the correct standard.
- **Policy rule review:** compare the documented default security-policy rule subset (explicit ordered RULE_ANY with ADDRESS_ANY or ADDRESS_ROLE). Show equal or broader earlier match candidates and different action bodies; preserve unknown rules. Role ACLs also compare ordered literal IPv4/IPv6 destinations within the same explicit source role and VRF, retaining action and counter-setting differences. Combined earlier destination prefixes are compared for mathematical coverage in the same role/VRF context, without implying enforcement or safe rule removal. The policy inspector compares literal same-protocol, same-axis TCP/UDP transport port clauses across rules. It also compares literal TCP/UDP service-port components and explicit IPv4/IPv6 HOST and NETWORK address components from referenced groups within the same captured context. These comparisons include observed exclusion-chain targets and identify direct captured exclusion references. A separate strict single-level subtraction review calculates literal address intervals when both same-family definitions contain only fully parsed HOST/NETWORK items and explicitly disable inversion and failover. Nested exclusions, omitted flags, unsupported items and actual device match semantics remain unqualified. Aggregate literal address union comparisons require fully parsed lists and retain exact address counts; these do not qualify effective group sets. The standalone Library network-group workbench includes groups without observed policy references, nested exclusion chains, cycle and unresolved-boundary evidence, and independent IPv4/IPv6 partition comparisons for explicitly mixed-family literal groups. Service review preserves independent keyed-only definitions without qualifying them for equality. Policy inspectors compare explicit protocol-only service references separately from port-set comparisons. Strict explicit TCP/UDP predicates compare both source and destination ports, role/any axes and equal TCP established settings. Combined earlier two-axis coverage identifies mathematical witnesses across multiple rules, not first-match enforcement. Cross-policy comparisons remain separate and include combined earlier coverage with distinct policy and rule occurrence witnesses. Numeric non-TCP/UDP protocol-only definitions have a separate equality review without inferred port defaults. Unsupported predicates remain unknown. Inspect captured policy-group order and same-context target visibility; cross-policy overlap does not establish resultant behavior. Ambiguous policy target collections and failed pagination cannot qualify visibility or absence.
- **Configuration assessment:** open the consolidated coverage, optimization, policy and recovery worklists; export a private assessment report. Counts can overlap and are not a health score.
- **Remediation verification:** review an individual override, promotion, Library reuse or duplicate-profile migration, or independently reconstruct an exported plan against a strictly newer same-tenant capture. Revalidate exact profile, prerequisite, membership and assignment evidence before manual changes; compare observed outcomes and collateral changes afterward. Export prior bodies and assignments for rollback review, not executable restoration.
- **Compliance trends:** assess up to 20 saved captures against one frozen standard using approvals effective at the capture time. Baseline-driven templates select modules, and optional field rules select exact captured paths.

- **NAC identities:** inspect MAC registration pagination and duplicates, static tags, tenant-level authentication profiles, identity stores, and exact authorization policies and captured rule occurrences. Trace matching condition values to configured VLAN and role attributes and device visibility. Keep policy defaults, rule conditions, role-name candidates and explicit role attributes separate. These are configuration observations, not simulated authentication outcomes. Named MPSK secrets are excluded.
- **Switch security:** inspect captured access security profiles, VLAN/port context and reference candidates.
- **Wireless access:** review SSIDs and downstream access dependencies; select a captured site, group or collection and compare effective SSID variants. Direct AP drilldowns retain exact identity; the selected SSID inspector traces qualified downstream effective dependencies and shows unqualified boundaries and cycle witnesses. Unresolved membership and incomplete collections remain separate.
- **Routing configuration:** review SVIs, VRFs, loopbacks, management interfaces and routing protocol profiles. Compare exact identities across captured device cohorts, including typed field differences between observed variants. Interface addressing and routing topology may intentionally differ. Explicit VRF references from interfaces, DNS, NTP, SNMP and role ACLs are compared against same-view definitions. Explicit inbound SVI policy associations are reviewed against captured policy definitions. Fleet routing rows expose effective VRF and SVI association review counts, not an operational compatibility verdict. No forwarding simulation is performed.
- **Device groups and scope membership:** inspect captured membership and hierarchy evidence, and review proposed group renames or membership changes without sending changes to Central.
- **Service overlap and multi-scope comparison:** inspect explicit service-port sets and compare selected scopes; unknown service operators and missing values remain unqualified.
- **Object and field search:** find devices, profiles, captured settings and exact field paths; inspect individual-read evidence without treating missing results as absence.

All these browser workflows are read-only with respect to Central. Complete reference coverage, semantic ACL overlap, operational behavior and production write qualification remain separate tasks.

### Consolidation advisor

Open Consolidation advisor for any saved configuration audit. It groups qualified reusable local bodies and recommends review of Global-matching overrides, exact repeated locals, existing Library reuse, conflicting definitions, VLAN default differences and possible Library placement. It also flags profiles with no observed assignments when assignment evidence exists. Inspect captured device and higher-scope coverage, select recommendations and export a private, non-executable change preview. The preview includes observed dependency evidence and sequences selected prerequisites before consumers, with reverse cleanup review and cycle detection. Destination prerequisite compatibility compares the exact proposed profile body against captured destination and recipient contexts, with separate Library absence, effective discrepancies, VLAN set evidence and uncertainty. Device-specific system settings and topology objects are excluded from generic promotion. All recommendations are blocked from automatic application pending inheritance, target support, dependency and rollback validation; the application performs no configuration writes.

### Laboratory VLAN change engine

To connect an actual saved advisor proposal to the restricted lab preflight without copying scope IDs or producing an executable plan, run `python -m aruba_central.vlan_review_qualification --directory <private-workspace> --output <new-json-file>`. Add `--live` to qualify one independently reconstructed supported proposal against fresh read-only Central evidence. Add `--preview <private-preview.json>` to qualify exactly one original exported consolidation selection rather than automatically selecting a candidate. The original snapshot and manifest must still validate, and unsupported explicit selections are never replaced by another candidate. With `--live`, an unsupported explicit choice performs no Central requests. It selects exact device-local override removal or explicit higher-scope promotion only; it does not reinterpret a Library reuse proposal as a different assignment. It checks exact saved source bodies, region, Global scope and same-function device identities, then reconstructs the restricted laboratory plan in memory. No plan is published, no mutation is attempted, and neither production suitability nor write permissions are inferred. The anonymous report also distinguishes unavailable candidates and unqualified live evidence. In automatic selection mode, even when no lab-compatible proposal exists, `--live` independently rediscovers matching switch scope identities and compares saved committed/effective VLAN bodies, source annotations, Library definitions, observed assignments and monitoring VLAN IDs with fresh GETs. The default scope budget is 20 (adjust with `--max-scopes`); unattempted and unqualified scopes remain explicit. The baseline is not a UI comparison or authorization. Action counts and fixed laboratory body rejection reasons are anonymous.

The package command `python -m aruba_central.vlan_change` implements the first **laboratory-only** write adapter. It is not exposed as a production Apply button. Do not use it on customer or production tenants until the adapter is qualified against a disposable lab tenant and operational rollback is proven.

Create a private plan from live evidence: `python -m aruba_central.vlan_change plan --mode remove --persona ACCESS_SWITCH --vlan <id> --source <device-scope-id> --output <private-plan.json>`. For repeated exact local VLANs use `--mode promote` or `--mode library`, repeat `--source`, and specify `--target <scope-id>`. The latter creates/reuses a shared VLAN and assigns it at the selected higher scope. The source set must exactly equal the observed destination recipients. Source device membership, exact committed/effective bodies, annotated source evidence, SVI exclusion, and operational VLAN fields are required. Only a restricted simple VLAN schema is supported; conflicting defaults, existing target assignments and unknown fields block the plan. No implicit Global local VLAN creation.

Before any lab mutation, run the independent read-only preflight: `python -m aruba_central.vlan_change preflight <private-plan.json> --output <private-preflight.json>`. It reconstructs the exact plan from fresh Central evidence, reports changed baseline sections or an unqualified capture, and performs no mutations. A matching plan does not verify write permissions or authorize production changes. Lab capture now requires confirmed scoped VLAN and assignment collection counts, confirmed SVI and selected dependency module counts, and exact preservation of captured dependency bodies. Existing private lab plans must be regenerated with the stricter capture before reuse; unsupported or uncounted responses block the lab workflow. The normal read-only audit is unchanged.

To qualify in an isolated lab only, review the private plan and its SHA256, then run `python -m aruba_central.vlan_change apply <private-plan.json> --approve <sha256> --lab-only --journal <private-journal.jsonl>`. Credentials can be supplied by prompt (secret masked) or existing environment variables; they are not saved. The plan is regenerated from live evidence before any write. Creates and assignments precede source deletes. Each acknowledged operation is journaled, read back and compared with the expected direct state, full device effective VLAN bodies and captured source monitoring fields. Rollback reverses known acknowledged writes only when direct state still matches the expected transition. Uncertain responses or external drift stop for manual recovery; writes are never automatically retried. A completed verification is not proof of uninterrupted traffic, hardware equivalence, or production qualification. Journals contain confidential config; use a private directory.

For an interrupted laboratory transaction, run `python -m aruba_central.vlan_change inspect-journal <private-journal.jsonl> --output <private-recovery.json>` to reconstruct durable acknowledged operations and identify a pending, unverified or truncated record without contacting Central. Add `--live` to compare the candidate direct states with fresh read-only evidence. Neither an acknowledgement nor a matching candidate establishes actual causation, complete propagation, or safe rollback. The inspector never writes, retries or compensates. Automatic compensation in the original lab transaction stops if selected dependency bodies have drifted. A new Library definition is blocked if any captured assignment already references the missing VLAN.

Contracts: [create VLAN](https://developer.arubanetworks.com/new-central-config/reference/createlayer2vlanl2vlanbyid), [delete VLAN](https://developer.arubanetworks.com/new-central-config/reference/deletelayer2vlanl2vlanbyid), [Library assignment and unassignment](https://developer.arubanetworks.com/new-central/docs/working-with-library-profiles), [inheritance](https://arubanetworking.hpe.com/techdocs/VSG/docs/002-central/central-020-config-model/). Simulated transaction tests are not live API qualification.

### Workspace navigation

Specialist workbench reset links retain the current workspace mode. Reference worklists show core filters first; expand Advanced filters for exact source, conflict, target and evidence selectors. Active advanced filters remain visible after applying them.

Worklists prioritize the primary engineering task, then supporting observations and detailed capture qualifications. Expand the inline evidence explanations when needed. Missing or conflicting evidence remains explicit; a compact presentation does not change qualification or approval gates.

Specialized workbenches show their own context in the browser title and top bar, with a clickable parent breadcrumb back to the selected snapshot's main section.

The browser workspace opens on a task-oriented overview of the selected audit. Use the common task shortcuts, clickable inventory/Library metrics, or searchable Engineering toolbox cards. The grouped sidebar can collapse sections and switch to an icon-only layout; the current page's group opens automatically. Press Ctrl+K (Command+K on macOS) to find pages and specialized workbenches by technical terms such as SSID, BGP, VLAN, or ACL, or open a search of captured object names or configuration fields using the entered terms. Searches run only after choosing a search result and stay within the selected local snapshot. Selected snapshots remain in navigation links. Inventory supports device-function, scope-kind and read-evidence filters; reviewable pairs and count-qualified pairs are separate. Long pages provide a collapsed jump-to-section control that opens on demand. The sidebar keeps the brand and read-only status visible while its navigation scrolls independently. Multi-profile placement uses compact grouped profile and destination pickers side by side on wide screens and stacked on narrow screens. Search and Selected only preserve exact checkbox selections. Single-profile placement uses the same destination picker. Exact JSON and scope identifiers remain available in a disclosure. Short evidence tables use a narrower layout, checkbox columns stay narrow, and unnecessary pagination controls are hidden for tables with at most 30 records. Empty worklists show a compact neutral message instead of empty headers, filters and export controls. Multi-profile placement keeps its review action above the pickers; preview requires both valid selections or an explicit function change. Same-name destinations within a scope kind show exact scope IDs, selection limits disable further unchecked items, and submitted review results and export links are hidden while the selection differs from the submitted review. After a successful review, the selection editor is collapsed behind a concise Edit selection summary so the evidence and export controls appear first. Searchable tables have a View menu for compact rows, optional columns and restoring the default layout. Column visibility does not change search or filtered CSV contents. Wide searchable worklists keep their trailing review/action column visible during horizontal scrolling. Long paginated worklists retain their column headers while scrolling; search can be cleared with the clear control or Escape, and filtered empty worklists retain only the useful controls. Status text in metric cards uses smaller typography than counts and ratios. Library tools appear together in a compact action bar. The mobile sidebar uses a dismissible drawer. Consolidation is task-first, with grouped recommendations, filters, pagination, a side inspector, a selection bar and non-executable preview export. Engineering findings have separate views for repeated port settings, shadowed configuration, duplicate Library profiles, unresolved reference evidence and observed references. Configuration, Library and Compare show compact tables with structured details and optional raw evidence. Coverage is a separate diagnostic view. The original full evidence report and CSV export remain available from Configuration. Only UI preferences (light/dark mode, compact sidebar and collapsed navigation groups) are retained in browser session storage. Table appearance is local to the displayed page; no customer identifiers or configuration values are stored there. All assets are local, and the browser remains read-only.

### Operational VLAN evidence

New configuration audits also collect best-effort switch VLAN monitoring using discovered switch identities and the existing read-only monitoring query. The device overrides and consolidation inspectors distinguish saved and effective configuration from observed VLAN name, monitoring status, and tagged/untagged port membership. Older snapshots display monitoring as not collected. Monitoring failures do not invalidate the configuration capture. Reported VLAN status is not the configured enable field; neither omitted settings nor observed monitoring status establishes multicast behavior or migration safety. Refresh once to collect monitoring evidence.

## Safety boundary

The normal collector, browser workspace, qualification utilities and review exports never issue Central configuration mutations. OAuth token issuance can use POST. Local browser POSTs can update private review records, initiate read-only collection or validate manifests; they are not Central writes. The standalone laboratory VLAN adapter has explicit mutation operations and guarded compensation, requires separate approval and is never exposed as a browser Apply action. Do not use it against production. Candidate findings and review exports are not executable plans. Central APIs include alpha and versioned contracts; real tenant response shapes, group access, annotation semantics and Classic/New authority remain subject to qualification. Scope IDs are strings, not floating-point numbers.

Active release acceptance covers supported read-only workflows and their usability. Historical technical limitations do not block read-only product delivery; existing execution safety gates remain unchanged. Exact configuration equality is not proof of operational equivalence. No full Deep refresh is needed to use the offline toolbox.

## References

- [Authentication](https://developer.arubanetworks.com/new-central/docs/generating-and-managing-access-tokens)
- [Scope IDs](https://developer.arubanetworks.com/new-central/docs/how-to-get-scope-ids)
- [Local profiles](https://developer.arubanetworks.com/new-central/docs/working-with-local-profiles)
- [Library profiles](https://developer.arubanetworks.com/new-central/docs/working-with-library-profiles)
- [VLAN reads](https://developer.arubanetworks.com/new-central-config/reference/readlayer2vlan)
- [Device inventory](https://developer.arubanetworks.com/new-central/reference/getdeviceinventoryv1)
- [Device groups](https://developer.arubanetworks.com/new-central-config/reference/getdevicegroupsv1)

Run unit tests: `python -m unittest discover -s tests -v`.

## Live collection qualification

After a fresh Deep catalog refresh, run `python -m aruba_central.coverage_diagnostics --directory <private-workspace>` to print aggregate collection diagnostics for the latest snapshot. Optionally select a snapshot filename with `--snapshot`. No credentials or network calls are needed. The export contains allowlisted vendor endpoint templates, statuses, HTTP outcomes and aggregate counts, not device serials, names, scope identifiers, MAC addresses or profile contents. Review counts for customer confidentiality before sharing. A successful response does not prove completeness. Never upload the underlying private snapshot.

For consolidated offline roadmap qualification, run `python -m aruba_central.coverage_diagnostics --directory <private-workspace> --roadmap-qualification --output <new-json-file>`. This reinterprets the selected saved snapshot with current collection parsers and combines anonymous membership, platform mapping, collection metadata, keyed, applicability and engineering evidence. The capture must remain unchanged throughout the run. No Central requests, configuration changes or credentials are required. The report does not establish unavailable vendor contracts or authorize changes.

### Focused live validation without a full Deep collection

Use `python -m aruba_central.live_collection_probe --directory <private-workspace>` to sample current Ethernet interface, SNMP and network group collection contracts and keyed detail responses. The tool uses the latest snapshot's region, rechecks inventory and scope continuity, and prompts for credentials if they are not already available in the environment. Optional repeatable `--module` selects supported modules; `--sample` sets a limit of 1 to 4 devices per function and identities per view. Output contains aggregate read statuses, counts and HTTP errors only. It does not replace the saved snapshot or establish complete coverage. Review the counts before sharing.

### Site assignment qualification

Run `python -m aruba_central.live_collection_probe --directory <private-workspace> --site-assignment --output <new-json-file>` with the existing Central-only credentials. This optional, bounded read-only check uses the documented `site-assigned=ASSIGNED` and `site-assigned=UNASSIGNED` inventory filters, count-qualified baseline inventories before and after the partition reads, and existing Central scope discovery. It reports anonymous partition overlap, missing/extra records, metadata drift and observed site-correlation counts. A reconciled partition is reported assignment-status evidence, not proof of tenant identity, site-collection absence, exclusive configuration authority or inheritance. No new credentials, external platform access or mutations are required. A failed count or identity check stops qualification rather than guessing.

### Remaining membership qualification

Run `python -m aruba_central.live_collection_probe --directory <private-workspace> --membership-qualification --output <new-json-file>` with existing Central credentials. The bounded check reconciles each unambiguous discovered device group with the documented exact `deviceGroupName` inventory filter, checks site collection parent fields and reported site/device counts, and independently reads literal `isProvisioned` Yes/No filters. Before/after counted inventory and shared scope observations must agree. Group names are used only as query selectors; returned serials, entity IDs and counts are reconciled. Unknown group coverage, missing or null parent fields, filter failures and contradictory observations remain explicit. Platform fields and previously captured identity evidence are included as anonymous counts. This does not establish exclusive New/Classic authority, full model/firmware support, authoritative tenant identity or inheritance. No lab, external platform, private selector export or mutation.

### Performance qualification

To measure local processing on an existing saved capture, run `python -m aruba_central.local_benchmark --directory <private-workspace> --repeat 3 --output <new-json-file>`. Optionally specify `--snapshot <filename>` to compare the same capture across revisions. This reports per-stage wall and CPU timings, cache-hit timings and aggregate counts, without contacting Central, exporting customer identifiers or modifying the snapshot. OS filesystem caching is not disabled; compare on the same machine and workload. Add `--ui` to measure optimization worklists, scope health, individual and grouped configuration search, and server-side rendering of the assessment, health, customer report and one captured device review. The search uses a fixed synthetic term (`vlan`); only aggregate counts and rendered byte sizes are reported. Browser interaction latency is not measured. This is separate from live collection acceptance.


Track implementation and live acceptance in [issue #170](https://github.com/PintjesB/aruba-central-tool/issues/170). Use `python -m aruba_central.live_collection_probe --directory <private-workspace> --performance --sample 1 --output <new-json-file>` to compare complete annotated typed and unfiltered reads, test page limits 100 and 500, and check immediate conditional GET behavior. The bounded probe does not reuse configuration across audits, qualify a module's complete applicability, or authorize changes. A 304 only establishes immediate conditional behavior for the same selector; inheritance and deletion invalidation remain unqualified. No comprehensive multi-scope configuration export has been identified in the current API catalog.

After a fresh Deep collection, use `python -m aruba_central.coverage_diagnostics --directory <private-workspace> --output <new-json-file>`. Both output commands refuse to overwrite existing files. The workspace displays overall estimated progress, a read-only preview of completed structured modules during collection, and collection performance history for the five latest saved snapshots. The preview is not a complete snapshot and is unavailable to change planning. Compact snapshots retain the existing JSON schema; an optional small fingerprint-bound performance sidecar accelerates historical comparisons. The original capture remains authoritative. All request reduction and throughput claims require comparable live acceptance.

For paired Deep collection acceptance, choose the exact prior benchmark filename and the exact newer fresh Deep snapshot, then run:

```shell
python -m aruba_central.coverage_diagnostics --directory <private-workspace> --snapshot <new-filename> --baseline <prior-filename> --performance-acceptance --confirm-same-tenant --output <new-json-file>
```

The report checks chronological order, region/Global/common-serial continuity, exact scope topology, Deep adaptive strategy, no resumed evidence, retained exact selectors and prior qualified observations, duplicate selectors, timing and HTTP GET metrics. It rejects rate-limit observations for the improvement verdict. It reports observed reductions only when both duration and GET attempts decrease without the stated regressions. A positive verdict is not authoritative tenant identity, unchanged configuration semantics, exhaustive coverage, incremental reuse qualification or production authorization. This is an offline comparison of two actual measured captures, not another Central run.

### Tenant snapshot names

Optionally enter a tenant/customer name in the connection form. New snapshots include a filesystem-safe version of that label in the filename, and the exact display label in private snapshot metadata. The label is operator supplied (not an authenticated tenant identifier), is not included in anonymous diagnostics, and does not replace the existing workspace identity guard. Previously saved snapshots are unchanged. Keep one workspace directory per customer.


### Validate an exported consolidation preview offline

New consolidation preview exports include a selection manifest bound to the exact
saved snapshot file in the local workspace. To independently re-derive the selected
proposals, recipient counts, destination choices and review export gates:

```shell
python -m aruba_central.review_manifest --directory <private-workspace> --preview <consolidation-preview.json>
```

Use the original, unchanged snapshot in the same workspace. Older exports
without a manifest must be exported again. The validator ignores client-provided
proposal bodies and bulk summaries; it reconstructs the selection from the
capture. A passing result qualifies the local review selection only, not the
contents of every exported field, live state, authorization, deployment,
or permission to execute. To create a fresh private review artifact containing
only independently reconstructed proposals, selected destinations, recipient
evidence and review order, add `--reconstruct-output <new-private-review.json>`.
The file is created exclusively and only when review export gates pass. It
remains non-executable and bound to the original capture. Do not transfer
these private exports to the public repository.


### Measure local browser responsiveness (optional)

The regular local benchmark measures server-side analysis and HTML generation.
To additionally measure real browser navigation, DOM size and on-demand
evidence loading, install the optional Playwright package in your local
Python environment, then run:

```shell
python -m aruba_central.browser_benchmark --directory <private-workspace> --repeat 3 --output <new-report.json>
```

Use `--browser <existing Chromium, Chrome or Edge executable>` to use a local
browser rather than installing the Playwright Chromium binary. Otherwise,
install that binary with `python -m playwright install chromium` if needed.
The benchmark uses a temporary loopback workspace server, blocks external
page requests, does not contact Central and reports aggregate measurements only.
Navigation timings include server work, HTTP, DOM initialization and two
animation frames, not measured visual paint or production deployment behavior.
The reviewed snapshot is warm; the first visit may still populate other caches.

### Combined offline qualification

When sharing the local performance, keyed qualification and browser benchmarks together, run one command against a saved capture. The suite chooses the snapshot once, verifies that the file has not changed between stages, and writes one aggregate JSON file only after the reports succeed. It also independently validates advertised individual consolidation review choices (up to 200, with explicit coverage and rejection counts) and summarizes observed destination impact. This is not deployment or write qualification. It makes no Central API requests. The individual report commands remain available. The standard suite does not require Playwright or a browser. Browser measurements are explicitly marked `not_requested` unless enabled with `--include-browser` or `--browser <executable>`.

```powershell
python -m aruba_central.qualification_suite --directory "$env:USERPROFILE\.aruba-central-tool" --repeat 3 --output "$env:USERPROFILE\Downloads\aruba-qualification-suite-$(Get-Date -Format 'yyyyMMdd-HHmmss').json"
```

For optional real browser measurements, append `--include-browser` to use Playwright Chromium, or `--browser <existing browser executable>` to use an installed Chrome or Edge browser. CI retains automated browser tests.


### Verify an exported review plan against a newer saved capture

After independently reviewed manual changes, use the original preview or reconstructed
review artifact and an exact newer snapshot filename:

```sh
python -m aruba_central.plan_verification --directory /private/workspace --preview /private/preview.json --after config-audit-newer.json --confirm-same-tenant --output /private/plan-verification.json
```

Only the original selection manifest is trusted; the prior plan is independently
reconstructed from its unchanged snapshot. Each proposal is compared against the
newer capture. Destination prerequisites are also compared at the original proposed body and recipient contexts; this does not establish current membership or causation. Keep the output private. Collateral observations may include other
selected proposals; this is not a deployment replay, causal attribution, or approval.
No Central requests or writes are performed.


### Revalidate before manual changes

In **Remediation verification**, choose the original private preview file and
select **Revalidate captured plan before manual changes**. The workspace
reconstructs the original selection and compares its exact proposals, dependency,
recipient, destination and Library assignment evidence against a newer saved
capture. Transitive graph edges, prerequisite definitions and qualification changes are retained, including target bodies that changed without a change in status. Changed evidence or unverified device identity requires a new review.

The offline CLI is also available:

```sh
python -m aruba_central.plan_preflight --directory /private/workspace --preview /private/preview.json --current config-audit-newer.json --confirm-same-tenant --output /private/revalidation.json
```

Neither this nor post-change verification establishes live preflight, deployment,
permissions, recovery or execution authorization.

### Historical offline qualification

To add history timings and evidence counts to the existing anonymous qualification
suite, pass `--confirm-history-same-tenant` and optionally `--previous` with the
exact other saved snapshot filename. Without `--previous`, the next older file in
the existing modification-time ordering is selected. Use this option only for
captures of the same tenant. Both selected files must remain unchanged throughout
the suite. No Central requests are made.


### Multiple customer workspaces

Launch the application with explicit, existing, separate customer directories:

```powershell
python -m aruba_central app --directory "$env:USERPROFILE\.aruba-central-tool" --customer-directory "$env:USERPROFILE\Central-Customer-B"
```

Repeat `--customer-directory` for additional customers (up to 12 workspaces total). The local customer selector opens independent session URLs and never moves captures or review records between directories. The existing single-directory command remains unchanged. Multi-customer mode requires separate transient credential entry and allows only one collection at a time; environment-credential refresh is disabled. Directory names are local labels, not authoritative Central tenant IDs. Use separate directories and verify customer identity before entering credentials.

The anonymous engineering qualification includes fixed-category multidimensional policy, ordered policy sequence, VRF and inbound SVI policy evidence counts. Planner qualification summarizes destination prerequisite states for independently validated choices. These are aggregate observations, not live acceptance or operational completeness.

NAC policy inspection includes joint explicit VLAN/role candidates by exact captured occurrence and same-device visibility, plus shared identity-store consumers across authentication and authorization. The anonymous engineering report includes configuration-only NAC qualification without reading registration records or exporting private values. No rule selection, policy pairing, or client authorization is inferred.

Anonymous engineering qualification also includes bounded standalone Library service and network-group evidence, exclusion-chain states, mixed-family partition comparisons and combined cross-policy coverage separated between captured sequences and Library previews. Private identities, addresses and service values are not exported.

### Migration review evidence

Plan revalidation retains exact destination and recipient contexts even for profiles with no extracted references. It compares collection/individual read qualification and exact keyed assignment observations. Primary and collateral verification reject ambiguous device scope or serial identities. Reconstructed plans and browser previews distinguish possible overlap due to unresolved membership from confirmed export blockers. Proposed-body prerequisite review traces observed downstream definitions within each exact destination/recipient context, with bounded traversal and no cross-context substitution. Plan verification reports changed downstream edges and target bodies separately from direct prerequisites and context changes. Library promotion verification distinguishes observed assignment inventory from contradictory independent reads. None of these checks establish live deployment, safe cleanup or rollback.


### Configuration engineering workbenches

The workspace includes the following captured-evidence tools:

| Workbench | Review capability |
|---|---|
| Configuration topology | Focus a scope and inspect explicit device membership and assignment record counts. |
| Library assignment matrix | Compare exact Library definition bodies and captured effective visibility across devices. |
| Placement optimizer | Rank existing review candidates by propagation, Library preference or conditional definition reduction. |
| Custom configuration audit | Evaluate typed literal expectations and field presence across captured effective profiles. |
| Policy flow analyzer | Compare hypothetical role, protocol and port criteria with supported captured policy predicates; retain unqualified rules. |
| VLAN lifecycle | Investigate configuration variants, dependencies, SVI observations and captured monitoring. |
| Dependency graph | Trace resolved direct consumer and prerequisite edges in one exact context. |
| Port profile designer | Select captured ports and common literal fields, preserving divergent and protected local fields. |
| Profile history timeline | Compare one exact profile through up to ten saved captures with explicit continuity checks. |
| Network architecture documentation | Print or export a private inventory of captured scope membership, profile identities and assignment evidence. |

These are offline engineering review tools. They do not establish complete topology, behavioral simulation, client authorization, device applicability, globally optimal placement, actual deployment or safe changes. Architecture export includes private names and identities, not captured profile bodies or registration records.


### Reusable engineering workflows

The multi-level dependency graph shows bounded resolved paths in a single captured context. Combined consolidation scenarios rank alternatives and admit proposals through existing manifest review gates; overlapping or unqualified candidates remain excluded, and additional propagation is excluded by default. Prospective inheritance review compares an explicitly selected observed ancestor definition while preserving unknown precedence and routing protection boundaries.

Save validated snapshot-bound engineering projects with private notes and reopen them for plan revalidation or manual change verification against another capture. Save validated declarative audit collections locally, evaluate them across captures, and use exact cohort/profile selectors in individual audits and reusable audit collections. Unknown membership and unavailable profile evidence remain distinct from literal rule mismatches.

The role ACL destination analyzer investigates captured IPv4/IPv6 prefixes, source roles and VRFs. NAC policy inspection compares exact captured condition occurrences and candidate enforcement attributes without claiming policy selection. The private architecture report also provides a native Excel workbook containing inventory, membership, qualified profile identities, coverage and assignment observations rather than profile bodies or client registrations. Use Ctrl+K to open these engineering workbenches.

These workflows are review-only. They do not establish actual authorization, complete inheritance simulation, globally optimal consolidation, safe writes or verified rollback.

### Workbench refinements

Filter Library assignment matrices by profile identity and device name or ID before pagination. Custom audits and reusable rule collections support numeric threshold comparisons (less than, at most, greater than, at least) without coercing strings or booleans. Reusable audit results show bounded per-rule evidence and exact profile links; private exports retain the bounded full result. Engineering projects link to their validated original capture and enforce finite JSON and UTF-8 manifest size limits. Profile timelines do not infer order between captures with equal timestamps and link back to captured anchors. VLAN lifecycle review explicitly protects VLAN 1. Port design exposes exact prerequisite paths and contexts. Native Excel output validates sheet names and cell lengths and includes a workbook view for frozen panes.

### Project revisions and cohort engineering

Create an immutable engineering project revision from a saved project. Each new manifest must independently pass the existing offline selection gates; parent/child links do not establish configuration equivalence. Compare proposal IDs and destinations only when both selections validate against the identical snapshot binding. Use the combined optimizer's optional three-objective comparison to examine separate bounded scenarios; this is not a global optimization guarantee.

Reusable audit collections accept typed `one_of` and `none_of` value lists and can export a private Excel workbook containing rule definitions, collection coverage and bounded observations. Focus a topology scope to inspect known and uncertain recipients and open its Library assignment matrix. Role ACL destination queries accept exact CIDRs as well as addresses, distinguishing partial prefix overlap from full literal coverage. NAC condition comparisons prioritize the selected captured rule occurrence. None of these workflows authorize changes.

The filtered assignment matrix also exports its current bounded window as a private Excel workbook, including exact filter, cohort and pagination metadata. It is not a full unfiltered export.

### Planning, reusable reviews and audit history

A captured plan whose existing offline revalidation evidence matches can be saved as a new independently validated project bound to the newer capture. Saved projects export reconstructed private Excel workbooks with ordered proposals, source scopes, recipient evidence and direct prerequisites. The placement optimizer and combined scenario views can be restricted to an exact function or configuration family before ranking.

Save a check directly from the custom audit form as a reusable collection. Compare saved audit collections on two confirmed same-tenant captures; qualified exact device/profile outcome transitions are separated from unmatched or unqualified observations and coverage. These are literal observed outcomes, not compliance certification.

VLAN lifecycle review supports an explicit scope cohort and optional proposed VLAN name, separating count-confirmed absence, unknown definition evidence, literal name differences and protected VLANs. Port profile design includes a captured device/port picker and an optional bounded literal target template for comparing existing field values and inspecting prerequisites. The selected template is not a validated API payload. None of these workflows authorize production writes.

### Reusable templates and configuration consistency

The port designer includes private, named literal field templates. Save and reload validated field collections within the current customer workspace. Templates are review inputs, not executable configuration, and may contain customer-specific values or references. The assessment's Configuration consistency workbench groups exact observed effective profile bodies by identity across a selected device cohort. Missing, conflicting and unknown observations remain separate from literal differences. The custom audit builder offers dependent captured function/family/scope selectors and supports exact typed array membership checks (`contains_all` and `contains_any`). Historical audit comparisons retain exact before/after observations and explicit reasons why a transition cannot be qualified. Focused scope topology links directly to audit and VLAN workbenches. The role ACL destination analyzer reports mathematical address coverage by literal PERMIT and DENY predicates, including overlap, without inferring resultant permissions.

Save common observed port field candidates directly as reusable templates and export named template documents privately. Compare typed field differences between selected qualified consistency variants without treating either device as an approved baseline.

Engineering projects accept standalone or wrapped selection JSON files and export independently validated selection manifests. The verification form also accepts standalone selection files.

### Profile field review and reusable templates

The Profile field templates workbench builds reusable literal audit rules from explicit selected fields of a qualified captured Library or effective profile. Select the exact source identity and target function/cohort, inspect bounded field paths without automatically selecting values, and preview captured target evidence before saving. These templates are not executable configuration or approved standards; avoid selecting credential fields.

Exact profile audits now include unavailable device collections as explicit unqualified observations. Historical audit comparisons distinguish match-to-difference from difference-to-match transitions. The ACL destination analyzer partitions the queried addresses by qualified literal permit-only, deny-only, overlapping and uncovered predicates; uncovered does not imply permission or denial. Configuration consistency exports the selected bounded window to private Excel. The captured port picker can add visible qualified ports together, subject to the existing selection limits.

The consistency workbench links qualified variants directly into the field-template builder while retaining the selected cohort. Audit collection detail prioritizes literal differences and unqualified observations, and missing required fields count as literal differences rather than unknowns.

The NAC condition differences worklist compares identical captured condition contexts with different qualified candidate attributes. Desktop/mobile browser acceptance covers profile templates, consistency, VLAN and port planning in both themes.

### Cohort inheritance and reusable review exchange

Review an existing ancestor candidate for a bounded window of known recipients by leaving the device selector empty in prospective inheritance review. Inspect each recipient's qualified source chain; uncertain memberships are excluded. The layered dependency graph exposes observed field paths for its shortest-path edges, not a complete reference inventory.

Profile field templates support an explicitly different target identity. Saved audit collections can be combined with unique rule names, imported from standalone JSON or result exports, and exported as definitions without captured result rows. The consistency workbench exposes exact unavailable or absent device contexts. Assignment matrix summaries describe only the displayed window and keep assignment observations separate from visibility.

The printable customer assessment also exports aggregate Excel evidence. The ACL destination analyzer exposes collapsed qualified prefix lists and private exact-query JSON. These reports remain offline evidence, not verified behavior or deployment approval.

Reusable profile-field templates reject obvious credential-like paths and nested credential-bearing values. This is defense in depth, not a complete secret detector.

The optional existing browser benchmark also opens selected real-capture VLAN lifecycle, consistency, consolidation scenario, assignment matrix and port-picker views, together with saved projects and the aggregate customer assessment. The anonymous `workflow_checks` section records whether the expected review screen rendered, desktop/mobile overflow flags, or no qualified captured context. This is a bounded usability diagnostic, not a live Central or deployment acceptance test. Run the browser benchmark directly with `--repeat 1` to avoid repeating the full offline qualification suite.


## Guided migration and targeted troubleshooting

The following workflows are available through the existing private workspace and command-line tools. Run them locally from the repository, using an existing customer workspace. All new live reads use Central only. Outputs can contain private configuration or client identities; keep them outside the repository. Use a new output filename on each run.

| Workflow | Command (run with `--help` for selectors) |
|---|---|
| Fresh VLAN proposal qualification and laboratory handoff | `python -m aruba_central.vlan_review_qualification` |
| Independent post-change verification | `python -m aruba_central.vlan_change postcheck` |
| Targeted device configuration and monitoring refresh | `python -m aruba_central.targeted_device_review` |
| Single-client NAC troubleshooting | `python -m aruba_central.client_authorization_review` |
| Captured effective security policy flow evidence | `python -m aruba_central.security_flow_review` or the existing Policy flow analyzer |

To prepare a migration, export exactly one supported consolidation selection from the existing advisor. Supply its manifest using `--preview`, with `--live`, the existing workspace `--directory`, a new anonymous `--output`, and a separate private `--lab-plan-output`. A private plan is produced only if the selected proposal passes fresh read-only qualification. Supported handoff mappings are device-local VLAN override removal and explicitly selected Global/site/group/collection promotion with an exact recipient set. Direct source-scope Library handoff is not inferred. The plan is laboratory-only. The existing apply command requires explicit digest approval and the lab-only gate; it is not authorized for production. Independent postcheck compares observed final configuration, inheritance, dependencies and operational evidence to the reconstructed expectation. It does not verify traffic.

For a targeted refresh, select `--persona`, `--scope` and one or more `--module` values. Optional `--vlan` collects VLAN monitoring and correlates literal reported interface names with freshly observed Ethernet, LAG, port-profile and other selected-family references. The report distinguishes absent observations, unavailable collections and ambiguous interface names. No full snapshot is replaced. The logical GET budget is bounded; transport retries are separate.

For NAC troubleshooting, supply `--directory` and `--output`; enter one MAC address locally when prompted. Optional `--site` and `--hours` request one bounded client-scoped event page. The report correlates returned client monitoring, exact saved registration and configured role/VLAN candidates. It does not identify the actual matched authorization rule. Live API response and event attribution qualification remain outstanding.

The existing policy flow analyzer retains rule order, explicit transport predicates, captured actions and named service/group evidence. Service-port membership is a separate literal comparison; unresolved group membership, policy attachment and resultant enforcement remain unqualified.

No production write, traffic equivalence, or rollback qualification follows from these workflows. Live acceptance must be conducted separately using read-only access, followed by isolated lab qualification before any production deployment is considered.


### Fresh migration review across structured families

Run `python -m aruba_central.live_plan_evidence --directory <workspace> --preview <private-selection.json> --output <new-private-report.json>` to re-read the selected families and observed supported prerequisites across their discovered device functions, compare counted local/effective/Library evidence and assignments, and reject changed device identity or scope membership. The private report also contains dependency-ordered destination review goals and reverse-order source cleanup review goals. These are not executable instructions; cleanup remains blocked pending live destination and behavioral verification. Use `--postcheck` to inspect observed source removal, destination and assignment evidence, recipient continuity, prerequisite differences and collateral changes using the same fresh read adapter. Reports are limited to the selected collection families; independent live keyed reads, full behavioral equivalence and write authorization remain unqualified.

The targeted device review's `--operational` option additionally uses the documented switch interfaces and LAG GET endpoints. The client authorization review's `--fresh-config` option refreshes the observed connected device's applicable role, VLAN and access configuration. The policy flow analyzer supports optional exact source/destination IP inputs to inspect explicit HOST/NETWORK group membership and qualified single-level exclusions, alongside named service evidence. None of these imply actual policy selection, traffic behavior or a matched authorization rule.

Live qualification is the next functional milestone. Do not use production writes to test these workflows. Existing synthetic tests validate parsing, identity, evidence boundaries and review behavior, not tenant response contracts.

Run `python -m aruba_central.live_workflow_acceptance --directory <workspace> --client --output <new-anonymous-report.json>` for one bounded read-only switch and client workflow diagnostic. Omit `--client` to skip the private MAC prompt. Use `--persona` and `--scope` together to select a particular switch, `--site` for optional client events, and `--preview` for an explicit existing migration selection. The default automatically selects one captured switch. Only fixed status categories and counts are exported; no full Deep capture is created. The logical GET budget is shared across the diagnostic.


### Additional live engineering checks

Use `python -m aruba_central.vlan_review_qualification --directory <workspace> --preview <selection.json> --live --library-readiness --output <new-anonymous.json>` to check a single explicit source-scope VLAN Library migration or reuse selection. The report checks exact Library/source bodies, assignment conflicts, membership, SVI protection and operational evidence. It cannot produce a write plan: local/shared coexistence and safe transition ordering require isolated lab qualification.

Targeted device review supports applicable WLAN, access profile and authentication dependency families in addition to switch families. Optional `--deployment-health` retrieves the existing Central configuration-health active issue response for the exact selected device serial. Missing or ambiguous response identity never implies successful deployment.

The policy flow analyzer reports captured inbound SVI policy references in the selected context; configured attachment is distinct from runtime enforcement. The existing anonymous qualification command is the preferred next step for live contract validation.

Use `python -m aruba_central.security_flow_review --live` with the existing exact device, policy and flow selectors to perform the investigation against freshly retrieved definitions. Missing live collections never fall back to the saved snapshot. The anonymous `live_workflow_acceptance` command also includes fixed deployment issue qualification categories, without returning raw issue data.


### Live qualification follow-up

The targeted switch refresh and interface monitoring were exercised against a real tenant. The selected effective VLAN, interface, LAG, role and AAA collections returned count-qualified observations; all returned monitored interface identities correlated with the fresh configuration. Some local collections returned uncounted empty objects. LAG monitoring returned positive observations but no independently confirmed count, and configuration-health returned a device-scoped response without independently returned device identity. These are separate evidence limits, not configuration defects.

The direct client-detail endpoint returned selector rejections in subsequent live checks. The explicit device-scoped client picker successfully retrieved a bounded connected-client list, selected an exact observed MAC, matched the reported device and captured NAC registration, returned role/VLAN/port, and completed fresh configuration collection. This is a qualified read-only workflow, not proof of authorization or an individual configuration definition match. Direct detail lookup, runtime matched policy, event attribution, migration preflight and isolated writes remain unqualified.

Use `python -m aruba_central.live_workflow_acceptance --directory <workspace> --client-only --scoped-client-lookup --pick-client --output <new-anonymous-report.json>` to select one device and one actually observed connected client. Run the interactive invocation separately from subsequent shell commands. The anonymous export excludes MACs and device identities.

### Remaining live acceptance

For the selected-client event check, add `--client-events` to the existing client picker command. It uses an independently observed stable site identity and preserves accepted client evidence if the optional event read fails. For migration-only acceptance, use `python -m aruba_central.live_plan_evidence --directory <workspace> --preview <private-exported-selection.json> --anonymous --output <new-anonymous-report.json>`. Both commands are read-only. Neither proves actual NAC authorization or production change safety.

For bounded migration acceptance without manually exporting a preview, run `python -m aruba_central.live_plan_evidence --directory <workspace> --auto-vlan --anonymous --output <new-anonymous-report.json>`. The read-only VLAN selector chooses one exportable saved review proposal (including Library reuse), then reconstructs its exact snapshot-bound selection. Unlike the separate lab planner, it does not require a writable VLAN body; uncertain recipients and unsupported or unbounded collection families remain blocked. If no supported candidate exists, an anonymous blocker report is written before credentials or live requests. Automatic selection cannot produce a private plan, run postchange review or authorize writes; explicit preview mode remains available for a chosen migration.


### Live client event acceptance (2026-11-30)

The anonymous tenant diagnostic observed one client-scoped event with a unique event identifier and exact returned client MAC; its additional attributes endpoint returned one valid envelope and four label/value rows. The run used 22 logical GETs and zero mutations. Event retrieval and the observed extra-attribute response shape are live-qualified; complete event history, independent detail response identity and actual NAC authorization are not. The selected VLAN and port definitions were observed; the role was count-confirmed absent in the queried collection. Two captured policies contained nine unqualified enforcement occurrences and the policy collection count was unconfirmed. This is an adapter/evidence gap, not evidence of a missing matching policy.


Use `python -m aruba_central.nac_enforcement_shape --directory <workspace> --output <new-anonymous-report.json>` to inspect saved policy enforcement structure offline. It exports fixed structural types, counts and known attribute-name categories only, not customer policy bodies, labels, arbitrary keys or values. No API requests are made.


### Follow-up tenant evidence (2026-11-30)

Offline NAC requalification recovered 14/14 RADIUS attributes across seven rule profiles: seven ATTR_ARUBA_ROLE and seven ATTR_POLICY_ACTION. Default enforcement remains missing for both policies, all seven wrappers contain one unsupported field, and policy collection completeness is unconfirmed. Extraction is live-capture validated, not a complete enforcement or authorization decision. Initial automatic migration selection stopped before any Central requests because the restricted lab-planner candidate filter found no supported saved candidate. Read-only review selection is distinct from lab write eligibility. No mutation was attempted.


If no VLAN finding has an exportable migration action, use `python -m aruba_central.live_plan_evidence --directory <workspace> --auto-review --anonymous --output <new-anonymous-report.json>` to consider other supported configuration families. This does not turn conflict, default-review or create-Library findings into migration actions. It retains exact independent selection reconstruction, recipient coverage and collection-family gates. A blocked report distinguishes unsupported action categories without exporting any configuration identities.


Live migration reports distinguish count qualification on saved and fresh collections. For unqualified parsed collections they also compare shared positive profile identities and observed bodies/annotations, without treating unmatched identities as additions or removals. Anonymous reports contain counts by collection side only; neither positive equality nor uncounted observations can establish complete collection equality.


### Migration evidence limitation confirmed (2026-11-30)

The enhanced targeted preflight reproduced the same 27-GET result. Saved and fresh collections each contained six uncounted empty local responses, six uncounted empty effective responses, and one uncounted empty Library response. Four local and four effective comparisons were count-qualified and unchanged. No positive differences were observed. The saved assignment inventory was a partial response; the fresh assignment inventory had no confirmed count. Repeating this unchanged diagnostic is not a remediation. The generalized read-only preflight acceptance is complete; complete collection absence/equality and migration readiness remain blocked pending authoritative count or independently qualified evidence. Do not interpret empty objects as confirmed absence or enable writes based on repeated empty responses. Explicit selected-proposal and isolated lab acceptance remain separate.


For a deliberately selected migration investigation, optional `--keyed-assignments 10` verifies up to ten already observed assignment identities for the selected profile and device function using the validated individual assignment endpoint. Conflicting baseline bodies are excluded. These GETs share the existing preflight budget. Positive identity and body observations remain separate from assignment collection completeness; no new identity or absence is inferred.


Configuration sources supports an exact cohort/profile source review from the source workbench or focused configuration topology. It groups observed sources for the current bounded page, retains uncertain recipients separately, links to individual device evidence and exports a private report. Duplicate scope views and incomplete pagination do not establish profile absence. Portable review templates exported from validated engineering projects transfer intent categories only; explicit target mapping is required and validated against the target capture.

### Explicit local migration preflight selection

Use `python -m aruba_central.live_plan_evidence --directory <workspace> --choose-review --keyed-profiles 5 --keyed-assignments 5 --anonymous --output <new-report.json>` to choose a supported saved proposal locally. Up to 100 sorted options are reconstructed and up to 20 eligible candidates shown; this is not an exhaustive search. Cancellation stops before Central authentication. Only anonymous counts and fixed outcomes are exported. No configuration mutations are performed.


Use **Test connection only** on the workspace connection form to verify the selected or automatically discovered EU region through the same read-only inventory probe as refresh. This does not save a capture or authenticate the tenant identity. Credentials and token fields are cleared when the test ends. Export the anonymous connection result if troubleshooting; no customer inventory or credentials are included.

### Compare an asset CSV with a saved configuration audit (offline)

```console
python -m aruba_central compare-inventory config-audit.json assets.csv --output inventory-review.csv
```

Use a UTF-8 CSV with a unique `serial` (or `serial_number`) column and optional `name`, `site`, and `model`; additional columns are ignored. The CSV limit is 128 KiB / 5,000 asset rows. The comparison never contacts Central or changes a device or input file. It writes one **new, private** CSV (POSIX mode 0600; on Windows use a private folder). Only share anonymized counts, not the result file.

`match` compares the serial and only the fields supplied. `asset_only` means missing **from this snapshot**, not missing in the network. Duplicated serials are reported instead of guessing; unavailable captured fields are `unresolved`. The output is a review aid, not a deployment or an authoritative asset register.
