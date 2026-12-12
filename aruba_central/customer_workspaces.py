"""Local workspace selection, never a tenant identity assertion."""
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
import secrets
from .config_app import Workspace, handler_for, audit_files
from .workspace_ui import e, intro, page, table, tr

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


def customer_metrics(workspace):
    from .twin_history import timeline
    latest = next(timeline(workspace.directory, 1), None)
    if not latest:
        return ("No samples", "—", "—")
    item = latest[1]
    if item is None:
        return ("Unreadable", "—", "—")
    score = item["score"] if item["score"] is not None else "Unknown"
    return (e(item["captured"]), e(f'{score} · {item["scored"]}/{item["devices"]} scored'), e(item["issues"]))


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
            try:
                path = urlsplit(self.path).path
            except ValueError:
                self.reply("Invalid request", 400)
                return
            if not self.valid_host():
                self.reply("Not found", 404)
                return
            if path == root:
                content = intro("Customer workspaces", "Open an explicitly configured private directory. Directory labels are not verified Central tenant identities.")
                content += '<p class="note">Every workspace has separate captures, standards, credentials entry, local review records and session tokens. Only one Central collection may run at a time in this process.</p>'
                content += table(("Directory", "Saved snapshots", "Collection state", "Latest network sample", "Health", "Issues", "Open"), [
                    tr(e(w.directory.name), str(len(audit_files(w.directory))), e(w.status()["state"]), *customer_metrics(w),
                       f'<a href="/{w.token}/">Open {e(w.directory.name)}</a> · <a href="/{w.token}/network-twin">Network twin</a>')
                    for w in workspaces], mobile_records=True)
                self.reply(page("Customer workspaces", content))
                return
            for prefix, handler in handlers.items():
                if path.startswith(prefix):
                    handler.do_GET(self)
                    return
            self.reply("Not found", 404)

        def do_POST(self):
            for prefix, handler in handlers.items():
                if self.path.startswith(prefix):
                    if self.path in (prefix + "credentials", prefix + "refresh", prefix + "test-connection"):
                        if not admission.acquire(blocking=False):
                            self.reply("A customer collection or connection test is already running.", 409)
                            return
                        try:
                            if any(w.status()["state"] == "running" for w in workspaces):
                                self.reply("A customer collection is already running in this application.", 409)
                                return
                            handler.do_POST(self)
                        finally:
                            admission.release()
                    else:
                        handler.do_POST(self)
                    return
            self.reply("Forbidden", 403)
    return Handler
