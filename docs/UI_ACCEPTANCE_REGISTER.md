# UI acceptance register (U10, #216)

Baseline: #985, CI run [46766023963](https://github.com/PintjesB/aruba-central-tool/actions/runs/46766023963), synthetic capture only. Reviewed all 58 default mobile screenshots and all 15 populated mobile screenshots. The existing CI renders each at 1440 × 900 light/dark and 390 × 844 light. This is a first-screen review, not operator sign-off or complete interactive acceptance. No tenant capture was used.

## Current release policy

Normal GitHub qualification remains required for changes. The standalone manual Windows checklist (display scaling, native print preview and screen-reader testing) is optional, not a release gate. Record any such checks actually run and treat the rest as **Not exercised**, not passed. This does not close the remaining product acceptance in [#216](https://github.com/PintjesB/aruba-central-tool/issues/216) or establish full accessibility, live coverage, feature-release approval, or deployment.

## Rules

- One task title and one purpose per view. No repeated intro, worklist heading, generic navigation, unrelated saved filters or separate filter/control layers before results.
- A populated worklist should expose useful findings within the first viewport. Measure first **data row**, not just the table heading. A setup-only view instead needs the required selection and primary action accessible immediately.
- No sticky action column obscuring other fields. Ordinary record worklists should reflow on mobile; genuine comparison matrices may scroll if labeled, usable and justified. Do not remove material evidence to achieve a visual target.
- Keep shared spacing, readable labels, useful touch targets and enough width for inputs. Avoid repeated labels and zero-value filler; show material unknowns/conflicts.
- Retain exact snapshot-bound drilldowns, searches, filters, exports and review-only safety. Do not weaken existing regression checks.
- Track every default route and populated state below until rendered re-review. A passing layout smoke test is not visual acceptance.

## Default entry points

First-table Y is the old metric in CSS pixels at 390 × 844; “—” means no visible table in the default state (not necessarily no content). **14/58** have a first table below the viewport. The new audit additionally measures first data row, primary setup action, visible forms and clipping inside scroll containers. All items are open for re-review unless explicitly accepted by the owner.

| Entry point | Table Y | Required follow-up |
|---|---:|---|
| Overview | — | Shorten repeated metrics; make task launcher primary. |
| Find devices and profiles | — | Remove unrelated Saved filters; put search and action first. |
| Inventory | 711 | Flatten heading/summary/filter layers; reflow rows. |
| Configuration | 686 | Move cross-tool navigation behind results; full-width search and reflow. |
| Library | 456 | Separate collection browsing from related tasks; compact row states. |
| Compare | — | Setup is reasonable; separate multi-scope task and submitted results. |
| Configuration sources | — | Keep one selection action; review populated source chain. |
| Device overrides | 978 | Collapse independent advanced filters; results first; reflow rows. |
| Engineering | 1215 | One selected task, not two navigation walls. |
| NAC identities | 537 | Task separation accepted direction; reflow registration and policy rows. |
| Dependency impact | — | Preserve focused setup; review populated results. |
| Consolidation | 558 | Remove repeated worklist heading and local Saved filters; reflow custom table. |
| Library assignments | 861 | Compact primary filters; move secondary planning links and summaries. |
| Remediation verification | — | Separate imported-plan verification from prior-candidate discovery. |
| Configuration assessment | 291 | #985 single-layer baseline; reduce repeated mobile field labels. |
| Standards compliance | — | Separate saved standard, baseline selection and review tasks. |
| Configuration drift | — | Empty snapshot state; review actual two-capture results. |
| Compliance trends | — | Focused setup; verify populated result. |
| Coverage | 1149 | Keep warning; reduce cards and gap navigation before actionable worklist. |
| Saved filters | — | Empty state; verify populated management and use. |
| Switch security | — | Remove unrelated header controls; review populated security findings. |
| Wireless access | 1061 | Separate fleet device review from profile comparison; concise summary. |
| Routing configuration | 1335 | #986 pending task separation; then remeasure. |
| Device groups | 1202 | Separate membership review and rename/move planning; reduce metrics. |
| Scope membership | 1210 | Remove redundant headers; show findings before summary breakdown. |
| Multi-scope comparison | — | Required setup; simplify optional selectors; review populated matrix. |
| Repeated port settings | — | Remove shared Engineering navigation wall; populated mapping needed. |
| Duplicate shared profiles | — | Remove shared Engineering navigation wall; populated duplicates needed. |
| Unresolved references | 1215 | Remove shared Engineering navigation wall; single compact filter form. |
| Service overlap | — | Do not render multiple zero-value summary cards for empty dataset. |
| Multi-profile placement | — | Selection-only flow; maintain one action and clear picker spacing. |
| Configuration field search | — | Focused setup; remove unrelated saved filters and return controls. |
| Individual profile evidence | — | Empty capture: remove four zero-value cards; review populated conflicts. |
| Guided practical review | — | Separate prepare command from saved-result inspection. |
| Combined consolidation scenario | 1035 | Separate objective selection and result review; advanced limits optional. |
| Engineering projects | — | Separate create/import from saved-project browsing. |
| Audit rule collections | — | Separate saved collection, import/editor and evaluation. |
| Prospective inheritance review | — | Required context; remove redundant refresh action where possible. |
| Role ACL destination analyzer | — | One context selection and review action; verify populated result. |
| Configuration topology | 1587 | Reduce summary layer; prioritize scope relationship task, not just table Y. |
| Library assignment matrix | 972 | Separate setup/review; preserve matrix accessibility and cohort uncertainty. |
| Configuration placement optimizer | 829 | Compact summary and one results task. |
| Custom configuration audit | — | Focused setup; use concise labels and human-readable functions. |
| Policy flow analyzer | — | One context selection and review action; populated evidence review. |
| VLAN lifecycle review | — | Focused setup; populated lifecycle needs mobile row layout. |
| Port profile designer | — | Separate port search from selection; populated review needs row layout. |
| Profile history timeline | — | Focused setup; populated timeline review needed. |
| Network architecture documentation | 768 | Report-specific layout; group report exports, avoid redundant navigation. |
| Network group definitions | — | Empty dataset: no zero-card wall; separate union/exclusion evidence. |
| Scope precedence review | — | Remove shared Engineering navigation wall; populated precedence needed. |
| Policy variants | 777 | Remove shared Engineering navigation wall; reflow comparison findings. |
| Policy rule review | — | Remove shared Engineering navigation wall; compact policy filters/help. |
| Observed references | 1058 | Remove shared Engineering navigation wall; reflow reference rows. |
| Single-profile placement | — | Selection/review separation already implemented; reduce setup headings. |
| Profile identity review | — | Empty capture: concise empty state, no zero-card wall. |
| Scope health | 961 | Filters and findings first; move detailed counts behind evidence. |
| Optimization workload history | — | Focused setup; verify two-capture result. |
| Customer assessment report | — | Report-specific presentation, not an engineering worklist; preserve print/Excel. |

## Populated states in baseline

| State | Mobile finding |
|---|---|
| assessment | First worklist visible; repeated field labels can still be reduced. |
| assignment-matrix | Filter and metric layers push matrix down. |
| assignment-preview | One task and export; table still requires scrolling. |
| comparison | Result delayed by setup form, secondary links and summary cards. |
| consolidation | Sticky action clips the middle fields. |
| coverage-search | Requested result is below warning, metric and gap layers. |
| device-investigation | Command preparation competes with other investigation tasks and saved-result inspection. |
| device-review | Metrics and action links precede the module findings. |
| library-visibility | Multiple actions/controls before actual profiles; table clips columns. |
| nac-policies | Clean task layout; narrow row still clips values. |
| port-profile-review | Distinct result; review tables need responsive records. |
| port-template-review | Distinct result; review tables need responsive records. |
| vlan-identity-review | Compact summary; table clips review state. |
| vlan-lifecycle | Repeated controls/summary and clipped worklist columns. |
| wireless-profile | Selected profile comparison should not be preceded by fleet device worklist. |

## Next implementation order

1. Shared mobile worklist reflow and toolbar sizing; audit every remaining custom table and matrix separately.
2. Remove Engineering's repeated navigation across all seven workflow entry points (including its default route).
3. Prioritize the delayed result worklists, including routing/wireless, membership/groups, coverage and assignments.
4. Address remaining setup/result task separation and report-specific controls.
5. Repeat the full synthetic rendered audit and compare per-state metrics/screenshots; obtain owner acceptance. Keep #216 open.


## Integrated delivery evidence (2026-12-02, #1022)

Main `c23bf85eeca42dce746f025d3aeb1cb258c1c08c` was verified to have the identical Git tree `2c345535911e6ca46f225b8553b8d15041c639d7` as qualified head `0451cb19035b60b15aaeb9a85e9fb67205799775`. Source PRs #1017–#1021 were consolidated and closed, with all changes present in main.

| Evidence | Result |
|---|---|
| [Unit and Windows](https://github.com/PintjesB/aruba-central-tool/actions/runs/46974716955) | 1,311 tests, OK; launcher passed. |
| [Firefox and WebKit](https://github.com/PintjesB/aruba-central-tool/actions/runs/46974716951) | 438 measurements per engine. |
| Chromium rendered states (unit artifact) | 219 measurements. |
| [Rendered accessibility](https://github.com/PintjesB/aruba-central-tool/actions/runs/46974717029) | 332/332 scans, 0 violations/errors; 60 contrast targets independently qualified, including 16 native textareas. |
| Large worklists | 140 comparisons, 70 filtered consolidation recommendations, 144 exact references, 120 additional failed device reads; selection, paging, exports, stale evidence and snapshot immutability tests passed. |

Across 1,095 measurements of the 58 default and 15 populated states, no worklist horizontal-scroll, clipped-sticky-action, first-result-below-fold or setup-action-below-fold flags. This includes 320/390/768/1440 widths in Firefox/WebKit and 390/1440 in Chromium, not every possible viewport/theme combination. Eight distinct multi-form review flags (120 measurements) were inspected: the independent task selectors/filters are intentional. The final artifacts expose additional **element overflow candidates**, not page overflow: WebKit 47, Firefox 1 (primarily native selects after resize; scope-health paragraph and customer KPI label). These remain follow-up qualification targets, distinct from the passed worklist metrics.

Synthetic browser driver timings: filter 70 recommendations 19–24 ms, next page 53–61 ms, select all 26–40 ms, CSV 27–33 ms; reference next server batch 76–135 ms and inspector 38–70 ms. Local HTTP and driver overhead included, not production timings.

Integrated automated evidence is not independent operator acceptance. B7 and U11.5/U11.6 remain open for remaining visual dispositions, real Windows/assistive-technology/zoom/print review, independent engineering task testing and owner acceptance. Earlier implementation gates are recorded in #216/#990; no claim of complete WCAG compliance or live tenant validation. No new Central requests required.


## Responsive follow-up (#1023)

Merged main `262ffa78ca6db2f6babde686cc970ed0afec9c66` has the same tree `90dea0b10a5ab1ea8b7eba9b0e20b474b33a363e` as qualified head `8c86fb072b0cb813f9e1e3dc1f1792f5ecef0be1`. All 5 jobs passed; [1,312 tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/46979862449), [1,095 viewport measurements](https://github.com/PintjesB/aruba-central-tool/actions/runs/46979862309) across all 73 states (including Chromium unit artifacts), and [332 rendered accessibility checks](https://github.com/PintjesB/aruba-central-tool/actions/runs/46979862327). Zero detected axe violations/errors or unqualified contrast targets; all four previously qualified worklist/setup flags remain absent.

| Element overflow diagnostic | #1022 | #1023 |
|---|---:|---:|
| Chromium | 0 | 0 |
| Firefox | 1 | 0 |
| WebKit | 47 | 23 |

Actual before/after WebKit images confirm the longer selected labels wrap in Remediation verification, Standards compliance and Switch security. Scope health presents its records earlier; supporting counts remain available. The only 23 remaining raw overflow candidates are native SELECT elements, not ordinary report text or table geometry. Retain the raw metrics: native internal scroll width alone cannot establish visible clipping. Measure the selected label and wrapped text range separately, and inspect remaining native-label candidates.

## Remaining acceptance protocol

- Automated extended matrix: all 58 default and 15 original populated states at 1440 light/dark, 390 light/dark, 320 light/dark, 768 light/dark, 1280 x 720, 1920 x 1080 and 2560 x 1440 in Chromium, Firefox and WebKit. Record the actual completed matrix and findings rather than mark the planned checks as passed. Retain original regression gates and diagnostic candidates.
- Print/handoff: inspect actual synthetic A4 PDF pages for clipping, headings, page breaks, readable counts and evidence limits. Excel/CSV contents must remain exact and offline.
- Optional Windows/Edge and assistive-technology follow-up: use the same synthetic snapshot, keyboard only, Windows display scaling 125%/150%, browser zoom 200% and 400% where applicable; verify focus visibility, dialogs, menu dismissal, selection and native controls. Use NVDA or an available screen reader to verify row/column association, announcements and task completion. Record versions and actual observations. Automated browser emulation is not a substitute.
- Owner/independent engineer: use the actual UI to find a device and captured source, trace an unresolved reference, compare an SSID or policy, review a consolidation group and export the private plan, select ports and review a template, inspect a saved verification result, and prepare the report. Record completion, unnecessary actions, confusion about evidence, and visual feedback. Keep tenant data private and do not initiate a new capture for UI acceptance. Explicitly record pass, defect or not exercised; no invented completion rates.
- Governance: preserve B7/U11 and the Q01–Q16 quality criteria, subject to the current release policy above. The baseline tables remain historical; the integrated section records current automated evidence. Do not equate clean automated tests with full WCAG compliance or owner approval.


## Extended qualification (#1024)

All six CI jobs passed on `2883719ec55c4786e8abd2fe0487e6f6ab639433` (merged as `99a49fd68806c05124ceff6cb3514df68357b0ec`). [1,313 tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/46981409525); [expanded matrix](https://github.com/PintjesB/aruba-central-tool/actions/runs/46981409600) 803 measurements per engine, 2,409 total. 570 wrapped selected labels passed exact text/range inspection; 4,096 native fit estimates and 11 conservative Firefox native-label review candidates (same Library collection selector, "VLANs"). All 37 raw overflow candidates in WebKit were native select metrics, none were nonselect elements. No wrapped mismatch or text overflow. [332 accessibility checks](https://github.com/PintjesB/aruba-central-tool/actions/runs/46981409575), zero detected violations/errors, zero contrast targets without passing evidence.

New short-laptop findings: Library assignments and Scope health at 1280 x 720 require horizontal scrolling and have sticky action clipping in all three engines (six affected measurements). Existing widths remain qualified. Library visibility collection selector has a conservative native width deficit in Firefox. Keep these open until exact follow-up passes; do not treat successful test-only PR as resolution.

Full-page review of actual synthetic 4-page A4 print artifact (unit artifact 15660423865) found no text clipping, but unnecessary zero-count cards and a split execution section leave the fourth page mostly empty. It is not a tagged accessible PDF. Final visual review also identified duplicated Configuration result count, narrow Library collection status wrapping, and all optional multi-scope selectors displayed initially. Follow-up fixes address these together while preserving selectors, evidence, exports and exact counts. Raw JSON rule collection editing still needs the structured task design from Q06; no closure claim. Manual/owner acceptance remains outstanding.


## Task layout qualification (#1025)

Main `0b14ac46fed84aa952901a748ed10a020ecdd066` tree `d4366b181a8eabdc80414c142e865a0e13944391` equals the qualified head `3bfb7bab929556af36a9cc9e3ceb19f371ea5aed`. [1,315 tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/46984458347) and all six jobs passed. The [expanded browser audit](https://github.com/PintjesB/aruba-central-tool/actions/runs/46984458338) gates short-laptop clipping in Library assignments and Scope health; their secondary data remains available and CSV is exact. Customer print reduced to three A4 pages in the inspected earlier production-identical revision; the last page retains unused space. [Rendered accessibility](https://github.com/PintjesB/aruba-central-tool/actions/runs/46984458315) passed. Eleven conservative Firefox native-select fit candidates and manual Windows/operator acceptance remain open.

## Structured rule collection task (U45)

Separate saved-collection browsing, create/import/edit and submitted results. Preserve original rule schema, exact selector semantics, bounded evaluation, same-tenant history, explicit rebind confirmation, local-copy saves and private exports. Typed text/number/boolean/null fields require no JSON knowledge; arrays/objects use an advanced JSON field. Never round numeric thresholds through the JavaScript number representation; retain imported literal values and unchanged strings. Server validates the same document before evaluation or save. Recover invalid bounded drafts in the raw editor without evaluating or saving. Keep raw JSON available, including no-JS fallback, and import existing private result wrappers without importing their report data. Add the editor to the rendered matrix and qualify interactive import/edit/evaluate/export/save/recovery in all three engines. No live requests; manual/owner acceptance remains open.


### U45 delivered (#1026)

Merged main `9cd4e7a8f1f2060989c7cd71e2789dc1f3040941` tree `358aa883ff2b57b3992735f2f3f47b21f91c22bb` equals qualified head `7464509c6901eae41265e2ca6a81b04039b37fa7`. [1,317 tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/47075131097); [2,442 cross-engine viewport measurements](https://github.com/PintjesB/aruba-central-tool/actions/runs/47075131105), 74 states; [336/336 rendered accessibility checks](https://github.com/PintjesB/aruba-central-tool/actions/runs/47075131100), zero violations/errors, 56 contrast targets qualified (44 regular, 12 native textarea). Exact numeric import/save and four-rule POST rebind passed, including original definition/capture immutability. Multi-rule rebind uses the existing origin/CSRF-protected POST endpoint with an exact schema-derived field set, not the small generic GET field budget.

Artifact review found no worklist horizontal-scroll, sticky clipping, below-fold results or wrapped-value defects. Fifteen setup-action-below-fold diagnostics all concern the new editor (five viewport/theme combinations per engine); the single remaining conservative Firefox native-label candidate repeats across 11 widths (Library collection selector, 80px control/36px estimated content versus 39.8px label). Follow-up consolidates editor actions near the task start, moves advanced JSON/import controls behind one disclosure, preserves one action set and wraps long native selections including dynamic added rules. Explicit regression gates for both residual diagnostics. Manual accessibility and independent operator acceptance remain open.


### U46 delivered (#1027)

All six jobs passed on `4028aa5429ca0f8a92f31f2f111a565856a373f0` (merged as `7b14d83f9edf5ee5fc01877cb0821edb87a580b9`, tree `0bb2a74f2d728d47f161d45897f84ff614cd7375`). [1,317 regression tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/47076206941); [2,442 cross-engine viewport measurements](https://github.com/PintjesB/aruba-central-tool/actions/runs/47076206797), zero worklist clipping, below-fold setup/result, wrapped-value or native label fit warnings. 570 wrapped labels and 4,173 native fit estimates; eight previously reviewed independent-form states remain intentional diagnostics. [336/336 rendered accessibility checks](https://github.com/PintjesB/aruba-central-tool/actions/runs/47076210845), zero violations/errors, 56 contrast targets qualified incl. 12 native textareas. [Post-merge CI](https://github.com/PintjesB/aruba-central-tool/actions/runs/47076996972) passed. This does not establish full WCAG compliance or owner acceptance.

### U47 follow-up

Custom configuration audit: typed scalar entry and advanced JSON; preserve the exact original evaluator, GET query contract, no-JS JSON input and reusable local-save workflow. Results first, separate prefilled Change rule task (no stale edited criteria beside old results). Dependent service/group scope selectors use exact captured IDs. Empty definition collections distinguish count-confirmed capture, unverified count, and unavailable collection evidence; retain coverage link, nonempty definition data and unqualified relationships. Individual evidence and profile identities distinguish no observations/groups from no filtered matches; do not infer absence, agreement or complete identity coverage. New cross-browser interactive tests and result state qualification required before acceptance.


### U47 delivered (#1028)

All six jobs passed on `c0ccf90cf8c9af849e4759f70ad672c38c1e78e5`, merged as `8b6a5acd79f02eb237f6a6c2c804713e34228813` with identical tree `8dcd8027b90842035f4a7548ce7bff76c3b59f66`. [1,321 tests](https://github.com/PintjesB/aruba-central-tool/actions/runs/47083907283); [2,475 viewport measurements](https://github.com/PintjesB/aruba-central-tool/actions/runs/47083907403) across 75 states, zero layout/setup/result/selected-value fit defects, 264 intentional independent-form diagnostics across eight states. [340/340 accessibility scans](https://github.com/PintjesB/aruba-central-tool/actions/runs/47083907264), zero violations/errors, 56 contrast targets qualified incl. 12 native textareas. Typed custom audit and all empty-state cases qualified across browsers. U48 adds explicit evaluated expected value and in-memory unsaved draft replacement/navigation guard, with no draft persistence, unchanged CSRF/validation and no Central requests. Manual actual browser leave prompt and owner acceptance remain separate.


### U50 historical and shared populated-state qualification

Configuration drift, standards (new/saved), compliance trends, profile timeline and workload history use collapsed prefilled change-selection controls after evaluation. Historical results preserve all counts, exact private evidence, explicit same-tenant confirmation and original export semantics. Profile timeline uses the existing modal evidence inspector, with no-JS disclosure fallback. Workload transitions keep separately sized prior/current evidence links; no sticky action overlays. Separate timestamped synthetic captures and a frozen standard cover six submitted historical states. The three-engine responsive and rendered accessibility audits now share the same 27 populated task scenarios, in addition to the 58 default routes and six historical cases. Actual completion and defects must be recorded from the final integrated CI, not inferred from planned matrix size.

Manual operator review can use a fresh, synthetic-only fixture workspace: see [UI_OPERATOR_ACCEPTANCE.md](UI_OPERATOR_ACCEPTANCE.md). Do not test with customer data or initiate a new live collection. Product acceptance remains tracked in #216. Windows scaling and screen-reader behavior are unverified unless independently exercised, and do not block release.
