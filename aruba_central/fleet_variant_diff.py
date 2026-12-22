"""Private literal variant comparison; never a deployment recommendation."""
from .central_tool import field_differences
from .workspace_ui import diff_table, e
from .workspace_views import select


def variant_difference_view(root, params, variants, left="", right=""):
    by_number = {str(v["number"]): v for v in variants}
    if left and left not in by_number or right and right not in by_number:
        raise ValueError("Unknown captured profile variant")
    if len(variants) < 2:
        return ""
    options = [("", "Select variant")] + [(str(v["number"]), f'Variant {v["number"]} ({v["devices"]} devices)')
                                          for v in variants]
    body = '<section id="variant-differences"><h3>Compare two effective variants</h3><p>Literal field differences only. Neither variant is a recommended baseline.</p>'
    body += f'<form class="filter-bar" method="get" action="{e(root + "scopes")}#variant-differences">'
    body += "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k,v in params.items())
    body += select("variant_a", options, left, "First variant") + select("variant_b", options, right, "Second variant")
    body += '<button type="submit">Compare variants</button></form>'
    if left and right:
        if left == right:
            body += '<p class="note">Select two different variants.</p>'
        else:
            fields = field_differences(by_number[left]["body"], by_number[right]["body"])
            body += f'<p>{len(fields)} literal field differences.</p>' + diff_table(fields, "Variant " + left, "Variant " + right)
    return body + '</section>'

def fleet_variant_summary(rows, variants, group_key, device_label, *, include_notes=True):
    """Summarize exact captured variant membership before per-device details."""
    from .workspace_ui import table, tr, property_table
    grouped = {v["number"]: [] for v in variants}
    for row in rows:
        number = row.get(group_key)
        if number in grouped:
            grouped[number].append(row["name"])
    body = '<section class="fleet-variant-summary"><h3>Observed configuration groups</h3>'
    if not variants:
        return body + '<p class="empty">No comparable effective configuration bodies were observed.</p></section>'
    if include_notes:
        from .workspace_ui import data_notes
        body += data_notes("Devices in a group have identical captured effective settings. Group size is not a recommended baseline.")
    ordered = sorted(variants, key=lambda v: (-len(grouped[v["number"]]), v["number"]))
    keys = []
    for variant in ordered:
        if isinstance(variant.get("body"), dict):
            keys.extend(key for key in variant["body"] if key not in keys)
    headers = ("Setting",) + tuple("Variant " + str(variant["number"]) for variant in ordered)
    diff_rows = []
    for key in keys:
        values = [variant.get("body", {}).get(key) if isinstance(variant.get("body"), dict) else None for variant in ordered]
        differ = len({repr(value) for value in values}) > 1
        diff_rows.append('<tr' + (' class="override-diff"' if differ else "") + '><th scope="row" class="mono">' + e(key) + '</th>'
                         + "".join('<td class="mono">' + e(value) + '</td>' for value in values) + '</tr>')
    body += '<div class="table-scroll"><table class="variant-diff-table"><thead><tr>' + "".join('<th>' + e(header) + '</th>' for header in headers) + '</tr></thead><tbody>' + "".join(diff_rows) + '</tbody></table></div>'
    for variant in ordered:
        members = sorted(grouped[variant["number"]], key=lambda n: (n.casefold(), n))
        preview = ", ".join(members[:4])
        if len(members) > 4:
            preview += f" +{len(members)-4} more"
        body += (f'<details class="fleet-variant" open><summary><strong>Variant {variant["number"]}</strong>'
                 f' · {len(members)} {e(device_label)} · {e(preview)}</summary>'
                 + '<h4>Captured effective settings</h4>' + property_table(variant["body"]) + '</details>')
    other = sum(row.get(group_key) not in grouped for row in rows)
    if other:
        body += f'<p class="note">{other} devices have no established variant. Review their individual evidence below.</p>'
    return body + '</section>'

