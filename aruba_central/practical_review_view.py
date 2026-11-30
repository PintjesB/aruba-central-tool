"""Guided local handoff for bounded, explicitly selected Central read-only workflows."""
from .workspace_views import load, url, select
from .workspace_ui import e, page, intro, metrics, persona_label, table, tr, pretty
from .targeted_device_review import MODULES, target_scope
from .central_tool import CONFIG_MODULES, PERSONAS


def qualified_device_choices(bundle):
    result = {}
    for persona, entry in sorted(bundle["results"].items()):
        choices = []
        for scope in entry["scopes"]:
            sid = str(scope["id"])
            if scope["kind"] != "device" or not sid.isascii() or not sid.isdigit():
                continue
            try:
                target_scope(bundle["results"], persona, sid)
            except ValueError:
                continue
            choices.append((sid, scope.get("name") or sid))
        if choices:
            result[persona] = sorted(choices, key=lambda row: (row[1], row[0]))
    return result


def powershell_literal(value):
    # Literal single quotes: no interpolation, subexpression or shell expansion.
    return "'" + str(value).replace("'", "''") + "'"


def command(directory, snapshot, workflow, persona="", scope="", module=""):
    prefix = "python -m aruba_central."
    if workflow == "device":
        args = ["--directory", directory, "--snapshot", snapshot, "--persona", persona,
                "--scope", scope, "--module", module]
        flags = " --deployment-health" + (" --operational" if persona in PERSONAS else "")
        executable = "targeted_device_review"
        flags += " --get-budget 150"
    elif workflow == "client":
        args = ["--directory", directory, "--snapshot", snapshot, "--persona", persona, "--scope", scope]
        executable = "live_workflow_acceptance"
        flags = " --client-only --scoped-client-lookup --pick-client --client-events --get-budget 150"
    elif workflow == "migration":
        args = ["--directory", directory, "--snapshot", snapshot]
        executable = "live_workflow_acceptance"
        flags = ' --preview $preview --get-budget 150'
    else:
        raise ValueError("Unknown practical workflow")
    base = prefix + executable + " " + " ".join(
        arg + " " + powershell_literal(value) for arg, value in zip(args[::2], args[1::2]))
    setup = '$report = Join-Path ' + powershell_literal(directory) + ' ("central-' + workflow + '-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".json")\n'
    if workflow == "migration":
        setup += '$preview = Read-Host "Path to exported private selection manifest"\n'
    return setup + base + flags + " --output $report"


def practical_review_view(workspace, query):
    loaded, empty = load(workspace, query, "Scopes", "scopes")
    if empty:
        return empty
    root, name, bundle, picker = loaded
    workflow = query.get("workflow", "device")
    if workflow not in ("device", "client", "migration"):
        raise ValueError("Unknown practical workflow")
    body = intro("Guided practical review", "Select captured evidence, prepare a bounded read-only command, and inspect its private result. No Central request is made by this page.", picker)
    body += '<nav class="dashboard-tasks" aria-label="Practical workflows">' + " ".join(
        f'<a href="{url(root, "scopes", snapshot=name, mode="practical", workflow=key)}">{e(label)}</a>'
        for key, label in (("device", "Targeted device review"), ("client", "Client authorization investigation"), ("migration", "Migration preflight"))) + '</nav>'
    body += metrics([("1. Select", "Offline", "Exact captured device or saved manifest"),
                     ("2. Read", "150 GETs max", "Explicit local execution; credentials prompted locally"),
                     ("3. Review", "Private report", "Unknown evidence remains unqualified")])
    choices = qualified_device_choices(bundle)
    persona = query.get("persona", "")
    scope = query.get("scope", "")
    module = query.get("module", "")
    if workflow != "migration":
        if persona and persona not in choices:
            raise ValueError("Unknown qualified device function")
        if scope and scope not in dict(choices.get(persona, [])):
            raise ValueError("Unknown qualified device")
        applicable = [m for m in MODULES if persona and persona in CONFIG_MODULES[m][1]]
        if module and module not in applicable:
            raise ValueError("Unknown applicable module")
        body += f'<section><h2>Select exact captured context</h2><form class="filter-bar" method="get" action="{e(root+"scopes")}"><input type="hidden" name="snapshot" value="{e(name)}"><input type="hidden" name="mode" value="practical"><input type="hidden" name="workflow" value="{e(workflow)}">'
        body += select("persona", [("", "Choose function")] + [(p, persona_label(p)) for p in choices], persona, "Device function")
        body += select("scope", [("", "Choose device")] + choices.get(persona, []), scope, "Device")
        if workflow == "device":
            body += select("module", [("", "Choose family")] + [(m, m) for m in applicable], module, "Configuration family")
        body += '<button>Update selection</button></form></section>'
    else:
        body += '<section><h2>Select a saved review manifest</h2><p>Prepare and export an independently validated selection in Consolidation or Engineering projects. The local command prompts for its path and reconstructs the selection before reading.</p>'
        body += f'<p><a href="{url(root,"advisor",snapshot=name)}">Open Consolidation</a> · <a href="{url(root,"assessment",snapshot=name,mode="projects")}">Open Engineering projects</a></p></section>'
    ready = workflow == "migration" or bool(persona and scope and (module or workflow == "client"))
    if ready:
        cmd = command(workspace.directory, name, workflow, persona, scope, module)
        body += '<section><h2>Run bounded review locally</h2><p>Run the following PowerShell in the repository with its Python environment. Keep the output private. A failure or exhausted budget is not proof of absence.</p><pre>' + e(cmd) + '</pre></section>'
    else:
        body += '<p class="note">Select the required captured context before preparing a command.</p>'
    from .practical_result_review import result_files, read_result, summarize_result
    from .review_dispositions import snapshot_binding
    available = result_files(workspace.directory, workflow)
    selected_report = query.get("review_report", "")
    body += '<section><h2>Inspect a saved local result</h2><p>Only bounded report files in this private workspace are listed. Reload after the command finishes; no report is opened automatically.</p>'
    body += f'<form class="filter-bar" method="get" action="{e(root+"scopes")}">'
    for key, value in (("snapshot", name), ("mode", "practical"), ("workflow", workflow),
                       ("persona", persona), ("scope", scope), ("module", module)):
        body += f'<input type="hidden" name="{e(key)}" value="{e(value)}">'
    body += select("review_report", [("", "Choose report")] + [(p.name, p.name) for p in available], selected_report, "Saved result")
    body += '<button>Inspect result</button></form>'
    if selected_report:
        report = read_result(workspace.directory, workflow, selected_report)
        summary = summarize_result(report, workflow, snapshot_binding(workspace, name, bundle))
        body += metrics([("Logical GET attempts", summary["attempts"], "Reported by local command"),
                         ("Budget exhausted", "Yes" if summary["exhausted"] else "No", "Not proof of completeness"),
                         ("Snapshot binding", "Matched" if summary["binding_matches"] else "Unverified", "Not authoritative tenant identity")])
        body += '<p class="note">Only reported evidence states are displayed. Anonymous client and migration results do not prove an exact snapshot binding. Do not use any result to authorize changes.</p>'
        body += table(("Evidence", "Observed result"), [tr(e(label), e(value)) for label, value in summary["rows"]])
    body += '</section>'
    body += '<section><h2>Review results and next action</h2><p>Compare the returned evidence with the saved snapshot. The command does not overwrite that snapshot, infer authorization, apply a migration or certify rollback.</p>'
    body += f'<p><a href="{url(root,"coverage",snapshot=name)}">Collection qualification</a> · <a href="{url(root,"remediation",snapshot=name)}">Manual change verification</a></p></section>'
    return page("Scopes", body, workspace.nav(name), context_title="Guided practical review")
