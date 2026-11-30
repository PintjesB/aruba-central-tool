# Qualification gates for collection optimization

## Supplemental applicability

Vendor feature documentation is not an exclusion contract for committed or effective GET responses. AP-only feature descriptions for IDS, time ranges and AirGroup are recorded in the anonymous applicability report; actual device inventory is distinguished from the requested device-function filter. A positive response on an otherwise unsupported platform remains captured. No Deep scope is removed by this analysis. Only an explicit API-level exclusion contract, validated against complete selector-level evidence, can justify pruning.

## Incremental collection

The documented Audit Trail WebSocket endpoint is a potential future change signal:
- https://developer.arubanetworks.com/new-central/docs/streaming-api-event-audit-trail
- https://developer.arubanetworks.com/new-central/docs/streaming-api-getting-started
- https://developer.arubanetworks.com/new-central/docs/streaming-api-connection-management
- https://developer.arubanetworks.com/new-central/docs/streaming-modes

The stream schema includes scope IDs, changed fields and impact radius, but their live availability and coverage are unqualified. Streaming requires Advanced-tier subscriptions. Mirror mode requires a unique subscriber ID; sharing the default ID can distribute events across connections rather than give every connection every event. The vendor documents a 15-minute reconnect queue for unexpected disconnects; after expiry events are lost.

Before reusing prior configuration, require authoritative event coverage for changes to definitions, assignments, membership, inventory, inherited effective configuration, NAC and other captured resources; live scope/module/identity mapping; dependency invalidation; reconciled replay and gap detection; a qualified initial snapshot and continuous tenant continuity; and evidence from actual changes and deliberately disconnected/reconnected clients. Unknown event, missing fields, expired queue, unavailable subscription, tenant mismatch or incomplete evidence must force a full refresh, never silently reuse stale configuration. Do not assume a quiet stream means no change. Historical REST audit reconciliation alone does not qualify these guarantees.

No persistent listener, dependencies, credentials or incremental collection policy are introduced. The existing fresh Deep capture and explicit checkpoint semantics are unchanged.

## Switch VLAN state streaming (documented alternative, live qualification pending)

HPE now documents New Central switch VLAN state events at `/network-monitoring/v1/switch-events`: https://developer.arubanetworks.com/new-central/docs/sw-monitoring . The event includes an explicit optional IGMP-enabled boolean, tenant ID, switch serial, numeric VLAN ID and composite identity. It does not expose a VLAN MLD boolean. The optional `aruba_central.vlan_stream_evidence` qualification decodes the published CloudEvent and switch wrapper subset, selects a unique saved switch, matches exact positive captured VLAN identities, and reports aggregate recent event presence, explicit true/false, missing fields, deletes and conflicts. The probe uses one bounded subscription with a unique mirror subscriber, not the default shared subscriber. No raw messages or tenant IDs are exported. No-event outcomes are inconclusive; this is not a full initial state feed, verified tenant binding or incremental collection policy. Advanced-tier entitlement and actual availability must be confirmed. On 2026-11-30 the bounded live probe returned HTTP 403 before any event was received (29 selected captured VLAN identities, zero events, zero mutations). The subsequent offline tier inspection identified FOUNDATION_SWITCH_6100 on all four selected switches. This is a captured Foundation subscription observation consistent with the Advanced-tier requirement and denial, not independent proof of the server's precise rejection reason. The inventory parser recognizes this exact identifier; unknown product-specific identifiers remain unclassified. No IGMP value, MLD value, tenant binding or incremental coverage is qualified. Do not retry with unchanged credentials and entitlement. Revisit only when access changes. See https://developer.arubanetworks.com/new-central/docs/streaming-api-events and https://developer.arubanetworks.com/new-central/docs/streaming-modes .

Optional local dependencies: `python -m pip install protobuf websockets==15.0.1`. Run `python -m aruba_central.vlan_stream_evidence --directory <workspace> --output <new-anonymous-report.json>` only if a streaming subscription is available. Choose the captured switch locally. Do not modify VLANs to trigger events in production.


## Laboratory acceptance evidence handoff

The operator confirmed on 2026-11-30 that no isolated lab is available. The isolated VLAN lab adapter remains unqualified for production; defer live execution and rollback testing until a suitable environment exists. Use a dedicated test tenant/site and explicitly authorized test VLAN and devices, never an existing production VLAN. Existing plan, preflight, exact approval, and apply controls remain unchanged. Preserve the private journals locally. After each authorized test scenario, run `python -m aruba_central.vlan_change inspect-journal <private-journal> --live --anonymous --output <new-report.json>`. It reconstructs the journal, reads fresh Central evidence, and distinguishes a verified final state, restored baseline, incomplete evidence, and unresolved transactions. Without --live it provides journal evidence only. No mutations are made by inspection. The anonymous report cannot independently establish physical lab isolation or traffic behavior; those require separate operator confirmation and observations. A simulator result is not live qualification. Do not induce production failures to test rollback.


### Operator-selected migration preflight acceptance (2026-11-30)

The anonymous operator-selected report confirms 32 GET attempts, zero mutations, one family and ten scope pairs. Eight collection comparisons were unchanged; zero drift, baseline individual conflicts, adapter failures or budget exhaustion. Thirteen paired empty objects remain uncounted (six local, six effective, one Library). Five of eight eligible exact keyed profile contexts were read, all five body-equal. No eligible captured assignment identity was available, so zero keyed assignment requests were attempted; saved assignment collection partial, fresh count unconfirmed. This closes explicit read-only selection/preflight and validates the tested keyed profile path. It does not establish assignment completeness, empty collection absence, full family coverage, dependency completeness, behavioral equivalence or migration safety. No repeat of this diagnostic is required.
