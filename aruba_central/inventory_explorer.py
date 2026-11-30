"""Task-oriented captured inventory with explicit membership and read evidence."""
from collections import Counter, defaultdict

from .consolidation import scope_memberships
from .subscription_evidence import tier_index,captured_tier,TIER_LABELS
from .standard_evidence import collection_count_qualified
from .workspace_ui import e, page, intro, metrics, table, tr, badge, pretty, persona_label, tool_launcher
from .workspace_views import select, url


EVIDENCE = {
    "complete_observed_pairs": "All observed module pairs count-qualified",
    "reviewable_not_counted": "Reviewable but not fully count-qualified",
    "review_gaps": "Incomplete review evidence",
    "ambiguous": "Duplicate scope or collection evidence",
    "not_collected": "No module observations",
}


def inventory_rows(bundle):
    rows = []
    tiers=tier_index(bundle)
    for persona, entry in sorted(bundle["results"].items()):
        scope_records = defaultdict(list)
        for scope in entry["scopes"]:
            scope_records[scope["id"]].append(scope)
        unique = {sid: values[0] for sid, values in scope_records.items() if len(values) == 1}
        membership = scope_memberships(list(unique.values()))
        pairs = defaultdict(dict)
        for module, data in entry["modules"].items():
            observations = defaultdict(list)
            for record in data.get("scope_results", []):
                observations[record["scope"]].append(record)
            for sid, values in observations.items():
                pairs[sid][module] = values
        for sid, values in sorted(scope_records.items()):
            scope = values[0]
            observations = pairs[sid]
            totals = len(observations)
            ambiguous = sum(len(records) != 1 for records in observations.values())
            reviewable = counted = 0
            for records in observations.values():
                if len(records) != 1:
                    continue
                record = records[0]
                if record.get("review", {}).get("qualified") is True:
                    reviewable += 1
                    if all(collection_count_qualified(record.get(side + "_view", {})) for side in ("local","effective")):
                        counted += 1
            if len(values) != 1 or ambiguous:
                evidence = "ambiguous"
            elif not totals:
                evidence = "not_collected"
            elif reviewable != totals:
                evidence = "review_gaps"
            elif counted != totals:
                evidence = "reviewable_not_counted"
            else:
                evidence = "complete_observed_pairs"
            member = membership.get(sid, {})
            rows.append({"persona":persona, "scope":sid, "name":scope.get("name") or sid,
                         "kind":scope["kind"] if len(values) == 1 else "ambiguous",
                         "subscription_tier":captured_tier(tiers,scope.get("metadata")) if len(values)==1 and scope["kind"]=="device" else "not_applicable",
                         "scope_records":len(values), "observed_pairs":totals, "reviewable_pairs":reviewable,
                         "counted_pairs":counted, "ambiguous_pairs":ambiguous, "evidence":evidence,
                         "membership":{kind:{"scope":member.get(kind),
                              "name":unique[member[kind]].get("name") or member[kind]} if member.get(kind) in unique
                              else None for kind in ("site","group","collection")}})
    return sorted(rows,key=lambda row:(row["kind"]!="device",row["persona"],row["kind"],row["name"].casefold(),row["scope"]))


def inventory_explorer(workspace,root,name,bundle,picker,query):
    all_rows = inventory_rows(bundle)
    persona, kind, state = (query.get(key,"") for key in ("persona","kind","inventory_evidence"))
    tier=query.get("tier","")
    if tier not in ("",*TIER_LABELS):raise ValueError("Unknown subscription tier filter")
    personas = sorted(bundle["results"])
    kinds = sorted({"device", "global", "site", "group", "collection"} | {row["kind"] for row in all_rows})
    if persona not in ("",*personas) or kind not in ("",*kinds) or state not in ("",*EVIDENCE):
        raise ValueError("Unknown inventory filter")
    rows = [row for row in all_rows if (not persona or row["persona"]==persona)
            and (not kind or row["kind"]==kind) and (not state or row["evidence"]==state)
            and (not tier or row["subscription_tier"]==tier)]
    counts = Counter(row["kind"] for row in rows)
    body = intro("Inventory", "Explore captured scopes, device membership and configuration read coverage.", picker)
    body += '<nav class="assessment-nav" aria-label="Inventory workbenches">' + " ".join(
        f'<a class="button" href="{url(root,"scopes",snapshot=name,mode=mode,**({"persona":persona} if persona else {}))}">{e(label)}</a>'
        for mode,label in (("topology","Configuration topology"),("vlan-lifecycle","VLAN lifecycle"),("prospective","Prospective inheritance")))+'</nav>'
    body += metrics([("Matching scope / function pairs",len(rows),f"{len(all_rows)} captured pairs before filters"),
                     ("Device entries",counts["device"],"Within selected device functions"),
                     ("Pairs requiring evidence review",sum(row["evidence"]!="complete_observed_pairs" for row in rows),
                      "Not a device health or configuration fault"),
                     ("Ambiguous observations",sum(row["evidence"]=="ambiguous" for row in rows),"Duplicate scope or collection records")])
    body += (f'<section><h2>Captured inventory</h2><form class="filter-bar" method="get" action="{e(root+"scopes")}">'
             f'<input type="hidden" name="snapshot" value="{e(name)}">'
             + select("persona",[("","All device functions")]+[(p,persona_label(p)) for p in personas],persona,"Device function")
             + select("kind",[("","All scope kinds")]+[(k,pretty(k)) for k in kinds],kind,"Scope kind")
             + select("tier",[("","All captured tiers")]+list(TIER_LABELS.items()),tier,"Subscription tier")
             + select("inventory_evidence",[("","All evidence states")]+list(EVIDENCE.items()),state,"Read evidence")
             + '<button type="submit">Filter inventory</button>'
             + f'<a href="{url(root,"scopes",snapshot=name)}">Clear filters</a></form>'
             '<details class="context-help"><summary>Reviewable pairs may have incomplete counts</summary><p>Count-qualified pairs require counted committed and effective collections. Totals describe observed pairs, not expected API coverage. Subscription tiers are captured inventory observations, not live entitlement checks.</p></details>')
    def member(row, key):
        if row["kind"]!="device":
            return '<span class="muted">Not applicable</span>'
        value=row["membership"][key]
        return e(value["name"]) if value else '<span class="muted">Unresolved</span>'
    def action(row):
        if row["scope_records"]!=1:
            return '<span class="muted">Identity ambiguous</span>'
        params={"snapshot":name,"persona":row["persona"]}
        links=[]
        if row["kind"]=="device":
            links.append(f'<a href="{url(root,"scopes",**params,mode="device",device=row["scope"])}" aria-label="Review device">Device</a>')
            links.append(f'<a href="{url(root,"overrides",**params,device=row["scope"])}" aria-label="Compare overrides">Overrides</a>')
        links.append(f'<a href="{url(root,"report",**params,scope=row["scope"])}" aria-label="Open configuration">Configuration</a>')
        return '<div class="inventory-row-actions">' + "".join(links) + '</div>'
    listing=[]
    for row in rows:
        total=row["observed_pairs"]
        label = EVIDENCE[row["evidence"]]
        evidence=badge(label,"good" if row["evidence"]=="complete_observed_pairs" else "neutral")
        if row["ambiguous_pairs"]:
            evidence += '<small>'+str(row["ambiguous_pairs"])+' ambiguous module pair(s)</small>'
        tier_label=TIER_LABELS.get(row["subscription_tier"],"Not applicable")
        listing.append(tr(f'<strong>{e(row["name"])}</strong><small>{e(row["scope"])}</small><small>{e(tier_label)}</small>',
            e(pretty(row["kind"])),e(persona_label(row["persona"])),member(row,"site"),member(row,"group"),
            str(row["reviewable_pairs"])+"/"+str(total) if total else "Not collected",
            str(row["counted_pairs"])+"/"+str(total) if total else "Not collected",evidence,action(row)))
    body += table(("Scope / device","Type","Function","Site","Device group","Reviewable pairs","Count-qualified pairs","Evidence","Review"),listing,search=True) + '</section>'
    body += tool_launcher(root,name,inventory=True)
    return page("Scopes",body,workspace.nav(name))
