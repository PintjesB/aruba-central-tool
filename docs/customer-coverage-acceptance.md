# Customer coverage report acceptance (2026-11-30)

Basis: anonymous operator diagnostic against the saved real customer refresh,
plus the subsequent operator's aggregate offline checks. The original matrix
reported 7,138 candidates, including one device-only Library false expectation.
The initial report classified two partial pagination failures as rejected reads.
Both defects have been corrected in main (#818, #820).
The original anonymous JSON was independently reopened during this sprint:
all 954 rows have unique function/module/scope-kind/view keys, nonnegative
integer counters and per-row outcome totals equal to expected views. The two
misclassified views are ACCESS_SWITCH device-local system-info; the single
missing view is Ethernet Library. Count-confirmed splits into 2,083 positive
and 62 empty views. No raw customer configuration or private selector is retained.

| Corrected historical accounting | Views |
|---|---:|
| Count confirmed | 2,145 |
| Parsed, count unverified | 208 |
| Empty, unqualified | 4,782 |
| Partial pagination | 2 |
| Total expected | 7,137 |

The outcomes reconcile exactly (2,145 + 208 + 4,782 + 2 = 7,137).
This is a reconciliation of the recorded historic report and the identified
corrections, not a fresh run of the revised collector or a completeness claim.

Priorities informed by the actual report:
1. Preserve the two positive system-info initial responses; investigate pagination
   only if a new accepted continuation contract is available.
2. Keep 85 Library captures with no count metadata and 4,782 unqualified empty
   views explicitly unqualified; do not prune selectors or treat absence as fact.
3. Highest empty counts are alg, logging, object-groups and role-acls (147 each), followed by certificate-rcp, device-certificates, net-groups, snmp, snmp-trap and time-ranges (146 each). These are review priorities, not unsupported-feature determinations. Documented vendor removals remain separate lifecycle dispositions.
4. Preserve explicit null collectionId and 61/61 matched inventory identities;
   qualify authoritative membership and configuration authority independently.
5. The bounded follow-up (14 GETs, no mutations) returned nine empty device-firmware
   responses; retry only with changed selector/contract evidence.

The new offline reviewer can validate row accounting and prioritize remaining
adapter gaps in an already exported anonymous input qualification report:

    python -m aruba_central.customer_coverage_acceptance --report <anonymous-report.json> --output <new-report.json>

The reviewer does not authenticate the capture, prove current state, or qualify
platform support. No new customer refresh is requested just to recheck the same
historical evidence. Full fresh Deep collection acceptance and live source
qualification remain open.
