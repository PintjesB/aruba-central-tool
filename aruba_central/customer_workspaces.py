"""Local workspace selection, never a tenant identity assertion."""
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
import secrets
from .config_app import EXPIRED_LINK_PAGE, Workspace, handler_for, audit_files
from .workspace_ui import e, intro, page, pretty, table, tr

MAX_WORKSPACES = 12


def customer_workspaces(directories):
    """Accept only explicitly supplied, existing, disjoint directories."""
    if not 2 <= len(directories) <= MAX_WORKSPACES:
        raise ValueError("Choose two to twelve private customer directories")
    paths = [Path(directory).resolve(strict=True) for directory in directories]
    for i, path in enumerate(paths):
        if not path.is_dir() or any(path == other or path in other.parents or other in path.parents
                                    for other in paths[:i]):
            raise ValueError("Customer directories must be distinct, non-nested directories")
    root = "/" + secrets.token_urlsafe(32) + "/"
    workspaces = [Workspace(path) for path in paths]
    for workspace in workspaces:
        workspace.customer_hub = root
    return root, workspaces


def customer_handler(root, workspaces):
    """Route each token to its own unchanged Workspace and CSRF validator.

    Do not accept paths, tenant labels or a mutable global selection from HTTP.
    Serialize refresh admission across the local process to avoid concurrent
    API collections, including customers using the same Central account.
    """
    handlers = {"/" + w.token + "/": handler_for(w) for w in workspaces}
    admission = Lock()
    base = next(iter(handlers.values()))
    class Handler(base):
        def do_GET(self):
            path = urlsplit(self.path).path
            if not self.valid_host():
                self.reply("Not found", 404)
                return
            if path == root:
                content = intro("Customer workspaces", lead="Pick the customer you want to work on.")
                content += '<p class="note">Each workspace keeps its own snapshots, standards, credentials and notes. Names come from the folder, not from Central. Only one collection can run at a time.</p>'
                content += '<div class="customer-hub">' + table(("Customer folder", "Saved snapshots", "Collection", ""), [
                    tr("<strong>" + e(w.directory.name) + "</strong>", str(len(audit_files(w.directory))), e(pretty(w.status()["state"])),
                       f'<a href="/{w.token}/">Open {e(w.directory.name)}</a>')
                    for w in workspaces]) + '</div>'
                self.reply(page("Customer workspaces", content))
                return
            for prefix, handler in handlers.items():
                if path.startswith(prefix):
                    handler.do_GET(self)
                    return
            self.reply(EXPIRED_LINK_PAGE, 404)

        def do_POST(self):
            for prefix, handler in handlers.items():
                if self.path.startswith(prefix):
                    if self.path in (prefix + "credentials", prefix + "refresh"):
                        with admission:
                            if any(w.status()["state"] == "running" for w in workspaces):
                                self.reply("A customer collection is already running in this application.", 409)
                                return
                            handler.do_POST(self)
                    else:
                        handler.do_POST(self)
                    return
            self.reply("Forbidden", 403)
    return Handler
