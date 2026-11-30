# Functional capability audit

Baseline: main 4c30bad9b660e184ee9912ad909899e03c0ab79c, 2026-11-29. PR #530 CI run 46297098370 passed 749 tests, including 33 catalog entries at three viewport/theme combinations and larger synthetic picker/worklist coverage.

Based on repository routes, implementation, README, ROADMAP and open issues #2, #216, #461 and #170. This is a functional audit, not an exhaustive security code review, live Central contract certification or new customer capture.

## Capability matrix

| Capability | Implemented | Remaining limitation |
|---|---|---|
| Central connection and collection | EU region discovery, transient credentials, standard/deep/targeted reads, recovery, progress and private snapshots | Live authority and API response qualification; browser credential flow is EU-only |
| Customer workspaces | Separate private directories, switching and continuity checks | Authoritative tenant ID; region, Global and serial agreement is not definitive |
| Inventory and scopes | Devices, site/group/collection membership, device review, group move/rename previews | Membership/authority qualification, no group writes |
| Explorer | Saved/effective, raw-only and individual reads, source tracing, object/typed-field search | Full schema coverage, actual precedence/defaults, unresolved individual reads |
| Library | Shared profiles, observed assignments/usage, duplicate names, retention and migration candidates | Complete reverse references, identity semantics and safe deletion |
| Comparison | Multi-scope and device typed differences, nested fields, ordered lists | Behavioral equivalence and cross-function applicability |
| Device overrides | Global/nearest-scope matches, separate readiness and blockers | Prospective inheritance and assignment restoration |
| Consolidation | Grouped candidates, destination impact, review-only exports, dependency order | Qualified executable operations; no production apply |
| Assignment planning | Single/multi-profile placement, recipients, committed/effective conflicts, unknowns, cycles and atomic collisions | Actual scope/module support, permissions, precedence and deployment |
| Port reuse | Repeated settings, exact mappings, shared/local fields, existing profile matches | Safe conversion and preservation of topology and operational behavior |
| Policy/ACL | Effective variants, supported ordered predicate subsets, literal IP overlaps, referenced service-port and address-group component comparisons, captured policy-group order | Complete service/address semantics and resultant enforcement |
| Switch security | Access security, AAA, port/VLAN dependencies | Client enforcement and full reference coverage |
| Wireless | SSID and access dependencies, AP cohort variants | RF, roaming and operational client behavior |
| Routing | SVI, VRF, interface/protocol evidence and fleet variants | Operational routes, adjacencies and forwarding |
| NAC | MAC registrations, tags, authentication/stores, policy/default/rule context and role/VLAN visibility | Actual authorization; no bulk NAC mutations; secret collection excluded |
| Dependencies | Observed consumers/prerequisites, compact VLAN sets, qualified gaps | Full reference semantics and operational usage |
| Assurance | Scope health, optimization, dispositions, identity checks, keyed gaps and customer report | Not a verified health score; dispositions are not change approval |
| Standards/drift | Immutable standards, field selection, exact exceptions with expiry/revocation, trends, snapshot comparison | Verified tenant identity and complete observations |
| Remediation | Independent plan reconstruction, newer-capture revalidation, collateral review and rollback evidence | Manual changes; no guaranteed rollback |
| Laboratory VLAN engine | Restricted CLI plan, fresh preflight, approval digest, journal, guarded compensation and simulated tests | Isolated live write and rollback qualification; no production use |
| UI and exports | Responsive workbenches, navigation, search, filters, presets, CSV/JSON, printable reports | Customer acceptance and timings; CSV is not native XLSX |

## Consolidation scenario coverage

All C01–C18 have some read-only review coverage in ROADMAP.md. None authorizes a mutation. C03 (defaults), C09 (identity semantics), C11 (port conversion), C14/C16 (operational visibility/usage), C15 (complete dependencies) and C17 (cross-function applicability) remain materially partial. C01/C02/C05/C06/C07/C13 require verified prospective inheritance, membership, assignment restoration and change behavior. C04/C08/C10 are investigation queues. C12/C18 compare chosen baselines and captures; tenant/intent qualification remains open.

## Remaining work, in priority order

| Priority | Work package | Acceptance criteria |
|---|---|---|
| P0 | Authoritative scope and tenant model | Verify tenant identity, authority and actual scope membership; retain ambiguous records |
| P0 | API capability backlog (#461) | Refresh/diff catalog; qualify relevant safe selectors, schemas and applicability; document unavailable or excluded paths |
| P0 | First operational VLAN workflow (#2) | Independently qualify non-protected candidate; fresh preflight; isolated lab create/assign/remove/verify and recovery; explicit approval |
| P1 | Reference and policy semantics | Documented service/address/ACL and port/LAG/SVI/WLAN/AAA/NAC references; unknowns fail closed; no simulated enforcement claim |
| P1 | Cross-workbench engineering | Direct navigation and exact dependency investigation; coherent review, revalidation and verification workflows |
| P1 | Tenant UI acceptance (#216) | Existing customer capture, realistic worklists, actual journeys and browser timings; no new Deep run |
| P2 | Operational evidence | Qualify Central monitoring for intended configuration, authorization and use; no inference from absent observations |
| Gated | Broader mutation adapters | Per-module operation and rollback qualification, least privilege, exact preflight and approval |

The latest anonymous ledger documented in #461 reported 280 attempted of 407 catalog paths, with 127 unattempted (117 selector-required, 10 without a path selector). This is historical endpoint attempt coverage, not configuration completeness. The coverage backlog represents every path in that ledger. Layer 2 IGMP/MLD snooping, omitted server-group fields and authority remain unresolved vendor-contract matters. Performance remains maintenance-only (#170).

## Release interpretation

The read-only toolbox is feature-rich and regression-tested. Production configuration management is not release-qualified. Do not present API attempt percentage, offline test coverage or recommendation count as an overall product completion percentage. Continue offline development where evidence permits. Separate live read-only qualification from isolated write/rollback testing. No direct-device access, production writes, credential exports or unnecessary collection to increase coverage counts.

## P1 implementation follow-up (2026-11-29)

- #532: policy/service/group collection ambiguity and pagination-safe service absence.
- #533: bounded directed dependency cycle witnesses in exact captured contexts.
- #534: continuation from whole-plan revalidation to verification without manifest re-upload; fresh confirmation and reconstruction mandatory.
- #535: specific preview-blocker guidance and evidence links without changing local disposition identities.
- #536: offline catalog path/query-variant reconciliation and documented May-November release-note register; not a refreshed vendor collection or new executable endpoints.

- #537: exact-context literal TCP/UDP service-port component relationships.
- #538: release-note register and pinned-catalog presence in Coverage.
- #539: literal IPv4/IPv6 HOST and NETWORK group-component comparisons, preserving unsupported and ambiguous items as unresolved.
- Public Postman Configuration APIs collection metadata checked 2026-11-29: revision remains 2026-04-14T09:49:57Z (collection UID `32717089-1d8b9f9e-2137-4a7d-b735-1b3c06f87e70`). Metadata equality does not prove complete contract coverage; the release-note register is not an executable catalog.

### Further offline qualification

- #541: compare literal address components across observed exclusion chains and retain direct exclusion references; suppress contradictory definitions. Exclusion and inversion set evaluation remains unqualified.
- #542: retain the exact root-to-cycle witness path within the same captured dependency context.
- #543: validate the encoded continuation form size against the unchanged request limit; preserve manifest validation and fresh confirmation.
- #544: report sanitized catalog input quality, rejected row categories and duplicate signatures; malformed or empty input remains unqualified.

- #545: distinguish excluded Library and scoped promotion destinations, remaining placement options and observed conflict categories without changing preview eligibility.

### Engineering evidence and investigation continuation

- #547: duplicate collection records cannot qualify dependency traversal, port consolidation or inheritance analysis; contradictory observed references remain visible.
- #548: literal transport clause relationships preserve protocol and source/destination port boundaries; no complete rule matching or shadowing inference.
- #549: preflight details identify changed scope/view contexts and prerequisites, with direct original-proposal and current dependency investigation links.
- #550: exact resource/selector API version alternatives and documented query variants are available in offline catalog review and Coverage; response equivalence remains unverified.

### Policy, routing and migration evidence continuation

- #551: suppress automatic Library retention preference on ambiguous collection visibility.
- #553: ambiguous policy sequence target collections and incomplete pagination cannot establish qualified visibility or absence.
- #554: identify combined literal destination prefix coverage in the same source-role/VRF context, without an enforcement or removal claim.
- #555: explicit VRF dependencies from Ethernet, portchannel, VLAN and loopback interfaces; omitted VRF defaults are not inferred.
- #556: plan revalidation compares assignment collection qualification, scoped read outcomes and relevant keyed identity evidence in addition to observed rows.
- #557: apply documented removal and privacy exclusions to the endpoint backlog while preserving historical request outcomes.

### Recipient and aggregate address qualification

- #558: duplicate scope identities cannot qualify exact membership or placement recipient sets.
- #560: bulk and duplicate-profile migration worklists preserve ambiguous scope and recipient uncertainty.
- #561: compare unions of fully parsed literal address components within one captured reference context; exact IPv4/IPv6 overlap cardinality is not an effective group-set or enforcement claim.

P1 tracks remain active. Full semantic policy/address analysis, live contracts, complete dependency qualification and production changes remain open.


### Expanded policy, dependency and migration workflows

- #562: explicit DNS, NTP and SNMP VRF dependencies.
- #565: strict multidimensional TCP/UDP predicate comparisons within policies and ordered policy groups.
- #566: same-device/view VRF compatibility review including routing interfaces and service consumers.
- #567: transitive prerequisite graph and target body comparison across saved captures.
- #568: selector spelling drift and cross-version route-shape candidates; selector and response equivalence remain unqualified.
- #569: destination and recipient prerequisite compatibility for exact proposed profile bodies.
- #570: offline public Postman collection import; no automatic catalog refresh or tenant requests.
- #571: explicit inbound SVI policy association review.
- #572: anonymous explicit predicate, sequence, VRF and SVI policy qualification counts.
- #573: bounded destination prerequisite drift inspector and anonymous planner prerequisite qualification.
- #574: separate numeric protocol-only service comparisons, bounded comparisons and ambiguous scope detection.
- #575: mathematical combined earlier two-axis transport coverage, preserving witness positions and action differences.
- #576: duplicate scope identities cannot qualify reference traversal or alternative scope observations.
- #577: selected SSID downstream access paths, unqualified boundaries and cycle witnesses in the captured effective context.
- #578: whole-plan post-change prerequisite comparison at original proposed body and recipient contexts.
- #579: explicit single-level same-family literal address subtraction; missing flags, nested exclusions, unsupported entries and actual enforcement remain unqualified.

All of the above are merged and passed PR CI. No fresh tenant acceptance or production changes were performed. Full policy enforcement, live API contract coverage and isolated write/rollback qualification remain open.


### Standalone object and access review continuation

- #582: anonymous combined policy and single-level exclusion counts.
- #583–585: duplicate scope evidence cannot qualify fleet/group membership, migration visibility or Library usage and retention preference.
- #586: combined cross-policy literal transport coverage with exact policy/rule occurrence witnesses.
- #587: standalone address-group workbench for all captured definitions, including names without observed policy references.
- #588: joint explicit NAC VLAN/role candidates by exact policy occurrence and device/function evidence.
- #589: nested exclusion-chain observations, cycles and unqualified boundaries.
- #590: retain independent-only service definitions, excluding them from relationship comparisons.
- #591: independent traversal budget for the selected dependency direction.
- #592: parse explicit mixed-family HOST/NETWORK components without combining address spaces.
- #593: identity-store consumer counts across authentication and authorization; pairing not inferred.
- #594: anonymous configuration-only NAC qualification; no registration records examined.
- #595: per-device routing association review workload, separate from profile counts.
- #596: literal mixed-family union partition relationships and exact counts, not whole-group equivalence.
- #597: same-context explicit numeric protocol-only service relationships in policy rule evidence.
- #598: anonymous standalone Library object and combined cross-policy coverage qualification, separating captured sequences from Library previews.

All listed PRs merged after CI. Tenant acceptance and operational behavior remain unverified.

### Migration evidence qualification continuation

- #600–603: retain destination context drift, read qualification changes, duplicate device identity protection in collateral verification and exact keyed assignment payload changes.
- #604: qualify primary device continuity and configuration history with unique scope/serial evidence.
- #605: distinguish potential uncertain-recipient overlaps from confirmed plan-selection conflicts.
- #606: display recipient context changes and exact prerequisite paths, including compact VLAN ranges.
- #607: trace downstream dependencies of the proposed profile within exact observed destination contexts.
- #608: preserve observed assignment inventory while withholding destination qualification over contradictory independent reads.
- #609: expose possible recipient overlap pairs in browser previews and private exports.
- #610: show exact downstream prerequisite changes independently of direct rows and context counts.

All listed changes merged after CI. Live tenant acceptance, applicability, operational verification and write/rollback qualification remain open.


### New engineering workbench sprint

- #612: captured configuration scope topology with exact membership focus.
- #613: bounded Library profile/device assignment and body visibility matrix.
- #614: evidence-aware placement alternative ranking with three explicit objectives.
- #615: typed literal customer-defined field audit.
- #616: hypothetical role-to-role policy flow predicate review.
- #617: integrated VLAN definition, SVI, consumer and monitoring lifecycle review.
- #618: selectable directed dependency graph in exact captured context.
- #619 and #622: selected-port common literal field designer and preservation of non-promoted local settings.
- #620: exact profile history across bounded saved captures.
- #621: private printable architecture inventory and JSON export.

All listed PRs merged after CI. The workbenches use captured evidence, not live operations. They are first implementations of the larger feature packages; full inheritance simulation, globally combined optimization, reusable audit rule collections, project persistence, complete physical topology, operational validation and executable changes are not established.


### Extended engineering workbench sprint

- #625 and #633: reusable declarative audit collections, evaluation and private local persistence.
- #626: bounded multi-level dependency exploration in an exact captured context.
- #627: combined greedy consolidation scenario with validated manifest review gates.
- #628: prospective inherited-source candidate review with explicit precedence and routing protection boundaries.
- #629 and #634: private snapshot-bound project persistence and integration with plan revalidation/manual change verification.
- #630: native private Excel architecture export.
- #631: IPv4/IPv6 role ACL destination investigation.
- #632: literal NAC policy condition and candidate enforcement comparisons.
- #636: exact cohort/profile selection for individual audit rules.
- #637: audit collection byte bounds and symlink protection regression.
- #638: quick navigation and contextual workbench entry points.
- #639: exclude additional propagation by default in combined optimization.
- #640: exact optional cohort and profile selectors in reusable audit collections.

All listed changes merged after CI. They do not establish global optimization, physical topology, client authorization, live operational acceptance or deployment safety.

### Engineering workbench refinement sprint

- #641: real saved-snapshot regression for combined scenarios and project persistence, including stale selection rejection.
- #644: Excel workbook view and sheet/cell limits.
- #645: bounded rule evidence inspector with captured profile links.
- #646: strict project manifest JSON and UTF-8 byte bounds.
- #647: explicit VLAN 1 protection in lifecycle review.
- #648: equal capture timestamps cannot establish chronological change order.
- #649: direct validated original capture navigation from projects.
- #650: typed numeric thresholds for custom and reusable audits.
- #651: assignment matrix profile/device filters before pagination.
- #652: exact port prerequisites and captured port links.
- #653: timeline capture names and navigation with fresh confirmation.

All listed PRs passed CI and merged. These changes do not qualify live tenant behavior or production deployment.

### Project revision and cohort sprint

- #655: immutable project revisions and lineage navigation.
- #656: typed allowed/excluded value audit checks.
- #657: native audit collection Excel export.
- #658: scope membership filtering for assignment matrices, with uncertainty separate.
- #659: topology recipient lists and cohort navigation.
- #660: focused NAC condition comparison budget.
- #661: literal role ACL destination CIDR comparisons.
- #662: exact snapshot-bound project selection comparison.
- #663: optional comparison of three bounded optimization objectives.

- #664: private Excel export of the filtered assignment matrix window.

All ten listed changes passed PR CI and merged. The customer-specific acceptance, complete behavioral semantics and deployment qualification gates remain open.

### Planning and audit history sprint

- #667: save revalidated selections as new independently snapshot-bound projects.
- #668: compare saved audit collections across confirmed same-tenant captures.
- #669: VLAN lifecycle scope cohort selection.
- #670: bounded exact captured port picker with topology protection.
- #671: save custom audit rules as reusable collections.
- #672: preserve selected matrix cohort during pagination.
- #673: private reconstructed project Excel workbooks.
- #674: filter individual and combined consolidation scenarios by exact function and family before ranking.
- #675: compare captured port fields against literal target templates.
- #676: proposed VLAN name and identity review with protected and unknown states.

All ten implementation PRs passed PR CI and merged. Cross-capture audit comparisons are bounded and do not establish complete compliance. Literal port and VLAN planning does not establish applicability, live behavior or safe deployment.

### Reusable template and consistency sprint

- #680: private persistent named literal port templates with validated local save, load and deletion.
- #681: typed array membership operators for custom and reusable audits.
- #682: exact cohort navigation from topology to audit and VLAN review.
- #683: detailed historical audit outcome transitions and before/after investigation links.
- #684: literal role ACL permit/deny address coverage and overlap counts.
- #685: bounded generic configuration consistency workbench across captured device cohorts.
- #686: project selection JSON import/export and standalone manifest verification.
- #687: dependent captured scope and configuration-family audit selectors.

- #688: save observed common port fields as reusable templates; private named-template export.
- #689: typed field comparison between qualified consistency variants.

All ten changes passed PR CI and merged. Configuration consistency is literal body comparison, not an approved standard or behavioral simulation. Template reuse requires fresh review of the selected context; no production writes are authorized.

### Profile field review sprint

- #691: reusable literal profile-field audit templates across captured configuration families.
- #692: retain unparsed device contexts in exact profile audits.
- #693: literal ACL destination coverage partition and family mismatch disclosure.
- #694: native private configuration consistency workbook.
- #695: bounded qualified visible-port bulk selection.
- #696: directional historical audit outcome comparisons.
- #698: explicit captured profile-field path picker.

- #699: exact consistency variant to reusable field review navigation.
- #700: prioritize audit differences and correctly count missing required fields.

- #697: NAC condition differences worklist with exact rule occurrence links.
- #701: expanded desktop/mobile and light/dark browser acceptance for planning and profile review workbenches.

All ten implementation PRs and the additional browser acceptance PR passed CI and merged. All capabilities remain offline and review-only; literal comparisons do not qualify behavior or deployment.

### Cohort and dependency sprint

- #703: bounded cohort-wide prospective ancestor review.
- #704: field-path evidence for displayed dependency graph edges.
- #705: explicit source-to-target profile identity mapping.
- #706: compose validated saved audit collections without mutating originals.
- #707: aggregate customer assessment Excel workbook.
- #708: exact consistency evidence for unqualified and absent device contexts.
- #709: prevent obvious credential fields and nested credential-bearing objects from entering reusable profile templates.
- #710: standalone reusable audit definition import/export.
- #711: collapsed literal ACL prefix evidence and private query export.
- #712: per-profile assignment matrix window summaries.

All ten implementation PRs passed CI and merged. All observations remain subject to existing captured evidence and qualification boundaries.


### Functional workflow sprint

#723 generalized read-only live migration preflight and fresh postchange verification across selected supported collection families. #724 extends targeted switch troubleshooting with interface/LAG monitoring. #725 adds qualified literal address-group membership to the existing flow analyzer. #726 refreshes the exact observed client device configuration. #727 adds explicitly selected exact-recipient Global VLAN lab promotion. #728 adds staged manual review goals to live migration evidence. All six passed CI and merged.

Actual tenant contract acceptance, authoritative enforcement and NAC matched-rule evidence, direct device-scope Library migration and further family-specific execution/rollback qualification remain outstanding.

#729 adds the bounded anonymous live workflow diagnostic; CI passed and it merged. Live tenant results are not yet available.


### Live engineering readiness extension

#731–734 passed CI and merged. Existing policy analysis now identifies exact captured inbound SVI references. Targeted refresh supports wireless/access dependencies and per-device deployment issue retrieval. Explicit Library VLAN readiness is implemented; direct local/shared migration execution remains gated. No tenant calls or isolated lab tests were performed by CI.

#735 and #736 passed CI and merged. Fresh flow review reuses targeted configuration collection; anonymous live qualification now includes deployment issue status. Full enforcement semantics remain unqualified.


### Live workflow evidence

A first tenant diagnostic confirms targeted configuration and interface monitoring operations, with exact interface correlation. The client request failed, LAG count and deployment response identity remain unqualified, and migration preflight was not requested. No mutation was performed. Keep implementation CI, live read acceptance and production write qualification distinct.


### Client live acceptance

The explicit device-scoped connected-client picker was exercised successfully against a live tenant. The selected exact MAC matched the reported connected device and a captured NAC registration; role, VLAN and port were returned and targeted configuration refresh completed. Direct detail requests remain unqualified. No literal candidate policy occurrence was reported in this run; that does not establish the selected policy or an authorization decision. No mutation was performed.


### Live client event acceptance (2026-11-30)

The anonymous tenant diagnostic observed one client-scoped event with a unique event identifier and exact returned client MAC; its additional attributes endpoint returned one valid envelope and four label/value rows. The run used 22 logical GETs and zero mutations. Event retrieval and the observed extra-attribute response shape are live-qualified; complete event history, independent detail response identity and actual NAC authorization are not. The selected VLAN and port definitions were observed; the role was count-confirmed absent in the queried collection. Two captured policies contained nine unqualified enforcement occurrences and the policy collection count was unconfirmed. This is an adapter/evidence gap, not evidence of a missing matching policy.


### Follow-up tenant evidence (2026-11-30)

Offline NAC requalification recovered 14/14 RADIUS attributes across seven rule profiles: seven ATTR_ARUBA_ROLE and seven ATTR_POLICY_ACTION. Default enforcement remains missing for both policies, all seven wrappers contain one unsupported field, and policy collection completeness is unconfirmed. Extraction is live-capture validated, not a complete enforcement or authorization decision. Initial automatic migration selection stopped before any Central requests because the restricted lab-planner candidate filter found no supported saved candidate. Read-only review selection is distinct from lab write eligibility. No mutation was attempted.


### Live migration preflight acceptance (2026-11-30)

Generalized automatic review selected an exportable saved proposal and completed live preflight across one configuration family and ten scopes: 8 unchanged comparisons, 0 observed drift, 13 unqualified comparisons, no individual conflicts, no budget exhaustion; assignment comparison remained unqualified. 27 logical GETs and zero mutations. The read-only preflight workflow is live-qualified; complete collection equality, migration readiness, behavioral equivalence and isolated execution/rollback are not. The anonymous aggregate did not identify which comparison side lacked count evidence. Preserve saved/fresh and local/effective/Library coverage separately; never interpret absent counts as absent configuration.


### Migration evidence limitation confirmed (2026-11-30)

The enhanced targeted preflight reproduced the same 27-GET result. Saved and fresh collections each contained six uncounted empty local responses, six uncounted empty effective responses, and one uncounted empty Library response. Four local and four effective comparisons were count-qualified and unchanged. No positive differences were observed. The saved assignment inventory was a partial response; the fresh assignment inventory had no confirmed count. Repeating this unchanged diagnostic is not a remediation. The generalized read-only preflight acceptance is complete; complete collection absence/equality and migration readiness remain blocked pending authoritative count or independently qualified evidence. Do not interpret empty objects as confirmed absence or enable writes based on repeated empty responses. Explicit selected-proposal and isolated lab acceptance remain separate.
