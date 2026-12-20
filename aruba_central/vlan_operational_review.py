"""Read-only correlation of captured VLAN configuration and monitoring evidence."""
from .central_tool import PERSONAS, configuration_operational_vlan, parse_reference_ids


def vlan_operational_review(bundle, persona, sid, identity, *, lookup=None):
    if persona not in PERSONAS or parse_reference_ids(identity) != {identity}:
        return {"status": "not_applicable_or_identity_unqualified", "port_state": "unavailable",
                "usage_verified": False}
    evidence = (configuration_operational_vlan(bundle, persona, sid, identity)
                if lookup is None else lookup(identity))
    fields = evidence.get("fields", {})
    tagged, untagged = fields.get("taggedPorts"), fields.get("untaggedPorts")
    if evidence["status"] != "observed":
        port_state = "unavailable"
    elif any(isinstance(v, list) and v for v in (tagged, untagged)):
        port_state = "reported_port_membership"
    elif isinstance(tagged, list) and isinstance(untagged, list) and not tagged and not untagged:
        port_state = "both_port_lists_reported_empty"
    else:
        port_state = "port_membership_unqualified"
    return {"status": evidence["status"], "port_state": port_state,
            "captured_at": evidence.get("captured_at"),
            "may_be_truncated": evidence.get("may_be_truncated", False),
            "usage_verified": False}


def assignment_operational_attention(recipient):
    operational = recipient.get("operational_vlan", {})
    return (recipient.get("status") in ("matching_shared", "matching_source_unverified", "different_body")
            and operational.get("status") == "not_observed"
            and not operational.get("may_be_truncated"))


def apparent_unused_review(record):
    """Candidate for engineering review only, not proof of unused configuration."""
    operational = record.get("operational_vlan", {})
    return (operational.get("status") == "observed"
            and operational.get("port_state") == "both_port_lists_reported_empty"
            and not operational.get("may_be_truncated")
            and record.get("observed_effective_reference_count") == 0
            and record.get("svi_protected") is False)
