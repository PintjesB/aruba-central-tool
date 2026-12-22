"""Recipient evidence for non-executable consolidation worklists."""
from .consolidation import placement_index, review_scope_ids, scope_selector_key


def source_recipient_index(entry):
    return placement_index(entry["scopes"])


def source_recipient_evidence(entry, sources, *, index=None):
    members, scopes, names, recipients = source_recipient_index(entry) if index is None else index
    known, unknown = set(), set()
    for source in sources:
        sid = source.get("scope")
        if scope_selector_key(sid) is None or scopes.get(sid, {}).get("kind") != source.get("kind") or sid not in recipients:
            unknown.update(members)
            continue
        source_known, source_unknown = recipients[sid]
        known.update(source_known)
        unknown.update(source_unknown)

    def describe(ids):
        return [{"scope": sid, "name": names[sid]} for sid in review_scope_ids(ids)]
    # Unknown membership of one source must not disappear just because another
    # selected source already identifies the same device.
    return {"known": describe(known), "unknown": describe(unknown)}
