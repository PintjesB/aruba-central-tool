# Roadmap acceptance register

> **Historical acceptance record.** Owner decision, 2026-12-01: the [active product roadmap](ACTIVE_ROADMAP.md) supersedes this document for delivery priorities and routine progress reporting. Original criteria and evidence below are retained for traceability, not as active tasks. No production execution safety gate is relaxed.

Reconciled 2026-12-01 against main and the recorded customer evidence. This register is a dependency view of the existing roadmap, **not a replacement for its acceptance criteria**. The original 162 milestones are retained. The register records the 30 open items individually, preserving their original text in the machine-readable companion. The nine gate groups deduplicate follow-up work, not acceptance. Closing a gate requires reviewing each linked item independently.

## Implementation versus full acceptance

| Measure | Count |
|---|---:|
| Original accepted | 132 / 162 |
| Open: delivered in current supported scope | 3 |
| Open: partial | 18 |
| Open: external qualification only | 9 |
| Distinct shared gate groups | 9 |

Do not add the three implementation-delivered items to the accepted count. They still require the stated qualification. Partial does not imply a known percentage of completion. External does not establish that all desired software exists. No production authorization follows from this register.

## Shared qualification gates

| Gate | State | Next evidence | Linked original items |
|---|---|---|---|
| G01 Collection envelopes, keyed bodies and counts | needs_authoritative_evidence | December 1: alternate roles/AAA GETs still empty without counts; 85 Library collections lack counts; two partial system-info reads. Require changed selectors or documented count contracts. | R01, R04, R05, R07, R09, R24, R29, R30 |
| G02 Tenant and membership authority | needs_authoritative_evidence | Site assignment, group membership and provisioning qualified for all 61 observed devices (#920, #922). Positive collection parentage, configuration authority and platform applicability remain unqualified. Central-native tenant identity unavailable; external integration excluded. | R02, R05, R18 |
| G03 Inheritance, defaults, references and applicability | needs_authoritative_evidence | December 1: 14 reference observations in 10 investigation groups remain on the same saved capture after #882–#885, down from 2,709. Six role VLAN names, one policy role and seven conditional NAC observations remain. Require actual source intent, applicable forwarding context and authoritative semantics. Do not repeat unchanged selectors or infer absence/non-use. | R03, R04, R09, R10, R13, R17, R19, R22, R26, R27 |
| G04 Refreshed vendor catalog | blocked_vendor | New complete public sanitized catalog; compare against pinned revision and qualify useful candidates. | R07, R08, R09 |
| G05 VLAN IGMP/MLD | blocked_access_or_contract | IGMP stream HTTP 403; Foundation switches, no documented MLD field. Revisit only when entitlement or source changes. | R06 |
| G06 Isolated execution, mutation and rollback | blocked_lab | Owner-confirmed deferral, December 1: all 13 linked full-acceptance milestones remain open until an isolated lab becomes available and the owner reopens the gate. No production writes or executable-adapter expansion. Independent read-only work may continue. | R03, R10, R11, R12, R13, R14, R15, R16, R22, R23, R26, R27, R31 |
| G07 Policy and NAC decision semantics | needs_authoritative_evidence | Optional offline GUI decision correlation demonstrated (#902–#903); supported API, independent decision verification and actual policy attachment/predicate/side-effect behavior remain unqualified. Do not require every configured rule to have historical traffic. | R04, R16, R17, R20, R22, R25, R28, R29 |
| G08 Client detail identity | qualified_tested_contract | December 1: selected direct detail HTTP 200, exact MAC and device identity, eight of eight shared fields equal; do not repeat absent contract changes. | R07, R16, R20, R24, R29 |
| G09 Operational adapter counts and identities | needs_authoritative_evidence | December 1: one LAG row and count=1, no total; saved and fresh deployment issue response lack device identity. Require authoritative count/identity semantics, not an identical repeat. | R07, R13, R24, R30 |

## All open original milestones

| ID | Original scope (short label) | Implementation | Delivered evidence | Remaining acceptance | Gates |
|---|---|---|---|---|---|
| R01 | Collection views | partial | Named adapter matrix, count/pagination guards (#814, #820, #824, #849) | Qualify each remaining view with authoritative counts, completeness and supported selectors. | G01 |
| R02 | Membership and platform authority | delivered | 61/61 saved inventory/scope identity matches; literal metadata guards (#817, #821, #849, #850); live site-assignment reconciliation (#920); all four device groups and both provisioning partitions reconcile (#922); offline persona mapping analysis (#923) | Positive collection parentage, authoritative configuration authority and platform applicability; actual offline mapping outcomes not yet supplied. No unchanged live probe repeat. | G02 |
| R03 | Inheritance and replacement | partial | Existing precedence and prospective comparisons (#838, #847) | Qualify remaining module cardinality, all scope levels and Library restoration with authoritative behavior evidence. | G03, G06 |
| R04 | Module contracts | partial | 86 named adapters; 13,279 matching identities; module contract/reference register (#842, #845); same-capture reference qualification: 14 observations in 10 groups (#866–#885) | Qualify schemas, defaults, applicability, cardinality and reference completeness for every supported module. | G01, G03, G07 |
| R05 | Snapshot continuity | delivered | Snapshot preservation, conservative continuity checks and explicit incomplete coverage (#816, #831, #849); #920 live 61/61 saved serial overlap and stable current identity/site fields | Central-only continuity and scope/assignment completeness; explicitly disclose unavailable authoritative tenant identity. | G02, G01 |
| R06 | VLAN snooping | external | 29 VLAN stream candidates; HTTP 403; Foundation 6100 tier; no documented MLD stream field | Changed Central entitlement or supported contract for IGMP and MLD. | G05 |
| R07 | Keyed and specialized reads | partial | Pinned catalog, keyed capture, scoped operational and firmware review; adapter budget ledger (#815, #833, #835) | Reconcile remaining documented operations and qualify response semantics without sensitive collection. | G01, G04, G08, G09 |
| R08 | Refreshed vendor catalog | external | April catalog pinned; May–November change register; public revision checked November 29 | Obtain newer complete sanitized vendor collection when published, diff and qualify candidates in tenant. | G04 |
| R09 | Expanded collection acceptance | partial | Real saved Deep report reconciled (#834); 7,137 expected views, 2,145 counted, 4,782 unqualified empty, 208 parsed uncounted, 2 partial | Fresh expanded tenant duration/rate/completeness and envelope, identity, reference and applicability qualification. | G01, G03, G04 |
| R10 | Additional executable operations | partial | Private original-state review baseline (#852); limited VLAN lab adapter | Implement and independently qualify additional family write/inverse adapters and before/after evidence. | G06, G03 |
| R11 | Fresh execution preflight | delivered | Existing VLAN executable path reconstructs from fresh capture and rejects stale plans; generic read-only preflight (#849, #850) | Qualify real preflight immediately before actual isolated execution; additional executable paths must inherit the gate. | G06 |
| R12 | Approval and write engine | partial | Lab VLAN approval digest, journal, simulated failure handling (#853) | Additional write adapters, least privilege, live idempotence and phased failure qualification. | G06 |
| R13 | Phased execution verification | partial | Lab creates/assignments before removal; exact simulated state and postchange guards (#849, #851, #852) | Verify real target coexistence and every affected device including operational behavior. | G06, G03, G09 |
| R14 | Rollback operations | partial | Limited VLAN inverse engine and simulated source restoration/journal tests (#851, #853) | Prove live inverse operations and restoration for each supported workflow; no guarantee. | G06 |
| R15 | Editing qualification | external | Production editing remains disabled; lab-only VLAN adapter | Mutation contracts, approval and rollback qualification before enabling editing. | G06 |
| R16 | Actual client authorization | partial | Scoped client picker, reported role/VLAN and event observations; optional offline GUI decision correlation (#902–#903) | Authoritative actual authorization and resultant behavior; separate write qualification for bulk administration. | G07, G08, G06 |
| R17 | ACL and policy semantics | partial | Literal predicates, qualified service/group observations and action side-effect disclosure (#839); three sampled policies | Qualify additional criteria, resultant role-specific behavior and live reference/inheritance semantics. | G03, G07 |
| R18 | Authoritative tenant identity | external | Conservative region/Global/common-serial guard is not tenant authority | Central-native authoritative identity contract and live continuity validation; deferred until available. | G02 |
| R19 | Full prospective simulation | partial | Four ancestor levels and exact bounded objective differences (#838, #843, #847); 2/32 matching literal site candidates; Dec 1 repeat: all eight collection memberships unverified | Full module-specific behavior and global optimization comparison beyond bounded literal evidence. | G03 |
| R20 | Policy and NAC criteria | partial | Full literal condition inspection (#840), 11 occurrences in nine sampled contexts | Qualify supported operators, criteria and explicit operational evidence without inferred outcomes. | G07, G08 |
| R22 | Migration mappings and policy enforcement | partial | Read-only migration mappings and exact policy predicate evidence | Additional mappings, actual attachment/enforcement, address-group semantics and authoritative authorization. | G03, G06, G07 |
| R23 | Isolated lab execution | external | Restricted VLAN adapter and simulator tests; owner has no isolated lab | Real isolated execution and rollback qualification before any production changes. | G06 |
| R24 | Live adapter acceptance | partial | Targeted switch/client/migration workflows exercised; incomplete counts and identity remain | Actual tenant response/count acceptance of all added live adapters. | G01, G08, G09 |
| R25 | Rule selection and enforcement | external | Operator-exported GUI decision records identify matched rules; independent supported API evidence remains open | Authoritative rule selection, authorization result and policy attachment/enforcement contract. | G07 |
| R26 | Direct source Library migration | partial | Read-only direct-source readiness; VLAN lab adapter limited to supported cases | Implement and qualify direct source-scope Library and additional family-specific mutation/inverse operations in isolated lab. | G06, G03 |
| R27 | Same-scope coexistence | external | Simulation and guarded recovery tests only | Actual local/shared coexistence and safe migration order in isolated lab. | G06, G03 |
| R28 | NAC decision evidence | external | Generic offline sanitized GUI evidence correlation; configured candidates and unattributed outcomes remain separate | Authoritative Central decision evidence identifying actual matched rule. | G07 |
| R29 | Client detail and individual evidence | partial | Scoped list/event and selected direct detail qualified; keyed preflight five exact bodies matched | Remaining individual fresh observations and authoritative NAC event/rule. | G01, G07, G08 |
| R30 | Local count and operational gaps | partial | Known empty/count and operational response gaps tracked | Independent count/identity acceptance for local empty, LAG and deployment issue responses. | G01, G09 |
| R31 | Lab deployment and rollback | external | VLAN simulations, journal inspection and independent read-only postcheck | Isolated live deployment and restoration evidence. | G06 |

## Residual reference qualification (December 1)

The December 1 same-capture offline validation confirms **14 investigation observations in 10 groups**, a 99.48% reduction from 2,709 (previously 76 observations). Zero Central requests or mutations; capture continuity verified. The original graph and safety checks remain intact. This qualifies the review classification, not actual forwarding, policy enforcement or configuration completeness, and does not close G01, G03 or G07.

| Residual family | Observations | Evidence and next decision |
|---|---:|---|
| Role VLAN names | 6 | Two unmatched names: five nested access VLAN references and one gateway access VLAN reference. Review exact Named VLAN, numeric sibling and monitoring-name candidates without inferring bindings. |
| Policy role | 1 | No matching captured configuration target reported by the residual scan. Inspect exact WLAN role references and applicable gateway scope. Prior keyed response empty; 42 returned Library roles lack total counts. |
| Conditional NAC | 7 | Require actual rule-selection and authorization evidence; configured attributes or candidate rules do not establish enforcement. |

The default AP provisioning profile and compact MSTP range observations are now contextual; actual AP port assignment and forwarding, intended MSTP membership and region consistency remain unverified. Do not repeat unchanged Library/AP probes or perform a new Deep collection solely for these observations. Further collection requires changed authoritative contracts, selectors, scope, configuration or runtime evidence.

## NAC evidence boundary (December 1)

The generic optional offline importer correlates exact policy, rule and role identities from sanitized operator-exported Central GUI decision records. Unattributed successful records remain separate from malformed or unsuccessful records. The tested GUI contract does not establish a supported public API, independent runtime verification, or the configuration active at authentication time. Lack of historical traffic for a particular rule is not a product defect. Do not add tenant-specific expectations or depend on undocumented endpoints in normal collection. The original full-acceptance count is unchanged.

## Owner-directed delivery boundary (December 1)

The owner confirmed no isolated Central lab is available and explicitly deferred G06. The original 162-milestone denominator remains unchanged:

| Acceptance disposition | Count |
|---|---:|
| Fully accepted | 132 |
| Deferred full acceptance due to lab dependency | 13 |
| Non-lab outstanding acceptance | 17 |
| Original total | 162 |

The active non-lab scope is 149 original milestones (132 accepted, 17 open). The maximum possible full acceptance without an isolated lab is 149/162, conditional on resolving all other gates. Do not equate this ceiling with delivery. The 13 deferred milestones retain their original acceptance criteria; read-only implementation portions can still advance. No recurring lab requests, production mutations, or speculative executable adapters.

### Non-lab contract investigation

- G02: owner confirmed the toolbox is strictly Aruba Central-only. Do not request GreenLake workspace credentials or integrate workspace/service-manager endpoints. R02 membership and authority work continues against Central. R05 retains conservative continuity checks and scope/assignment completeness limits. R18 remains blocked until Central documents an authoritative identity source. The rejected external integration path is not a deliverable and does not change original acceptance counts.
- G01: [system-info collection](https://developer.arubanetworks.com/new-central-config/reference/readsysteminfo) and [keyed profile](https://developer.arubanetworks.com/new-central-config/reference/readsysteminfoprofilebyid) document named profiles and offset pagination. No singleton exception or success from the observed failed continuation can be inferred. LIBRARY query parameters other than detailed are documented as ignored; do not repeat uncounted Library offset probes.
- G09: [active-issue](https://developer.arubanetworks.com/new-central-config/reference/getactiveissues) documents a required serial query for device-scoped retrieval. Preserve request association without upgrading absent returned identity or completeness evidence.

These are source-backed qualification directions, not live acceptance or new adapters.

## Live site-assignment qualification (December 1)

December 1 live site-assignment qualification (#920): 61 counted inventory records, 61 assigned and zero unassigned; exact observed site match for all 61; zero overlap, missing/extra records or partition metadata conflicts; before/after inventory identity and site fields stable, 61 common saved serials; 8 logical GETs, zero mutations. Tested assigned population and empty unassigned partition reconcile. No nonempty unassigned population was observed.

This qualifies the observed site-assignment contract, not every possible tenant population, group/collection parentage, configuration authority, authoritative tenant identity or inheritance. Retain the original R02 and R05 acceptance requirements; no new milestone is closed. No unchanged probe repeat is required.

## Combined live membership qualification (December 1)

December 1 combined live qualification (#922): 61/61 unique devices, four of four device groups independently reconciled against counted filtered inventory, all 61 devices assigned to an observed group, zero overlaps, stable inventory and shared scope fields, 61 common saved serials. One site with explicit null parent and zero enumerated site collections. Provisioned filter returned all 61 devices; not-provisioned filter returned zero, matching captured literal values. Device function, type, model and firmware fields present for all 61. Saved exact inventory/scope identities 61/61. Sixteen logical GETs, zero mutations. #923 adds offline exact device-type/function comparison with captured persona mappings; the submitted report predates that merge and contains no mapping result.

The supported observed membership retrieval and reconciliation work is delivered. R02 remains open against the original full acceptance criteria. Report unknown or unsupported authority/applicability rather than extending beyond Central. No new milestone accepted or unchanged live probe required.

## Consolidated offline qualification (December 1)

December 1 consolidated offline qualification after #933: same capture verified, zero Central requests or mutations; all 7,137 named-adapter candidate classifications unchanged (2,083 counted positive, 62 counted empty, 4,782 unqualified empty, 208 parsed uncounted, two partial). All 85 Library collections still uncounted. All 61 inventory/scope identities match, with literal device fields and provisioning Yes for 61; four group counts and one site count match (four device groups, one site). Collection parent is explicitly null for all 61 devices; positive parentage remains unobserved. Scoped persona mapping: two documented alias matches with agreeing individual bodies, two collection-only documented alias matches, 57 exact device-type identities not observed. These results do not prove exclusive configuration authority or hardware/firmware support.

The prospective sample remains 32 alternatives (two matching literal candidates). Missing policy type and port operator are not established defaults by the [policy contract](https://developer.arubanetworks.com/new-central-config/reference/replacepoliciespolicybyid) or [service contract](https://developer.arubanetworks.com/new-central-config/reference/createnetservicesnetservicebyid). Do not reinterpret conditional previews as enforcement. The aggregate engineering reference counters and the separate residual-investigation classification measure different things.

The [documented individual persona mapping endpoint](https://developer.arubanetworks.com/new-central-config/reference/readdevicepersonamappingdevicetypelistbyid) accepts a device-type identifier. Target only previously unobserved exact inventory device-type keys, once per type/function group, and preserve the sampled context. Do not query all 57 APs or invent AP type aliases. Use `python -m aruba_central.live_collection_probe --directory <private-workspace> --platform-mapping --output <new-json-file>`. The existing site/group partition tests need not be repeated.

HPE's [AP onboarding guide](https://developer.arubanetworks.com/new-central/docs/onboarding) identifies device-type/persona options, but does not establish a captured device's model/firmware-specific configuration authority. The [AP monitoring streaming schema](https://developer.arubanetworks.com/new-central/docs/streaming-api-event-ap-monitoring) explicitly includes tenant ID and device serial; [webhook alerts](https://developer.arubanetworks.com/new-central/docs/alert-with-webhooks) also document tenant ID. These are potential device/event identity sources, not proof of binding the current REST configuration capture to the same tenant. The existing switch stream entitlement denial remains valid. Do not configure webhooks, retry denied subscriptions, or require external credentials to bypass R18. No new milestone is accepted.

## Remaining actionable Central contracts (December 1)

Use one bounded `python -m aruba_central.live_collection_probe --directory <private-workspace> --remaining-contracts --output <new-json-file>` run for the exact unresolved device-type keys and new LAG filter evidence. Scope discovery is shared. Each switch function samples one stable device, preferring a device with captured port-channel definitions. The documented [interface filter](https://developer.arubanetworks.com/new-central/reference/listinterfacesv1) supports exact `lag eq` comparisons. Only matching literal labels from the counted unfiltered interface population and the observed LAG summary are used. The result distinguishes counted member reconciliation from complete LAG enumeration, response identity, deployment and forwarding. No repeated active-issue GETs or denied streams.

G01 remains dependent on missing collection count contracts; G03 on authoritative source intent and applicability; G04 on a complete newer vendor export (public workspace pages do not establish export completeness); G05 on operational VLAN-specific evidence (the [MGMD configuration API](https://developer.arubanetworks.com/new-central-config/reference/readmgmdglobal) describes configured settings, not live snooping); G06 remains owner-deferred; G07 needs supported actual NAC decision evidence; G08 is already qualified. G02 and G09 have bounded new selectors above. No gate or original milestone is automatically accepted.

## Targeted Central contract result (December 1)

The combined #935 report used nine logical GETs with zero mutations and no budget exhaustion. One AP type/function group covered 57 devices; the selected device identity was stable, but both exact keyed requests returned HTTP 400. Do not repeat unchanged AP selectors. The switch returned one LAG row without a total, and the interface baseline stopped on a count conflict before any LAG filter.

The [published MRT example](https://www.postman.com/hpe-aruba-networking/new-hpe-aruba-networking-central/documentation/ptcll5k/mrt-apis?entity=request-32717089-04e024d4-0e3c-489b-910a-f53bfac510d6) documents a string response offset and LAG ports/count fields. Only canonical decimal offsets matching the requested offset are accepted. A valid explicit count-matched LAG port set can be corroborated through the documented interface filter even if the unfiltered baseline is unqualified. This does not establish full interface or LAG enumeration, forwarding or exclusive configuration authority. Anonymous page diagnostics retain structural count and offset evidence, never serials or names. A bounded new `--lag-contract` mode skips the already rejected AP requests. No milestone closure follows until actual qualification.

## Latest switch evidence and remaining boundaries (December 1)

The follow-up after #936 isolated the failure: the unfiltered first page returned 52 rows, with count and total both 52 and all 52 row serials equal to the selected device. The LAG-filtered first page returned three rows with count and total both three and all three row serials equal to the selected device. The single observed LAG has a three-port list and matching count. Both responses failed only the response-offset check. Their private raw offset values and port identities were not exported; exact membership-set agreement is not established by matching cardinalities alone. Eight logical GETs, zero mutations.

The [documented interface request](https://developer.arubanetworks.com/new-central/reference/listinterfacesv1) specifies a numeric request offset. The [published response example](https://www.postman.com/hpe-aruba-networking/new-hpe-aruba-networking-central/documentation/ptcll5k/mrt-apis?entity=request-32717089-04e024d4-0e3c-489b-910a-f53bfac510d6) uses a string response offset without defining echo semantics. Preserve exact positive single-page observations with matching count, total and explicit row device identity even when a nonnumeric/null response offset is unqualified. Do not continue pagination, promote absence or assert completeness from this exception. Explicit numeric conflicts and contradictory counts still reject the page. Three-way literal port-set agreement remains a separate positive observation, not verified forwarding or complete LAG enumeration.

HPE's [Monitoring Central NAC documentation](https://arubanetworking.hpe.com/techdocs/CNX-CNXOP-NewHelp/HPE%20Aruba%20Networking%20Central/GUID-06779D8B-4A4A-4E1C-A623-79D38319CF1D.html) explicitly documents Matching Policy, Matching Rule and Assigned Role in the Authorization card. This corroborates the meaning of direct operator-reported observations, not the undocumented GUI transport, the currently deployed policy, or an independently acquired supported Central API decision. The optional local importer is not a GUI integration dependency.

The original 132/162 acceptance count is unchanged. The non-lab denominator remains 149. The complete requirements for collection counts, tenant/authority identity, module semantics, refreshed catalog, operational snooping, NAC decisions and operational completeness cannot be satisfied by repeating previously rejected reads or by inventing missing defaults. No original milestone is reclassified as accepted or newly deferred.

## Closure order

1. G10 / R21 accepted on December 1. The owner explicitly approved readability, usefulness and correctness of the revised engineering HTML reports and Excel workbooks after technical reconciliation. No repeat is required.
2. For G01/G02/G03/G07/G09, start with changed or previously unqualified authoritative contracts, not feature expansion or repeated unchanged probes. Use bounded read-only requests only when a specific gap can be resolved.
3. G08 is accepted for the tested direct-detail contract. G04/G05 remain externally blocked; G06 is owner-deferred until an isolated lab becomes available. Do not run repetitive checks or implement broader executable operations against production to bypass these gates.

Whenever an original item is accepted, update its original checkbox and the register together in one PR. Preserve other linked gates until their independent acceptance criteria are met. Never change the denominator to make progress appear larger.
