# Configuration management roadmap

> **Historical acceptance record.** Owner decision, 2026-12-01: the [active product roadmap](ACTIVE_ROADMAP.md) supersedes this document for delivery priorities and routine progress reporting. Original criteria and evidence below are retained for traceability, not as active tasks. No production execution safety gate is relaxed.

## Objective

Reduce configuration duplication and unnecessary scope overrides in New Central while preserving the intended effective configuration and network behavior. Prioritize workflows that save engineering time on existing customer deployments. Read-only analysis must remain useful even when some profile types are unqualified.

## Acceptance and progress

The original roadmap remains the authoritative full-acceptance count. See [the acceptance register](ROADMAP_ACCEPTANCE.md) for all 30 open milestones, separately recorded delivered/partial/external states, shared gate ownership and next evidence. The [machine-readable register](roadmap-acceptance-register.json) preserves the complete original open requirements. Do not close a checkbox merely because a supporting PR merged.

## Priority 0: reliable inputs

- [x] Validate browser connection, automatic region discovery, transient credential-field clearing and read-only refresh on a real tenant. Operator browser refresh succeeded on 2026-11-26; bounded browser connection test on 2026-11-30 selected de2 automatically, connected and qualified the inventory probe in three GET attempts, cleared credential fields, wrote no snapshot and performed zero Central mutations. Authoritative tenant identity and full credential lifecycle/security qualification remain separate gates.
- [ ] Qualify each module and its local, effective and Library views separately; distinguish empty, unsupported, incomplete, and forbidden responses. #849 rejects malformed counted live-preflight collections and omits inapplicable device-only non-device/Library selectors; an otherwise positive count flag cannot qualify a malformed map. Live module/view applicability and counts remain open.
- [ ] Resolve actual device membership (site, site collection and device group), configuration authority (New versus Classic), persona and supported model/firmware. #849 and #850 preserve literal scope membership field presence (including explicit null versus missing), model, firmware, device function, provisioning and deployment changes during live and saved-plan review. These are drift guards, not authoritative membership or support claims.
- [x] Device override worklist evaluates the nearest directly observed higher-scope definition in documented precedence order for selected additive families. Distinguish Global matches from prospective fallback matches; missing membership, unverified absence and unknown sources block conclusions.
- [ ] Qualify inheritance and replacement/cardinality semantics across remaining modules and all scope levels, including restoration of Library assignments. Validate against live Central.
- [ ] Establish profile schema, identity, cardinality (additive versus replacement), default semantics, applicability and references for each supported module. Read-only inference must not authorize writes. #842 exposes all named parser contracts, documented keyed identities, per-view captured identity/cardinality and literal default annotation counts. #845 adds existing source-module reference graph evidence, separate from completeness. These are aggregate evidence registers, not qualification of all module semantics. Customer saved-capture acceptance on 2026-11-30: 86 named modules, 2,355 parsed collection observations (62 counted zero, 1,077 counted single, 1,006 counted multiple, 210 cardinality unverified); all 13,279 reported profile identities matched. Literal default annotations: 7,231 true, 4,748 false, 1,300 unverified. These counts do not establish replacement/additive or default behavior.
- [ ] Preserve snapshots and compare changes within a verified tenant. Report incomplete scope and assignment coverage explicitly. #849 includes default annotation and captured platform metadata drift in snapshot comparisons. Authoritative tenant identity remains unverified.

## Central-only retrieval boundary

**Current decision:** use only Aruba Central APIs, including its documented configuration, monitoring and troubleshooting endpoints. Do not introduce direct switch SSH, native AOS-CX REST, device credentials or connectivity requirements. Owner clarification (2026-12-01): no GreenLake workspace/service-manager API integration, additional API credentials, or undocumented GUI API dependency. Qualify tenant identity and continuity only through documented Aruba Central APIs; otherwise retain conservative continuity guards and disclose the limitation. Defer R18 until a Central-native authoritative identity contract exists. External platform integration is outside product scope.

- [x] Verify retrieval of VLAN voice state, DHCPv4 and DHCPv6 snooping on a sampled switch (29/29 VLANs). Retain actual observed values and their sources; broader tenant coverage still requires validation.
- [x] Recognize valid empty IGMP/MLD routed-interface responses without treating them as Layer 2 snooping state.
- [ ] **Deferred: complete VLAN IGMP and MLD snooping retrieval through Central.** Existing command/configuration evidence is insufficient. The documented VLAN stream was tested on 2026-11-30 with 29 captured VLAN identities and returned HTTP 403 before any event was received. All four captured 6100 switches subsequently reported the exact tier FOUNDATION_SWITCH_6100. This is consistent with the documented Advanced-tier streaming requirement and the access denial; the server's precise rejection reason remains unconfirmed. IGMP stream availability is externally blocked; MLD has no documented stream field. Retry only after permissions/entitlement or supported source changes.
- [x] Track other unavailable configuration fields and module types during Central-only coverage work. The maintained `qualification_gaps.py` register is exposed in Coverage and anonymous diagnostics, with observed basis and promotion criteria per gap. Tracking is implemented; each source remains unqualified until its own acceptance gate passes. The register is not exhaustive and does not authorize writes.

### Collection completeness milestones

- [x] Expand named read adapters for aliases, network groups, policies, role ACLs and ALG profiles using documented resource keys. Live response qualification remains pending.
- [x] Attempt Library collection for every named adapter, including functions with no devices and profiles without observed assignments. Survey ARC, policy groups and USB collections separately as raw evidence.
- [x] Recover explicitly truncated additional profile collections, retain original pages and reject inconsistent counts/offsets. Count verification is not semantic completeness.
- [x] Import the HPE published Configuration APIs Postman catalog (all 25 categories, 427 GET definitions, 399 distinct paths; source revision 2026-04-14) into `central_api_catalog.json`. Keep only method, path, query keys and source identity; never execute collection scripts or mutation requests. Supplement it with verified release-note collection paths.
- [x] Drive additional Library surveys from the pinned catalog rather than requiring existing profile assignments. Independently survey Global with the documented all-function selector where supported; expand explicit device-function observations into scoped reads. Use the current shared 9 GET/s pacing budget with adaptive cooldown against HPE's account limit.
- [x] Add deep catalog surveys for documented unadapted modules at every discovered scope, independent of assignments and Global data. Default to deep in the browser; keep standard collection available.
- [x] Make deep collection resumable with identity checks and mixed-time disclosure.
- [x] Reconcile remaining known-adapter applicability and collection-budget gaps. The current candidate matrix includes static, assignment-discovered and historically captured module/function pairs; device-only exclusions and missing selectors remain explicit (#833). The named-adapter ledger reconciliation compares every named collection path against the current base budget and distinguishes missing, ambiguous and zero ledger counts (#835). Independent reanalysis of two real saved anonymous Deep diagnostics found 7,052 scoped views plus 85 Library captures, 86 observed module families with matching exact collection paths, and no path with fewer recorded logical GETs than saved views. On the 2026-11-27 diagnostic, 35 matched the saved view count and 51 had more attempts; the other saved diagnostic had 23 equal and 63 above. These differences are not attributed to particular additional GETs without evidence. Platform support, actual applicability, full request-budget attribution and live completeness remain separate qualification gates; no selector pruning is authorized. A missing Global result does not establish absence at lower scopes.
- [x] Collect Central configuration health device summaries and active issue responses, retain original pages, distinguish unknown health from verified status and display deployment issues in Coverage. Live response qualification remains pending.
- [x] Deep collection retrieves individual documented single-key profiles for observed Library definitions and committed local identities, paired with effective reads. Expose differences without overwriting collection values or qualifying a source. Inherited-only, unadapted and specialized keyed resources remain outstanding.
- [ ] Reconcile the remaining documented keyed and specialized GET operations, including singleton/non-name-keyed resources, configuration health, firmware policy, scope metadata, NAC configuration and operational context. Do not collect credential exports, private keys or unrelated client records merely because an endpoint exists. Qualify response semantics and individual-object completeness. Direct client detail accepted for the tested contract on December 1 (G08); remaining collection and operational gates stay open.
- [x] Record actual logical GET outcomes per documented path template, including keyed operations, and expose searchable endpoint-level collection gaps. Do not retain concrete request identifiers or query values in the ledger. Response receipt is not completeness or schema qualification.
- [x] Add an offline exact-path/query-variant catalog reconciliation utility and a separate May-November 2026 release-note register. Distinguish removed families and privacy exclusions from candidate contracts.
- [x] Check the public Configuration APIs collection revision on 2026-11-29: HPE still reports 2026-04-14T09:49:57Z. Keep the pinned sanitized catalog and newer release-note register separate.
- [ ] Obtain and diff a refreshed complete sanitized vendor collection when published, qualify useful candidates and verify availability in the actual tenant. The April collection and supplemental release-note paths are not proof of exhaustive coverage.
- [x] Expand observed but unadapted module collection to all discovered scopes for the observed device functions, retaining committed and effective responses separately. Paginate assignment/scope-map inventories when explicit counts indicate truncation. Preserve positive observations even if completion cannot be verified.
- [x] Display raw-only modules as structured Library and scoped configuration with separate technical evidence and per-scope capture outcomes.
- [ ] Qualify response envelopes, individual-object reads and reference semantics. Resolve catalog-only module applicability and unsupported device functions. Validate expanded collection duration, rate limits and completeness on a live tenant.
- [x] Provide offline allowlisted aggregate collection diagnostics without customer identifiers or profile bodies.
- [x] Validate the new coverage report against a real customer refresh, and use its anonymous outcomes to prioritize the remaining adapters. The 2026-11-30 anonymous diagnostic reanalyzed a real saved customer capture: all 61 inventory identities matched, all seven inspected inventory fields were present, four group counts and one site count agreed, and collection membership remained unknown for 61 devices. The structured matrix reported 7,138 candidates, including one spurious device-only Ethernet Library expectation (corrected to 7,137); 2,145 counted views, 208 parsed uncounted, 4,782 unqualified empty responses and two partial collections (system-info device-local initial bodies parsed; HTTP 400 during pagination, not initial rejection). A subsequent offline check found 59 other device-local system-info reads without pagination failure, 85 Library captures without total/count/ANY/SHARED metadata, and explicit null site collectionId in both persona copies of the one site. Null is retained as observed metadata, not proof of no inherited configuration or safe removal. A bounded live follow-up performed 14 GETs and zero mutations; all nine sampled device-firmware reads were empty and unqualified. Fresh full collection acceptance, authoritative identity, configuration authority, counts and applicability remain separate outstanding gates. Independent reanalysis of the original exported anonymous JSON verified all 954 unique rows and every integer outcome count against its expected total. The corrected historical accounting and specific prioritized adapter gaps are retained in `docs/customer-coverage-acceptance.md` (#834), with an offline reviewer for repeatable accounting validation. This accepts the coverage report against the actual saved customer refresh, not a fresh run of the revised collector or full collection qualification.

References: [aliases](https://developer.arubanetworks.com/new-central-config/reference/readaliasesaliasbyid), [network groups](https://developer.arubanetworks.com/new-central-config/reference/readnetgroupsnetgroupbyid), [policies](https://developer.arubanetworks.com/new-central-config/reference/readpoliciespolicybyid), [role ACLs](https://developer.arubanetworks.com/new-central-config/reference/readroleaclsaclbyid), [ALG](https://developer.arubanetworks.com/new-central-config/reference/readalgprofilebyid), [ARC](https://developer.arubanetworks.com/new-central-config/reference/readarc), [policy groups](https://developer.arubanetworks.com/new-central-config/reference/readpolicygroups), [USB](https://developer.arubanetworks.com/new-central-config/reference/readusb).

Show unknown effective/reference values as **Unavailable**, including settings omitted by every source. Keep omitted saved-local fields distinct from verified disabled values. Never infer a default, match, or safe override removal from missing evidence. Direct-device access remains outside the current scope; reconsider only if explicitly approved.

## Priority 1: consolidation advisor

Implemented: offline recommendations for C01/C02 (Global-match review), C03 (VLAN default review), C04/C08 (conflicting bodies), C05/C06 (exact repeated locals), C07 (exact Library reuse), and C10 (no observed assignments). The advisor shows captured higher-scope and device coverage, supports selection and exports non-executable previews. Captured site, collection and group ID correlations now support proposed target selection and observed recipient previews; unknown or ambiguous IDs are retained. Actual inheritance, complete membership and dependency safety, and all live write operations remain pending. C09 (Library identity-independent matches), C11 (repeated port settings), C13 (direct-device shadowing), and C15 (explicit VLAN and switch port-profile reference evidence) have read-only engineering review implementations. Engineering review also compares matching reusable switch port profiles and per-device visibility, previews exact port mappings, correlates group/site/collection/global shadowing where direct winning source and membership evidence agree, and includes observed references for duplicate Library identities. Dependency review additionally indexes saved higher-scope and Library definitions, documented WLAN/AP authentication references and role security dependencies. C12 and C18 now have read-only reference standards and historical drift worklists. C17 now has a read-only literal comparison of same-identity profiles across observed device functions, with separate device/source evidence, pairwise differences and unqualified presence. Function-specific applicability and behavioral equivalence remain unverified. C14 and C16 now have captured switch VLAN operational correlation: assignment monitoring discrepancies and explicit empty-port/reference usage review. Actual deployment and usage, other profile families and comprehensive reference coverage remain unverified. Semantic identity consolidation, port conversion and broader C14/C16 operational qualification remain pending.

Each finding shows source scope, device function, profile identity, exact local and effective bodies, alternative/reference body, affected scopes and devices, dependencies, proposed action, blockers and confidence. Group repeated bodies without losing original locations. Offer filters for module, site, group, device function, action and risk. No writes from the advisor.

| ID | Scenario | Suggested action | Required evidence |
|---|---|---|---|
| C01 | Local device override matches applicable inherited configuration | Remove redundant override | Exact prospective inherited body and source, including intermediate and device-group precedence |
| C02 | Local site/group/collection override matches inherited configuration | Remove redundant override | All descendant devices retain intended effective settings |
| C03 | Local override differs only by omitted/default fields | Review possible normalization | Module-specific documented defaults and firmware/behavior evidence |
| C04 | Local override genuinely differs | Keep intentional exception or standardize with explicit approval | Side-by-side differences and affected device set |
| C05 | Identical local profiles exist at multiple devices | Promote to lowest common suitable scope, or assign Library profile to exact scopes; remove redundant locals | Membership, target support, exact consumers, no unintended propagation |
| C06 | Identical definitions repeat across sites/groups | Reuse or create Library profile and assign to appropriate scopes | Exact bodies, applicable persona(s), dependencies and assignments |
| C07 | Local profile exactly matches existing Library profile | Prefer reuse and assignment over another copy | Verified identity, exact body, assignment behavior and precedence |
| C08 | Same identity has multiple distinct bodies | Flag conflict; choose canonical profile and preserve approved exceptions | Per-variant comparison, source/consumer coverage and explicit intended changes |
| C09 | Library has duplicate content under different identities | Review consolidation of names/IDs | Module identity semantics, all references and assignment graph; never merge solely on body similarity |
| C10 | Library profile has no observed assignments | Review unused-profile candidate | Complete assignment and reverse-reference coverage; never infer unused from incomplete evidence |
| C11 | Multiple interfaces have equivalent settings | Recommend port profile/interface-profile reuse | Normalize only documented device-specific fields, preserve port identity, uplink/LAG, VLAN, PoE, security and topology dependencies |
| C12 | Settings are inconsistently applied across devices of the same purpose | Compare to approved reference or desired standard | Explicit target set and intentional exceptions |
| C13 | Local profile or assignment is shadowed by a closer scope | Review unnecessary assignment/override | Actual precedence, all affected devices, and future-use policy |
| C14 | Configuration exists but is not observed on intended devices | Investigate missing assignment, applicability or sync | Assignment/monitoring evidence; never assume configuration delivery |
| C15 | Referenced profile is missing or incompatible | Flag broken reference and recommend remediation | Qualified dependency graph and module-specific semantics |
| C16 | Profile is present but apparently unused on devices | Review orphaned configuration | Operational and reverse-reference evidence; lack of observation is not proof of disuse |
| C17 | Same profile name or VLAN ID has divergent definitions across functions | Review intended cross-function policy and conflicts | Function-specific schema and applicability; no automatic cross-persona merge |
| C18 | Changes introduce drift since previous snapshot | Explain changes and generate review/rollback evidence | Comparable snapshots, tenant identity and exact scope/profile changes |

## Priority 1: placement and Library advisor

Library is a reusable profile repository, not an application scope. A shared profile needs explicit scope/device-function assignment. Local profiles suit a unique scope or intentional exception. Prefer the narrowest placement that covers the intended recipients without adding consumers. Use reusable Library profiles when consistent policy must be assigned across scopes/functions, including provisioning of future devices.

| Configuration | Typical placement recommendation |
|---|---|
| Common Layer 2 VLAN definitions | Library with Global assignment if intended everywhere; otherwise assign only to relevant site/group/device scopes |
| Site-specific VLAN | Site or group local profile, or Library assignment if reused |
| Switch access/trunk port settings | Reusable switch port/interface profiles; keep actual interface mapping and unique port attributes local |
| WLAN SSIDs, roles, policy and AAA profiles | Library where module supports reuse and security policy is common; retain per-site or per-role exceptions |
| DNS/NTP/logging/SNMP settings | Shared profiles for standard infrastructure settings, with site-specific services or credentials reviewed separately |
| Switch/AP system settings | Reuse common supported settings; keep hostnames, unique addresses and per-device attributes local |
| QoS, ACL/policy, authentication and multicast settings | Reuse standard policy only after confirming compatibility, ordering and dependent resources |
| SVIs, routed interfaces, LAG membership, addressing, VRRP/active gateway | Generally topology-specific; protect device-unique attributes and only promote explicitly supported shared portions |

Do not assume all modules support every scope. In particular HPE's VLAN guidance recommends reusable Layer 2 VLANs in Library with Global assignment; some switch documentation limits creation of custom local VLANs at Global scope. Check actual supported contract before constructing a plan. Existing Library assignments replaced by a local override may have been unassigned, so deleting the local object alone may not restore the previous shared assignment.

## Priority 2: guided change planner

Laboratory-only initial VLAN write adapter implemented in `aruba_central/vlan_change.py`: exact device-local removal, higher-scope local creation, Library creation/reuse and assignment, fresh-plan approval digest, phased verification, persistent journal and guarded compensating rollback. Simulation tests cover successful paths, drift, SVI/unknown-field blocks, rollback and uncertain responses. The real tenant read-only VLAN baseline matched all 10 switch scope selectors, 290 effective bodies and selected source annotation fields, 33 committed bodies, 29 observed Library definitions, 84 observed VLAN assignments and 116 monitored VLAN IDs; Library and assignment completeness are not verified. The sole actual promotion is SVI-associated and now has a protected read-only Layer 3 advisor review, not a migration selection. Production qualification, browser integration and broader module/port/Library identity writes remain pending; no live writes were tested.

- [x] Select candidates individually or by exact repeated-profile group, preserving all observed source scopes.
- [x] Preview candidate destination scope membership from captured IDs, distinguishing intended, additional and unknown recipients; verified effective blast radius and protected-exception handling remain pending.
- [x] Choose reuse existing Library profile, create Library profile plus assign, create supported local profile at a higher scope, or remove redundant override as independently reconstructed review intent. Execution and inverse operations remain separately gated.
- [x] Group browser consolidation previews into preparation, verification and cleanup phases; count known and uncertain recipients and block export on overlapping selections or missing destinations. Library migration worklists show recipient-specific retained-profile visibility.
- [ ] Construct qualified executable operations, before/expected-after verification and rollback journal for modules beyond the lab-only VLAN adapter. Block execution when any prerequisite is unknown. #852 exports a private original-state review baseline for independently reconstructed engineering projects: exact local/effective/Library contexts, source and recipient roles, observed assignments and explicit verification goals. It produces no executable operations or authorized rollback.
- [x] Compare saved-capture destination context, direct and downstream proposed-body prerequisites, read qualification and exact assignment evidence; report unresolved recipient overlap separately from confirmed export conflicts.
- [ ] Capture fresh evidence just before execution, detect drift and reject stale plans. #849/#850 strengthen live and saved-plan revalidation with literal scope/platform metadata, reject malformed counted views, and support the same bounded original manifest import for captured revalidation and verification. Only the existing laboratory VLAN adapter can execute; generic fresh execution acceptance remains open.
- [ ] Implement explicit approval, per-module write adapters, least-privilege authentication, idempotent operations, phased verification and failure handling. #852 preserves the original reconstructed review evidence and explicit verification goals separately from approvals. #853 extends simulator fault injection to lost responses after commit at every forward step of the three VLAN lab modes. No additional write adapters, credential permissions or isolated lab authorization have been qualified.
- [ ] Create/reuse and verify target configuration before removing local definitions. Verify every affected device after changes, including operational checks where meaningful. #849 rejects duplicate or unbound fresh observations before post-change reconstruction and surfaces conflicting assignment bodies; #852 identifies captured original sources, selected destination and each known/uncertain/additional recipient separately. Actual target coexistence, operational preservation and live phased verification remain open.
- [ ] Restore prior bodies and assignments on failure using validated rollback operations. Never claim rollback is guaranteed without proving the inverse operations. #851 requires observed original direct-local source, matching effective/operational/SVI and dependency baseline before undoing prepared lab destinations; synthetic fault injection retains destinations on unverified restoration. #853 records exact terminal restoration observations and distinguishes legacy missing evidence from contradictory journal records. Real isolated-lab rollback and additional families remain unqualified.

No live write may be authorized by profile similarity, inferred identity, or a successful read alone. Start with the VLAN workflow; validate every subsequent write adapter independently. No automatic deletion of defaults, SVI/port/LAG dependencies, or unresolved objects.

## Priority 3: adjacent engineering workflows

- [x] Read-only single- and multi-profile assignment planning, group rename and membership impact previews.
- [ ] Qualify Central mutation contracts, approval and rollback before enabling editing.
- [x] Read-only NAC MAC registrations, tag evidence, authentication and authorization configuration, conditional RADIUS attributes and switch VLAN visibility. Dedicated tenant-default and keyed reads plus qualified recovery implemented.
- [ ] Qualify actual client authorization results and resultant role/VLAN behavior in a live tenant. Controlled bulk administration requires separate write qualification. Exact direct client-detail monitoring qualified December 1; reported outcome fields are not authoritative NAC rule decisions.
- [x] Configuration drift worklist compares saved and effective profile bodies, source annotations, Library definitions, observed assignments and scope metadata across explicitly confirmed same-tenant snapshots. Require region/Global agreement and common device serial evidence; keep missing reads and unverified absence distinct.
- [x] Standards compliance worklist compares explicitly selected reference-device effective configuration against known recipients of a selected target scope, with count-aware differences and unknown membership.
- [x] Persist named immutable standard versions with baseline checksums, exact module sets and target scope identities. Approve exact observed profile deviations with a reason and expiry; retain revocation history. Export private drift and standards evidence.
- [x] Select individual captured baseline fields; approve exact field deviations independently, with expiry and revocation.
- [x] Baseline-driven configuration templates and historical compliance trends with contemporaneous approval evaluation.
- [x] Before/after remediation review for prior override and duplicate Library candidates, with strictly newer captures and private rollback evidence (not executable rollback).
- [x] Profile source tracing, bulk observed Library assignment and overlap analysis, saved/effective port conversion evidence, and grouped same-name effective policy variants.
- [x] Private CLI/browser recovery of qualified structured scope, Library, raw catalog and keyed reads, with bounded age, identity checks, live discovery and mixed-time disclosure.
- [x] Wireless and routing fleet comparison by captured membership cohort, exact observed variants, typed differences and bidirectional device drilldowns.
- [x] Snapshot-bound NAC policy/default and original rule occurrence investigation with tag, VLAN, role and identity-store evidence.
- [x] Independently reconstructed offline plan revalidation, combined collateral verification and explicit exported VLAN selection qualification; live read-only and laboratory gates remain open.
- [x] Fail closed on duplicate collections, partial pagination and conflicting individual committed destination bodies in consolidation/remediation reviews.
- [x] Dependency-aware bulk review ordering and cycle detection, consolidated customer assessment, indexed usage analysis and selected-workflow detail rendering.
- [x] Exact-context observed dependency cycle witnesses, explicit preview blocker guidance, and whole-plan revalidation/verification continuation with a freshly validated selection manifest.
- [x] Review documented default security-policy rule subsets and captured policy-group order; retain unsupported predicates and unresolved policy targets as evidence gaps.
- [x] Literal IPv4/IPv6 role ACL destination overlap with explicit source-role, VRF, order, action and counter evidence.
- [x] Compare literal TCP/UDP service-port components and explicit IPv4/IPv6 HOST/NETWORK address-group components within captured policy contexts. Do not infer complete rule matches, inversion or unsupported item semantics. A separate strict single-level literal exclusion review requires fully parsed same-family lists and explicit inversion/failover disabled.
- [x] Compare strictly explicit multidimensional TCP/UDP predicates within and across ordered policy groups; identify combined earlier coverage without claiming resultant enforcement.
- [x] Review same-view VRF and SVI policy associations, selected SSID downstream paths and unqualified boundaries, and proposed destination prerequisites before and after manual changes.
- [x] Offline public vendor collection import and selector-change review; anonymous engineering and planner qualification for the new features.
- [x] Standalone network-group workbench including nested exclusion chains and separate mixed-family literal address partitions; retain independent-only service evidence.
- [x] Review joint explicit NAC VLAN/role candidates and identity-store consumers, including anonymous configuration-only qualification. Expose routing association review workload across captured devices.
- [ ] Extend semantic ACL and policy analysis to services, address objects, rule side effects and resultant role-specific policies. Extend reference schemas and inheritance qualification; validate against live customer coverage. #839 separates observed action type from unevaluated side effects in the flow analyzer. Actual policy behavior, unsupported predicates and live customer semantic qualification remain open. Customer offline sample: three qualified security policy bodies and 17 literal action types; no additional action fields were reported in this bounded sample. This is not live ACL/enforcement qualification.
- [x] Separate private customer directories, transient credential entry, region/Global/common-serial continuity guard before scoped collection and publication.
- [x] Local multi-customer workspace switching with separate private directories and credentials.
- [ ] Authoritative tenant identity; validate continuity in live environments.

## Vendor references

- [Configuration model and precedence](https://arubanetworking.hpe.com/techdocs/VSG/docs/002-central/central-020-config-model/)
- [Working with local profiles](https://developer.arubanetworks.com/new-central/docs/working-with-local-profiles)
- [Working with Library profiles](https://developer.arubanetworks.com/new-central/docs/working-with-library-profiles)
- [Configuration deployment models](https://arubanetworking.hpe.com/techdocs/new-central/content/cfg/get-start/get-start-cfg.htm)
- [VLAN profile deployment guidance](https://arubanetworking.hpe.com/techdocs/new-central/content/cfg/profiles/vlan-prof.htm)
- [AOS-CX configuration scope limitations](https://arubanetworking.hpe.com/techdocs/new-central-review/content/get-started/cx-cfg.htm)

## Decision-oriented UX acceptance criteria

Every engineering finding must expose the evidence, a useful next action, the affected objects and devices, an explicit choice where multiple alternatives exist, and the prerequisites for execution. Avoid presenting generic review categories as faults. Keep unknown counts and missing values distinct from zero and false. Raw payloads are secondary evidence.

- Duplicate Library profiles: separate each name's observed scope/function assignments, shared device deployments and distinct referencing objects; suggest a name to retain based on observed migration effort, allow a different selection, preview the other names' migration workload. Reference graph completeness and semantic interchangeability remain unverified.
- Device overrides: compare saved, effective and Global settings and applicable higher scopes; explain whether a local definition is a potential redundancy or an intentional difference. The default device override worklist shows redundant saved Global matches and likely redundant observed matches, independently of generic write-adapter support. Show genuine differences and local-only definitions in the separate All local definitions view. Redundancy relative to Global and removal readiness are distinct: flag differing applicable higher scopes and incomplete evidence before removal. Show explicit match/difference/unavailable counts, exclude VLAN identity and GET-only Layer 3 context from those setting counts, and disclose higher-scope exceptions. Keep unavailable fields separately expandable and never treat them as verified equal. Partial evidence cannot authorize removal; the existing executable change qualification remains unchanged.
- Port consolidation: show candidate mappings, existing profile matches and observed usage, visibility, dependency checks and a recommended next step.
- Scope precedence: show the applied definition, higher-scope alternative, affected devices and whether to review lower-scope redundancy or retain intentional settings.
- Library: distinguish assignment counts from observed shared deployments and referencing objects. Never infer unused from zero observations.
- Configuration and comparison: show actual values and provenance, affected devices, and direct navigation to the relevant engineering workflow. Continue validating the real browser against customer snapshots and prioritize decision clarity over additional raw tables.


## Engineering workbench expansion

- [x] Captured scope topology, bounded device-by-Library-profile matrix and direct dependency graph.
- [x] Rank existing placement alternatives by explicit review objectives with independent membership and reference evidence.
- [x] Customer-defined typed literal configuration audit and hypothetical role/transport predicate review.
- [x] Integrated VLAN lifecycle investigation and selected-port common field design.
- [x] Bounded profile history and printable private architecture inventory.
- [x] Multi-level bounded dependency graph; exact cohort/profile selection for individual audits.
- [x] Expand visual source tracing and topology cohort exploration: focused membership/assignment topology, visual per-device provenance, exact cohort profile source distribution, bounded recipient review, device drill-down and private evidence export. Operational precedence remains separately gated.
- [x] Review existing ancestor candidates with explicit precedence boundaries and construct bounded combined optimization scenarios through validated manifest gates.
- [ ] Qualify full module-specific prospective inheritance simulation and compare global optimization alternatives. #838 compares all four existing ancestor levels per selected captured device, retaining unverified membership. #843 compares exact proposal/destination selections across all three bounded objectives with search coverage. Full prospective module behavior and global optimality are not established. Customer offline sample: eight contexts over five families, 32 ancestor alternatives; two matching literal candidates, nine destination-source unverified, eight membership unverified, five higher-precedence unverified and eight otherwise unqualified. All three bounded optimization objectives ran three validation attempts in total, selected the same exact proposal and did not exhaust a budget. Global optimality remains unverified. #847 adds explicit prospective blocker reasons without weakening the qualification gates. The 2026-12-01 offline repeat reproduced all aggregate results and classified the 32 alternatives: 8 unknown memberships (all at collection level), 6 inherited rather than direct destination sources, 3 explicit default sources, 4 count-confirmed destination absences, 3 higher unknown memberships, 2 destination atomic cardinality gaps, 1 higher atomic cardinality gap, 2 unqualified destinations, 1 higher unqualified observation, and 2 matching literal site candidates. These are review outcomes, not newly qualified inheritance semantics. No further identical offline rerun is needed.
- [x] Persist reusable audit rule collections and named snapshot-bound engineering projects, with revalidation and manual change verification links.
- [x] Extend engineering projects to reusable templates and revisioned change-set management: independent immutable revisions, lineage, same-capture comparison, portable review intent templates and explicit target mapping with fresh snapshot binding (#788, #791). Customer usability and configuration equivalence remain separately gated.
- [x] IPv4/IPv6 role ACL destination investigation, literal NAC condition comparisons and exact audit cohort selection.
- [ ] Extend supported policy and NAC criteria and explicit operational evidence. #840 inspects all captured criterion occurrences, including non-tag attributes, malformed groups and additional fields. Boolean/operator semantics and authoritative operational outcomes remain unqualified. Customer offline acceptance: nine NAC condition contexts, eleven literal criterion occurrences, zero truncated contexts. No actual rule-selection, Boolean/operator or authorization outcome verified. Exact direct client-detail monitoring qualified December 1; reported outcome fields are not authoritative NAC rule decisions.
- [x] Native private architecture Excel export.
- [x] Extend professional exports and customer-snapshot usability acceptance. #841 adds named-adapter totals to printable customer assessment and per-module accounting to Excel. #844 adds bounded offline customer-report rendering and worksheet accounting verification, plus aggregate acceptance of the other four workbench areas. Actual customer-snapshot execution and user usability remain separate acceptance gates. Run python -m aruba_central.workbench_sprint_acceptance against the existing private saved capture; no new Central requests are needed for this offline check. Customer-snapshot programmatic acceptance on 2026-11-30 passed: printable report and five-sheet XLSX generated, 86 module rows, worksheet totals reconciled, unchanged capture, zero Central API requests and mutations. Operator usability was pending at that stage; no repeat of the same offline report is required. The December 1 repeat reproduced successful report generation and reconciled totals; no operator usability acceptance is implied. On 2026-12-01, the owner explicitly accepted the revised engineering HTML reports and Excel workbooks for readability, usefulness and correctness, after the recorded actual-capture export reconciliation and subsequent report improvements (#904). R21 is accepted; this does not establish any separate API, cross-tenant, or lab gate.

All review tools remain Central-only and offline unless separately qualified. No write or rollback authorization follows from these additions.

### Workbench refinement acceptance

- [x] Filter captured assignment matrices before pagination; expose exact audit results, port prerequisites and snapshot navigation.
- [x] Add typed numeric thresholds to declarative audit checks; preserve unavailable evidence.
- [x] Strengthen local project manifest bounds, chronology evidence, default VLAN protection and spreadsheet format validation.

Implementation CI passed for #644–653. Customer-snapshot usability, authoritative Central contracts, prospective behavior and isolated write/rollback qualification remain open.

### Revision and cohort acceptance

- [x] Immutable revision lineage and independent manifest validation; exact same-capture project selection comparisons.
- [x] Typed allowed/excluded value checks and private audit Excel export.
- [x] Focused topology recipient review, filtered assignment matrix cohorts and private Excel export of the current matrix window.
- [x] Compare independently gated, bounded optimization objectives.
- [x] Extend captured ACL prefix investigation to CIDRs and focus NAC comparison on selected rule occurrences.

Portable review intent templates are implemented; cross-customer usability, global optimality, behavioral semantics, actual client authorization and live deployment remain unqualified. No production writes are authorized.

### Planning workflow acceptance

- [x] Reuse selections after successful offline plan revalidation, with independent validation against the newer capture.
- [x] Compare captured audit outcomes across confirmed same-tenant snapshots and save guided checks as reusable collections.
- [x] Filter consolidation scenarios and VLAN lifecycle reviews by captured context.
- [x] Select captured ports and compare literal target templates; inspect proposed VLAN name/identity evidence.
- [x] Export independently reconstructed private project review workbooks.

These items establish offline review capabilities only. Reusable cross-customer configuration templates, full prospective simulation, complete compliance, actual client authorization and operational/write qualification remain open.

### Reusable template and consistency acceptance

- [x] Import and export snapshot-bound project selection JSON files and accept standalone selections for verification.
- [x] Persist named literal port field templates locally, with validation and separate review of selected devices.
- [x] Compare observed effective configuration bodies for exact profile identities in a selected captured cohort, including typed field differences between qualified variants.
- [x] Save common observed port fields as named templates and export private template definitions.
- [x] Extend declarative audit operators to typed array membership and expose historical per-profile outcome evidence.
- [x] Link focused topology cohorts to additional workbenches and use captured audit selectors.
- [x] Summarize literal ACL destination coverage, preserving overlapping actions and unknown enforcement semantics.

Cross-customer template portability, full prospective semantics, live tenant acceptance and deployment qualification remain open.

### Profile field review acceptance

- [x] Build reusable literal field audit templates from qualified Library or captured effective profiles using explicitly chosen paths and target cohorts.
- [x] Preserve unavailable exact audit contexts and direction of comparable outcome transitions; prioritize audit differences and count missing required fields correctly.
- [x] Link qualified consistency variants directly to field review templates.
- [x] Review NAC candidate attribute differences for identical literal conditions.
- [x] Qualify new profile and planning workbenches at desktop/mobile widths in both themes with synthetic evidence.
- [x] Partition literal ACL destination coverage without inferring enforcement.
- [x] Export bounded consistency evidence and support visible qualified port bulk selection.

Explicit per-rule cross-customer selector rebinding and independent browser preview are implemented (#772). Actual cross-customer usability acceptance, live operational validation, full prospective simulation and write/rollback qualification remain open.

### Cohort and dependency review acceptance

- [x] Review known recipients of existing ancestor candidates, preserving per-device source chains and uncertain membership.
- [x] Inspect exact field paths in the bounded dependency graph.
- [x] Explicitly map source and target profile identities in reusable field checks; compose and exchange audit rule definitions.
- [x] Reject obvious credential fields and nested credential-bearing objects in reusable profile templates.
- [x] Export aggregate assessment Excel reports and inspect exact nonqualified consistency contexts.
- [x] Expose collapsed qualified ACL prefixes and current assignment matrix window summaries.

Full behavior simulation, authoritative tenant identity, customer-snapshot usability acceptance and production mutation qualification remain open.


## Practical workflow delivery and remaining gates

- [x] Exact supported advisor VLAN selection to freshly qualified private laboratory plan.
- [x] Independent read-only post-change verification against a reconstructed expected final VLAN state.
- [x] Bounded targeted single-device refresh with typed local/effective differences and optional fresh VLAN monitoring.
- [x] Correlate fresh literal monitored interface names with effective VLAN references and LAG/profile dependency observations.
- [x] Opt-in single-client NAC evidence using reported role, VLAN, saved registration, conditional policy attributes and bounded event metadata.
- [x] Extend the existing policy flow analyzer with exact-context named service and network-group evidence, without inferring full predicate or enforcement semantics.
- [x] Read-only live acceptance of targeted switch refresh, interface monitoring, scoped client selection and observed NAC event/extra-attribute response envelopes (2026-11-30). This does not qualify every monitoring adapter or actual authorization.
- [ ] Qualify additional migration mappings, actual policy attachment/enforcement, address-group predicate semantics and authorization outcomes with authoritative evidence.
- [ ] Isolated lab execution and rollback qualification; production changes remain unauthorized.
- [x] Consolidate the practical workflows into a coherent UI with minimal required selectors, clear evidence, progress and next actions. #832 and #836 deliver the shared guided browser entry point for targeted device review, client investigation and migration preflight, exact captured selectors, bounded local PowerShell handoff, explicit stages and links to qualification and manual verification. The local reports are stored in the selected workspace and opened only by explicit selection; bounded status/count evidence and private snapshot-binding status are displayed separately from anonymous unbound results. Desktop/mobile browser and regression CI passed. The browser does not execute Central operations itself; real customer usability, all live source qualification and isolated execution/rollback remain separate gates.

Treat these as engineering workflows, not additional independent generic workbenches. Implementation acceptance and live qualification are separate.


### Functional workflow extension

- [x] Fresh bounded selected-family migration evidence, including supported prerequisites, Library and assignment observations, and unchanged scope/serial identity.
- [x] Reuse existing promotion/removal and collateral verification against newly collected selected-family views.
- [x] Dependency-ordered destination and reverse-order cleanup review goals, preserving blocking conditions.
- [x] Extend exact-recipient VLAN lab promotion to explicitly selected Global scope.
- [x] Targeted switch interface and LAG monitoring and literal fresh configuration correlation.
- [x] Explicit source/destination IP membership against qualified literal network groups, including supported single-level exclusions.
- [x] Opt-in fresh connected device configuration in the client authorization investigation.
- [ ] Qualify all added live adapters against actual tenant responses and counts. Direct client detail accepted for the tested contract on December 1 (G08); remaining collection and operational gates stay open.
- [ ] Obtain authoritative rule-selection and authorization outcome evidence from supported Central contracts; complete policy attachment and enforcement semantics.
- [ ] Qualify direct source-scope Library migration and additional family-specific mutation/rollback adapters in an isolated lab.

UI integration is in progress independently of remaining live qualification: task-oriented dashboard paths (#775), captured prospective selectors (#776), and revision lineage (#777). Read-only observations and simulated laboratory tests are not production authorization.

- [x] One bounded anonymous live workflow qualification command for targeted device monitoring, optional client context, and explicit migration preflight (#729). Targeted switch, scoped client/event and automatic selected-family migration workflows have been exercised on a real tenant; incomplete count evidence remains a separate gate; explicit operator-selected migration preflight subsequently exercised successfully.


### Additional functional acceptance

- [x] Exact captured inbound SVI policy attachment evidence (#731).
- [x] Targeted WLAN and authentication dependency family support; pagination-aware count qualification (#732).
- [x] Explicit direct source-scope Library VLAN readiness, without executable plan generation (#733).
- [x] Targeted active configuration deployment issue observations for one selected device (#734).
- [ ] Qualify actual same-scope local/shared coexistence and safe migration ordering in an isolated lab.
- [ ] Qualify authoritative Central NAC authorization decision evidence; do not infer a matched rule from output attributes.
  - Tenant-neutral acceptance: discover policies, rules, roles and clients from the selected tenant's evidence. Do not hard-code customer identifiers, object names, expected rule counts, addresses, regions or exceptions. Treat absent, incomplete, unattributed and historical observations separately; unused rules need not be exercised to qualify the generic read-only workflow. Browser-exported evidence is optional offline input, not a supported or independently verified API adapter. Do not add a production dependency on an undocumented GUI endpoint. Defer capabilities that lack a reusable and supportable contract.

- [x] Fresh selected-device policy flow investigation without stale definition fallback (#735).
- [x] Anonymous deployment health qualification and explicit Library-only readiness selection (#736).


### First live workflow acceptance

- [x] Targeted read-only switch refresh and interface monitoring observed successfully in a real tenant.
- [x] Exact literal monitored interface identities correlated with fresh effective configuration.
- [x] Device-scoped connected-client list and exact client picker live-qualified; reported role, VLAN, port, captured device and registration correlated; targeted configuration refresh completed.
- [ ] Qualify direct client-detail response, individual fresh definition observations and authoritative NAC event/rule evidence separately. December 1 targeted live probe: scoped client list contained nine valid selectable MACs. One selected exact direct client GET with literal colon-separated MAC returned HTTP 200, nine known fields, eight shared fields all equal, and matching device identity. G08 is accepted for the tested direct-detail contract; actual rule-selection, authorization and broader adapter acceptance remain independent.
- [ ] Qualify count/identity evidence gaps for local empty collections, LAG monitoring and deployment issue responses independently. December 1 targeted probe: one LAG row with top-level count=1 but no total; active issue response had four list fields and no device identity in saved or fresh shape. Returned count agreement is distinct from complete collection or authoritative device identity. No identical probe required. December 1 follow-up: both selected roles and AAA unfiltered committed reads returned empty objects without count metadata. All 85 Library captures lack count metadata (62 parsed lists, 23 empty objects, 398 rows with matching identity); the two system-info partial collections still lack count qualification. No absence or completeness inferred.
- [x] Execute explicit selected migration preflight on a real tenant: operator-selected read-only proposal, 32 GETs, zero mutations, five of five exact keyed profile bodies equal. Collection and assignment completeness remain unqualified.
- [ ] Isolated lab deployment and rollback qualification.

No customer identifiers, raw configurations or tenant reports are included in the repository.


### Live client event acceptance (2026-11-30)

The anonymous tenant diagnostic observed one client-scoped event with a unique event identifier and exact returned client MAC; its additional attributes endpoint returned one valid envelope and four label/value rows. The run used 22 logical GETs and zero mutations. Event retrieval and the observed extra-attribute response shape are live-qualified; complete event history, independent detail response identity and actual NAC authorization are not. The selected VLAN and port definitions were observed; the role was count-confirmed absent in the queried collection. Two captured policies contained nine unqualified enforcement occurrences and the policy collection count was unconfirmed. This is an adapter/evidence gap, not evidence of a missing matching policy.


### Follow-up tenant evidence (2026-11-30)

Offline NAC requalification recovered 14/14 RADIUS attributes across seven rule profiles: seven ATTR_ARUBA_ROLE and seven ATTR_POLICY_ACTION. Default enforcement remains missing for both policies, all seven wrappers contain one unsupported field, and policy collection completeness is unconfirmed. Extraction is live-capture validated, not a complete enforcement or authorization decision. Initial automatic migration selection stopped before any Central requests because the restricted lab-planner candidate filter found no supported saved candidate. Read-only review selection is distinct from lab write eligibility. No mutation was attempted.


### Live migration preflight acceptance (2026-11-30)

Generalized automatic review selected an exportable saved proposal and completed live preflight across one configuration family and ten scopes: 8 unchanged comparisons, 0 observed drift, 13 unqualified comparisons, no individual conflicts, no budget exhaustion; assignment comparison remained unqualified. 27 logical GETs and zero mutations. The read-only preflight workflow is live-qualified; complete collection equality, migration readiness, behavioral equivalence and isolated execution/rollback are not. The anonymous aggregate did not identify which comparison side lacked count evidence. Preserve saved/fresh and local/effective/Library coverage separately; never interpret absent counts as absent configuration.


### Migration evidence limitation confirmed (2026-11-30)

The enhanced targeted preflight reproduced the same 27-GET result. Saved and fresh collections each contained six uncounted empty local responses, six uncounted empty effective responses, and one uncounted empty Library response. Four local and four effective comparisons were count-qualified and unchanged. No positive differences were observed. The saved assignment inventory was a partial response; the fresh assignment inventory had no confirmed count. Repeating this unchanged diagnostic is not a remediation. The generalized read-only preflight acceptance is complete; complete collection absence/equality and migration readiness remain blocked pending authoritative count or independently qualified evidence. Do not interpret empty objects as confirmed absence or enable writes based on repeated empty responses. Explicit selected-proposal preflight was subsequently exercised; isolated lab acceptance remains separate.


### Integrated engineering sprint acceptance (2026-11-30)

- [x] Preserve conflicting assignment bodies in collection and review; do not select a conflicting inventory body for keyed comparison (#768, #770).
- [x] Reuse tenant-wide scope discovery and prospective cohort evidence indexes (#767, #771).
- [x] Provide bounded opt-in individual assignment and selected-profile GET verification, without claiming complete collections or authorizing writes (#769, #774).
- [x] Explicitly rebind reusable declarative rule selectors and preview a separate customer-specific copy (#772).
- [x] Explain distinct migration preparation blockers, including paired uncounted empty collections and keyed assignment disagreements (#773).
- [x] Group existing workbenches into task-oriented dashboard paths and suggest captured prospective scope/profile identities (#775, #776).
- [x] Show complete saved project revision lineage and export transitive prerequisites, recipient contexts and cleanup order in private project workbooks (#777, #778).

These are merged implementation milestones. Customer usability, authoritative policy enforcement and lab mutation/rollback remain separate. Bounded selected keyed profile reads have now been exercised successfully in one live configuration family; assignment reads remain unqualified. The automatic selected-family preflight is already live accepted; do not repeat it solely to recreate the same empty collection results.


### External qualification boundary (2026-11-30)

The operator has no isolated Central lab. Live mutation, coexistence and rollback qualification remain deferred, not completed; the read-only product remains the delivery priority. The bounded VLAN streaming probe returned HTTP 403, zero events and zero configuration mutations. No repeated identical probe, additional subscription purchase or production configuration change is required. Existing Central-only read paths remain unchanged.


### Operator-selected migration preflight acceptance (2026-11-30)

The anonymous operator-selected report confirms 32 GET attempts, zero mutations, one family and ten scope pairs. Eight collection comparisons were unchanged; zero drift, baseline individual conflicts, adapter failures or budget exhaustion. Thirteen paired empty objects remain uncounted (six local, six effective, one Library). Five of eight eligible exact keyed profile contexts were read, all five body-equal. No eligible captured assignment identity was available, so zero keyed assignment requests were attempted; saved assignment collection partial, fresh count unconfirmed. This closes explicit read-only selection/preflight and validates the tested keyed profile path. It does not establish assignment completeness, empty collection absence, full family coverage, dependency completeness, behavioral equivalence or migration safety. No repeat of this diagnostic is required.
