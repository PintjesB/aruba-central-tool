"""Starting points for tools that need one choice before they can answer.

Every list holds only what the snapshot returned. Nothing here infers that a
device, VLAN or profile missing from a list is absent from the network.
"""
from collections import Counter, defaultdict

from .workspace_ui import e, module_label, start_here, table, tr
from .workspace_views import select, title_profile, url


def natural(value):
    """Sort 2 before 10 while keeping text names alphabetical."""
    text = str(value)
    return (0, int(text), "") if text.isascii() and text.isdecimal() else (1, 0, text.casefold())


def choice_field(key, label, value, choices, *, placeholder="", required=True, by_hand=False):
    """A picker over captured names, or typed input when nothing was captured."""
    if choices and not by_hand:
        options = list(choices)
        if value and value not in {str(option) for option, _ in options}:
            # A linked or edited value stays visible instead of silently changing.
            options.insert(0, (value, value + " (not in this snapshot view)"))
        control = select(key, ([("", placeholder)] if placeholder else []) + options, value, label)
        return control.replace("<select ", "<select required ", 1) if required else control
    hint = "" if by_hand else ' placeholder="Type an exact name"'
    return (f'<label>{e(label)}<input name="{e(key)}" value="{e(value)}" maxlength="512"{hint}{" required" if required else ""}></label>')


def refresh_button(label="Update choices"):
    """Scripts reload dependent pickers on change; this keeps the form usable without them."""
    return (f'<noscript><button class="quiet" type="submit" name="operation" value="context" formnovalidate>{e(label)}</button></noscript>')


def device_start(root, route, snapshot, persona, entry, *, noun, action, params):
    """Searchable device list with a direct link, instead of a long dropdown alone."""
    from .consolidation import scope_memberships
    counts = Counter(str(s["id"]) for s in entry["scopes"])
    unique = {str(s["id"]): s for s in entry["scopes"] if counts[str(s["id"])] == 1}
    membership = scope_memberships(list(unique.values()))
    def member(sid, kind):
        parent = membership.get(sid, {}).get(kind)
        return e(unique[parent].get("name") or parent) if parent in unique else '<span class="muted">Not known</span>'
    rows = []
    for sid, scope in sorted(unique.items(), key=lambda item: ((item[1].get("name") or item[0]).casefold(), item[0])):
        if scope["kind"] != "device":
            continue
        name = scope.get("name") or sid
        href = url(root, route, snapshot=snapshot, persona=persona, device=sid, **params)
        rows.append(tr(f'<a href="{href}"><strong>{e(name)}</strong></a>', member(sid, "site"), member(sid, "group"),
                       f'<a href="{href}" aria-label="{e(action)}: {e(name)}">{e(action)}</a>'))
    return start_here(f"Choose a {noun}", "", table((noun.capitalize(), "Site", "Group", ""), rows, search=True, mobile_records=True,
        empty_text=f"No {noun} with a unique ID was captured for this function. Choose another device function."))


def device_profiles_start(root, snapshot, persona, device, entry):
    """All readable effective profiles on one device, each linking to its source trace."""
    from .inheritance_review import unique_scope_views
    rows, unread = [], 0
    for module, data in sorted(entry["modules"].items(), key=lambda item: module_label(item[0]).casefold()):
        view = unique_scope_views(data["scope_results"]).get(device, {}).get("effective_view", {})
        if view.get("status") != "list_parsed":
            unread += 1
            continue
        for identity, body in sorted(view.get("profiles", {}).items(), key=lambda item: natural(item[0])):
            href = url(root, "sources", snapshot=snapshot, persona=persona, device=device, module=module, identity=identity)
            rows.append(tr(e(module_label(module)), f'<a href="{href}"><strong>{e(title_profile(identity, body))}</strong></a>',
                           f'<a href="{href}" aria-label="{e("Show source: " + str(identity))}">Show source</a>'))
    note = (f'<p class="muted">{unread} configuration types could not be read on this device and are not listed.</p>' if unread else "")
    return start_here("Choose a profile", "", table(("Type", "Profile", ""), rows, search=True,
        empty_text="No effective profiles could be read on this device. Coverage shows why.") + note)


def vlan_rows(entry):
    """Return (id, captured names, devices) and the devices whose VLAN list was unreadable."""
    from .inheritance_review import unique_scope_views
    devices = {str(s["id"]) for s in entry["scopes"] if s["kind"] == "device"}
    names, holders, readable = defaultdict(set), defaultdict(set), set()
    for sid, record in unique_scope_views(entry["modules"].get("layer2-vlan", {}).get("scope_results", [])).items():
        view = record.get("effective_view", {})
        if str(sid) not in devices or view.get("status") != "list_parsed":
            continue
        readable.add(str(sid))
        for identity, body in view.get("profiles", {}).items():
            number = str(identity)
            if not (number.isascii() and number.isdecimal() and 1 <= int(number) <= 4094):
                continue
            holders[number].add(str(sid))
            if isinstance(body, dict) and body.get("name"):
                names[number].add(str(body["name"]))
    rows = [(number, sorted(names[number]), len(holders[number])) for number in sorted(holders, key=int)]
    return rows, len(devices - readable)


def vlan_start(root, snapshot, persona, entry, cohort):
    rows, unread = vlan_rows(entry)
    listing = []
    for number, names, devices in rows:
        href = url(root, "scopes", snapshot=snapshot, mode="vlan-lifecycle", persona=persona, identity=number, cohort=cohort)
        shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        listing.append(tr(f'<a href="{href}"><strong>{e("VLAN " + number)}</strong></a>',
                          e(shown) if names else '<span class="muted">No name returned</span>', str(devices),
                          f'<a href="{href}" aria-label="Show usage of VLAN {e(number)}">Show usage</a>'))
    note = (f'<p class="muted">{unread} {"device" if unread == 1 else "devices"} had no readable VLAN list and {"is" if unread == 1 else "are"} not counted.</p>' if unread else "")
    return start_here("Choose a VLAN", "", table(("VLAN", "Name", "Devices", ""), listing, search=True, mobile_records=True,
        empty_text="No VLAN list could be read for this function. You can still type a VLAN ID above.") + note)


def referenced_start(root, snapshot, references):
    """Profiles other profiles point at, most referenced first."""
    users = defaultdict(set)
    for ref in references:
        if ref["target"] is None or ref.get("source") is None:
            continue
        users[(ref["target_module"], str(ref["target"]))].add((ref["source_module"], str(ref["source"])))
    rows = []
    for (module, identity), sources in sorted(users.items(), key=lambda item: (-len(item[1]), item[0][0], natural(item[0][1]))):
        href = url(root, "impact", snapshot=snapshot, module=module, identity=identity)
        shown = "VLAN " + identity if module == "layer2-vlan" and identity.isdecimal() else identity
        rows.append(tr(f'<a href="{href}"><strong>{e(shown)}</strong></a>', e(module_label(module)), str(len(sources)),
                       f'<a href="{href}" aria-label="{e("Show impact: " + identity)}">Show impact</a>'))
    return start_here("Choose a profile", "These are the profiles that other captured profiles refer to.",
        table(("Profile", "Type", "Used by", ""), rows, search=True, mobile_records=True,
              empty_text="No references were captured. Choose a type and name above."))
