"""Private review report export, not an executable change plan."""
from .review_dispositions import snapshot_binding, digest
from .history_view import private_export
from .workspace_ui import e, page, intro
from .workspace_views import url


def management_export(workspace, root, name, bundle, picker, route, selection, report, query, *, kind, title):
    """Return a report page on explicit export, otherwise a link to it.

    Recompute the review against the current immutable-in-use capture and bind
    both its exact selection and result. No report data is trusted from query
    parameters, no local or Central resource is changed.
    """
    binding = digest([snapshot_binding(workspace, name, bundle), kind, selection, report])
    if query.get("export"):
        if query["export"] != "1" or query.get("binding") != binding:
            raise ValueError("Review evidence changed; reopen the management workbench")
        body = intro(title, "Private captured evidence for engineering review. Not an executable change plan.", picker)
        body += f'<p><a href="{url(root, route, snapshot=name, **selection)}">Return to review</a></p>'
        body += '<p class="note">Contains private configuration identifiers and captured evidence. Keep this report inside the customer workspace. No operations, approval, or deployment verification are included.</p>'
        body += private_export(kind, {"snapshot": name, "selection": selection, "review_binding": binding,
                                     "report": report, "complete": False, "central_api_requests": 0})
        return True, page(title, body, workspace.nav(name))
    return False, f'<p><a class="button" href="{url(root, route, snapshot=name, **selection, export="1", binding=binding)}">Export private review JSON</a></p>'
