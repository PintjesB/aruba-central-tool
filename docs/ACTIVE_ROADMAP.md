# Active product roadmap

Owner-approved scope, 2026-12-01. This is the active delivery and reporting roadmap for the Aruba Central toolbox. The [original roadmap](ROADMAP.md) and [acceptance register](ROADMAP_ACCEPTANCE.md) retain historical engineering evidence and original criteria; they are not the active work queue.

## Definition of done

Deliver a functional, generic toolbox for network engineers using the maximum useful data available through supported Aruba Central sources. A feature is complete for this scope when its supported read-only workflow works, the output is useful and accurate, and relevant failure or incomplete-data states are handled. Unavailable vendor data is outside active acceptance; do not repeatedly probe, request new credentials, or keep such items in routine status reports. Historical limitations remain recorded without representing them as implemented functionality.

- Discover capabilities from the current environment and actual responses. Do not hardcode customer devices, scopes, subscriptions or identities.
- Preserve usable positive observations even when unrelated metadata is unavailable; distinguish unknown, absent, forbidden, partial and failed evidence. Do not turn an unqualified absence into a finding.
- Do not weaken execution, approval, rollback or write safety. The product remains read-only; isolated lab work is outside active scope.
- No SSH, direct device API, additional GreenLake integration or undocumented GUI transport dependency.
- Existing supported workflows must not regress. No new collection solely to reproduce unchanged evidence.

## Active delivery queue

| Priority | Deliverable | Completion evidence |
|---|---|---|
| P0 | Supported offline workflow acceptance (complete) | #943 passed the catalog-wide partial-capture HTTP audit, no transport calls, source snapshot integrity, and complete regression CI (1,264 passed, one skipped). |
| P1 | Task-first toolbox navigation (complete) | #939 merged after catalog coverage, browser interactions and regression CI. |
| P1 | Actionable engineering views | Lead with useful findings, affected devices/scopes and next steps; group duplicate observations, sort by impact and relevance, and make search/filtering consistent. Put evidence and raw details behind drill-down. |
| P1 | Cross-workflow usability acceptance | Exercise representative saved-capture workflows, including inventory, configuration, VLAN/port, policy/client and consolidation reviews. Check task completion, useful sorting, empty/partial states and desktop/mobile layout. Preserve detailed exports and all read-only safeguards. |

Track actual completed deliverables against this queue, not historical external qualification counts. Do not report an item as complete before its functional acceptance is verified. Reopen unavailable capabilities only when genuinely new supported evidence makes them actionable and they provide product value.

## Reporting

Report completed and remaining actionable product work only. Keep the original 162-item acceptance baseline as historical evidence, without inflating its accepted count or using it as the active progress denominator. Establish a fresh active baseline from the supported-workflow review. No routine reporting of archived items.

## Completed presentation rollout and final qualification

The task-first navigation change (#939) and supported offline workflow acceptance (#943) are merged. The presentation rollout includes action-first assessments (#940), grouped wireless/routing variants and focused security findings (#941), actionable policy variants (#942), reference/VLAN reviews (#944), and NAC/port planning (#945). Interactive browser acceptance (#946) verifies actual disclosure, policy inspectors, wireless drill-down, and security filters.

Final qualification runs the complete regression and browser suite against the combined changes. Include the browser-side planning collision check using the same installed Chromium executable as the other browser tests, and exercise sorted NAC registrations through exact snapshot-bound registration and policy links. Completion covers the agreed supported software scope, not every possible production tenant or a subjective operator sign-off. Further interface refinements can be handled as ordinary improvements.

## Supported-workflow acceptance

The active baseline consists of the published primary routes and focused workbenches in `workspace_catalog.py`. Test the complete catalog against synthetic saved configuration with both positive and failed optional observations, without a Central connection. Require HTTP success, private response headers, an unchanged source snapshot and zero calls to the Central transport. The existing full browser audit checks every catalog entry at desktop and mobile widths and in dark mode. Tool-specific regression tests cover selected workflows, identities, filters, comparisons, exports and preview safety. These are software functional checks, not a claim that every possible tenant response has been independently exercised. Usability improvements and cross-workflow presentation acceptance remain separate.
