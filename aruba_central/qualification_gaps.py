"""Persistent Central-only qualification backlog, not live support assertions.

Each entry records a known source limitation and the evidence required before
promoting values. New observations must be qualified by the relevant adapter;
this register does not modify collection or authorize mutations.
"""
GAPS = (
    ("vlan_igmp", "layer2-vlan", "IGMP snooping", "access_blocked",
     "2026-11-30: VLAN stream HTTP 403; Foundation 6100 observed",
     "Entitlement change and exact tenant/device/VLAN event with explicit boolean"),
    ("vlan_mld", "layer2-vlan", "MLD snooping", "contract_unavailable",
     "Documented VLAN stream has no MLD boolean",
     "Documented Central source and exact VLAN identity with explicit field"),
    ("server_group_count", "server-groups", "servers-count", "source_disagreement",
     "Captured individual response omits field present in collection",
     "Explicit field and cardinality semantics; retain collection and individual separately"),
    ("system_info_pages", "system-info", "Device-local collection completeness", "partial_response",
     "2026-11-30: two parsed initial responses; pagination returned HTTP 400",
     "Qualified continuation or authoritative complete singleton/collection contract"),
    ("firmware_policy", "device-firmware", "ISSU and site distribution", "unqualified_empty",
     "2026-11-30: nine sampled responses empty",
     "Exact supported selector and literal settings in qualified response"),
    ("library_counts", "Library", "Authoritative collection counts", "count_unavailable",
     "2026-11-30: 85 captured Library responses without total/count/ANY/SHARED metadata",
     "Documented count or complete qualified enumeration contract"),
    ("collection_parent", "site-collections", "Site collection membership", "parent_unqualified",
     "2026-12-01: counted collection inventory empty; one site has explicit null parent; positive parentage unobserved",
     "Authoritative parent/absence semantics and exact scope identity"),
    ("group_hierarchy", "device-groups", "Hierarchy parentage", "request_rejected",
     "2026-12-01: all four device groups independently reconciled via counted inventory filters; hierarchy reads previously rejected",
     "Documented accepted selector and qualified parent relationships"),
    ("authority", "inventory", "New versus Classic configuration authority", "contract_unqualified",
     "2026-12-01: 61/61 provisioned; counted Yes/No filters reconcile; provisioning does not establish exclusive configuration authority",
     "Documented authoritative field matched to device identity"),
    ("tenant_identity", "inventory", "Authoritative tenant identity", "contract_unqualified",
     "Region, Global ID and overlapping serials are continuity guards only",
     "Documented Aruba Central-native tenant ID bound to authenticated read context; no external workspace integration"),
    ("nac_rule_selection", "authz-policies", "Actual rule selection and authorization outcome", "contract_unqualified",
     "Optional operator-exported GUI records correlate exact matched-rule identities; supported API contract unqualified",
     "Supported Central decision contract and independently qualified rule/client context"),
)


def unavailable_evidence_register():
    """Return only project-maintained public/aggregate evidence, no tenant data."""
    return {"entries": [
        {"id": key, "module": module, "field": field, "state": state,
         "basis": basis, "qualification_required": gate}
        for key, module, field, state, basis, gate in GAPS],
        "exhaustive": False, "safe_to_apply": False}
