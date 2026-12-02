# UI acceptance register (U10, #216)

Baseline: #985, CI run [46766023963](https://github.com/PintjesB/aruba-central-tool/actions/runs/46766023963), synthetic capture only. Reviewed all 58 default mobile screenshots and all 15 populated mobile screenshots. The existing CI renders each at 1440 × 900 light/dark and 390 × 844 light. This is a first-screen review, not operator sign-off or complete interactive acceptance. No tenant capture was used.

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
