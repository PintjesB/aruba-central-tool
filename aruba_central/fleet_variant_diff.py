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
