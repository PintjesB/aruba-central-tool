"""Loopback-only configuration workspace backed by private audit files."""
import gzip
import json
import hashlib
import os
import re
import secrets
import stat
import threading
import time
import unicodedata
import webbrowser
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'")
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"


def e(value):
    return escape(str(value), quote=True)


def tenant_label(value):
    """Optional operator-supplied display label, not an authenticated tenant ID."""
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 100 or any(not c.isprintable() for c in value):
        raise ValueError("Invalid tenant name")
    return value.strip()


def snapshot_filename(stamp, name):
    # Never use untrusted labels directly as filesystem paths.
    name = tenant_label(name)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", unicodedata.normalize("NFKD", name)
                  .encode("ascii", "ignore").decode()).strip("-")[:64].rstrip("-")
    if name and not slug:
        slug = "tenant-" + hashlib.sha256(name.encode()).hexdigest()[:10]
    return f"config-audit-{slug + '-' if slug else ''}{stamp}.json"


_AUDIT_FILENAME = re.compile(r"config-audit-[A-Za-z0-9-]+\.json")


def audit_files(directory):
    """Use only direct, non-symlink audit files in the selected workspace."""
    captures = []
    for path in directory.glob("config-audit-*.json"):
        if not _AUDIT_FILENAME.fullmatch(path.name):
            continue
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue  # Another process removed this entry during enumeration.
        if stat.S_ISREG(info.st_mode):
            captures.append((info.st_mtime_ns, path.name, path))
    return [path for _, _, path in sorted(captures, reverse=True)]


class SnapshotReadError(ValueError):
    """The selected capture cannot be opened; never expose raw parse errors."""

    def __init__(self, name, reason):
        super().__init__(reason)
        self.name = name
        self.reason = reason


# Served without the private token: an old tab must not learn the new address.
EXPIRED_LINK_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Link no longer works</title><style>
:root{color-scheme:light dark}body{margin:0;min-height:100vh;display:grid;place-items:center;font:15px/1.5 "Segoe UI Variable Text","Segoe UI",Inter,system-ui,sans-serif;background:light-dark(#f1f3f6,#1a1e25);color:light-dark(#1c2430,#e9ecf1)}
main{max-width:30rem;padding:28px 32px;margin:16px;border-radius:6px;border-left:8px solid #8a2768;background:light-dark(#fff,#22272f)}h1{font-size:24px;line-height:1.2;margin:0 0 10px}p{margin:0;color:light-dark(#566171,#a9b2bf)}
</style></head><body><main><h1>This link no longer works</h1><p>The toolbox gets a new private address each time it starts. Use the tab it opened, or the address in the window where you started it.</p></main></body></html>"""


def snapshot_fingerprint(directory, name):
    """Fingerprint one direct, regular capture without listing its neighbors."""
    unavailable = "The selected snapshot is no longer available."
    if not isinstance(name, str) or not _AUDIT_FILENAME.fullmatch(name):
        raise SnapshotReadError(name, unavailable)
    try:
        info = (directory / name).lstat()
    except (FileNotFoundError, NotADirectoryError):
        raise SnapshotReadError(name, unavailable) from None
    if not stat.S_ISREG(info.st_mode):
        raise SnapshotReadError(name, unavailable)
    return (name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_audit(directory, name):
    # Match the actual entry spelling, including on case-insensitive filesystems.
    path = next((p for p in directory.glob("config-audit-*.json") if p.name == name), None)
    if path is None:
        raise SnapshotReadError(name, "The selected snapshot is no longer available.")
    snapshot_fingerprint(directory, name)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, OSError) as exc:
        raise SnapshotReadError(name, "The selected snapshot could not be read as valid JSON.") from exc
    if not isinstance(data, dict) or data.get("schema") != 1 or data.get("kind") != "configuration_audit":
        raise SnapshotReadError(name, "The selected file is not a supported configuration audit.")
    return data


class WorkspaceIdentityError(ValueError):
    """A refresh could not establish continuity with the workspace."""


def verify_workspace_identity(directory, incoming):
    """Require positive continuity with the newest existing capture.

    This is a conservative guard, not an authoritative Central tenant ID.
    An empty workspace accepts its first capture; a different customer needs
    a separate workspace directory. Legacy evidence without the required
    identifiers cannot establish continuity.
    """
    from .configuration_history import snapshot_identity_checks
    files = audit_files(directory)
    if not files:
        return
    try:
        previous = read_audit(directory, files[0].name)
        snapshot_identity_checks(previous, incoming)
        # Return the label from the exact capture that established continuity.
        # Callers that only verify identity need not use the return value.
        return previous.get("tenant_name")
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
        raise WorkspaceIdentityError("Workspace identity not established; use a separate customer directory") from exc


from .workspace_ui import (page, navigation, intro, snapshot_picker, metrics, tool_launcher,
                           dashboard_tasks, snapshot_task_params, FormValidationError,
                           copy_button, finding_actions, remediation_text, READ_ONLY_NOTE,
                           module_label, persona_label, table, tr, inline_diff, badge, pretty, status)


def options(items, selected=None):
    return "".join(f'<option value="{e(key)}"{" selected" if key == selected else ""}>{e(label)}</option>'
                   for key, label in items)


def module_coverage(bundle):
    """Count actual qualified scopes, not merely successful API requests."""
    result = []
    for persona, entry in sorted(bundle["results"].items()):
        for module, data in sorted(entry["modules"].items()):
            scopes = data["scope_results"]
            qualified = sum(s.get("review", {}).get("qualified") is True for s in scopes)
            result.append({"persona": persona, "module": module, "qualified": qualified,
                           "total": len(scopes), "status": "qualified" if scopes and qualified == len(scopes)
                           else "partial" if qualified else "unqualified"})
    return result


def credential_client(client_id,client_secret,region):
    from .central_tool import Central,EU_REGIONS
    if region and region not in EU_REGIONS:
        raise ValueError("Choose an official EU region")
    if not client_id.strip() or not client_secret or len(client_id)>1024 or len(client_secret)>4096:
        raise ValueError("Invalid credentials")
    return Central(region or EU_REGIONS[0],None,client_id,client_secret)

def credential_connection_test(client_id,client_secret,region):
    """Use the same official region discovery path as refresh, without collection."""
    from .central_tool import detect_region,APIError,EU_REGIONS
    client=credential_client(client_id,client_secret,region)
    report={"schema":1,"kind":"anonymous_browser_connection_acceptance",
            "selection":"explicit" if region else "automatic","status":"unqualified",
            "inventory_probe_qualified":False,"central_mutations":0,"snapshot_written":False,
            "authoritative_tenant_identity_verified":False,"safe_to_apply":False}
    try:
        selected=detect_region(client,region or None)
        if selected not in EU_REGIONS or client.base!=selected:raise ValueError("Region unqualified")
        report.update(status="connected",inventory_probe_qualified=True,
                      selected_region=urlsplit(selected).hostname.split(".")[0])
    except APIError as exc:
        report["status"]="http_error"
        report["http_status"]=exc.status if type(exc.status) is int and 400<=exc.status<=599 else None
    except (ValueError,RuntimeError,OSError):
        report["status"]="connection_unqualified"
    finally:
        client.client_id=client.client_secret=client.token=None
        report["credential_fields_cleared"]=all(getattr(client,k) is None for k in ("client_id","client_secret","token"))
    attempts=client.get_transport_metrics().get("http_get_attempts",0)
    report["http_get_attempts"]=attempts if type(attempts) is int and attempts>=0 else None
    return report

def credential_refresh(client_id, client_secret, region, *, deep_catalog=False, exhaustive_details=False, targeted_catalog=False, checkpoint_path=None, resume=False, identity_guard=None):
    """One-shot credentials captured in a worker closure, not a workspace or file."""
    from .central_tool import detect_region, configuration_audit, audit_progress
    client=credential_client(client_id,client_secret,region)
    def run(progress=None, module_completed=None):
        try:
            audit_progress(progress, "Connection", 0, 0, "Authenticating and detecting region")
            detect_region(client, region or None)
            return configuration_audit(client, progress=progress, deep_catalog=deep_catalog, exhaustive_details=exhaustive_details, targeted_catalog=targeted_catalog,
                                       checkpoint_path=checkpoint_path, resume=resume, identity_guard=identity_guard,
                                       module_completed=module_completed)
        finally:
            client.client_id = None
            client.client_secret = None
            client.token = None
    run.supports_module_preview = True
    run.collection_strategy = "targeted" if targeted_catalog else "deep" if deep_catalog else "standard"
    run.exhaustive_details = exhaustive_details
    run.resumed = resume
    return run


# Phases are ordered, but some are conditional. A phase position is not a
# percentage of work: the duration of individual phases varies considerably.
AUDIT_PHASES = (
    "Connection", "Discovery", "Assignment coverage", "Configuration scopes",
    "Library", "Additional profile types", "NAC configuration", "NAC registrations",
    "NAC portal assets", "NAC service inventory", "Configuration health", "Profile details",
    "Profile detail expansion", "Scope hierarchy", "Individual assignments",
    "VLAN details", "Operational VLANs", "Switch VLAN verification",
    "Switch VLAN features", "Saving snapshot",
)
DEEP_ONLY_PHASES = {"NAC portal assets", "NAC service inventory", "Profile details", "Profile detail expansion",
                    "Scope hierarchy", "Individual assignments"}


def performance_record(bundle):
    """Small private summary; never use it as configuration evidence."""
    from .central_tool import canonical, health_serial
    topology = {
        "region": bundle.get("region"),
        "serials": sorted({serial for r in bundle.get("inventory", [])
                           if (serial := health_serial(r.get("inventory")))}),
        "scopes": sorted((p, str(s["id"]), s["kind"])
                         for p, entry in bundle.get("results", {}).items()
                         for s in entry.get("scopes", [])),
        "plan": sorted((p, module, sorted(str(s["scope"]) for s in data.get("scope_results", [])))
                       for p, entry in bundle.get("results", {}).items()
                       for module, data in entry.get("modules", {}).items()),
    }
    timing = bundle.get("collection_timing") or {}
    phases = []
    for row in timing.get("phases", []):
        seconds = row.get("seconds")
        if row.get("phase") in AUDIT_PHASES and type(seconds) in (int, float) and 0 <= seconds <= 864000:
            phases.append({"phase": row["phase"], "seconds": seconds})
    elapsed = timing.get("elapsed_before_save_seconds")
    transport = bundle.get("http_get_transport") or {}
    details = bundle.get("keyed_profile_details") or {}
    def number(value):
        return value if type(value) is int and value >= 0 else None
    return {"strategy": bundle.get("collection_strategy"), "detail_strategy": details.get("detail_strategy"),
            "mixed_capture_times": bool((bundle.get("collection_checkpoint") or {}).get("mixed_capture_times")),
            "elapsed": elapsed if type(elapsed) in (int, float) and 0 < elapsed <= 864000 else None,
            "phases": phases, "attempts": number(transport.get("http_get_attempts")),
            "retries": number(transport.get("http_get_retries")),
            "rate_limits": number(transport.get("http_get_429")),
            "detail_reads": number(details.get("actual_reads")),
            "scope_pairs": sum(len(data.get("scope_results", [])) for entry in bundle.get("results", {}).values()
                               for data in entry.get("modules", {}).values()),
            "topology": hashlib.sha256(canonical(topology).encode()).hexdigest()
                        if topology["region"] and topology["serials"] and topology["scopes"] else None}


def _performance_file_fingerprint(info):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Performance source must be a regular file")
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def performance_fingerprint(path):
    return _performance_file_fingerprint(path.lstat())


def cache_performance(path, record, fingerprint):
    """Publish a record only under the identity actually measured."""
    from .central_tool import write_private
    destination = path.with_suffix(".performance.json")
    if destination.is_symlink() or performance_fingerprint(path) != fingerprint:
        return
    temporary = destination.with_name(destination.name + "." + secrets.token_hex(8) + ".partial")
    try:
        # Legacy sidecars could name a replacement not used to compute the
        # measurement. Rebuild them instead of inheriting that association.
        write_private(temporary, {"schema": 2, "fingerprint": fingerprint, "record": record}, compact=True)
        if not destination.is_symlink() and performance_fingerprint(path) == fingerprint:
            os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


class _PerformanceSnapshotChanged(ValueError):
    pass


def _open_performance_file(path, mode):
    def opener(name, flags):
        # Use supported OS flags while the opened descriptor is still being
        # checked. Do not follow links or wait on special files where avoidable.
        return os.open(name, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    return open(path, mode, encoding=None if mode == "rb" else "utf-8", opener=opener)


def _read_performance_snapshot(path, expected):
    def assert_open_file(stream):
        if _performance_file_fingerprint(os.fstat(stream.fileno())) != expected:
            raise _PerformanceSnapshotChanged("Snapshot changed while reading performance")

    with _open_performance_file(path, "r") as stream:
        assert_open_file(stream)
        try:
            bundle = json.load(stream)
        except (ValueError, UnicodeError):
            assert_open_file(stream)
            raise SnapshotReadError(path.name, "The selected snapshot could not be read as valid JSON.") from None
        assert_open_file(stream)
    if not isinstance(bundle, dict) or bundle.get("schema") != 1 or bundle.get("kind") != "configuration_audit":
        raise SnapshotReadError(path.name, "The selected file is not a supported configuration audit.")
    return bundle


def _cached_performance(destination, expected):
    try:
        before = performance_fingerprint(destination)
        if before[2] > 65536:
            return None
        with _open_performance_file(destination, "rb") as stream:
            if _performance_file_fingerprint(os.fstat(stream.fileno())) != before:
                return None
            raw = stream.read(65537)
            if len(raw) > 65536 or _performance_file_fingerprint(os.fstat(stream.fileno())) != before:
                return None
        cached = json.loads(raw.decode("utf-8"))
        if cached.get("schema") == 2 and cached.get("fingerprint") == expected and isinstance(cached.get("record"), dict):
            return cached["record"]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def read_performance(path):
    """Use a bound small cache; retry once if a selected snapshot is replaced."""
    if not _AUDIT_FILENAME.fullmatch(path.name):
        raise SnapshotReadError(path.name, "The selected snapshot is no longer available.")
    destination = path.with_suffix(".performance.json")
    for _ in range(2):
        before = performance_fingerprint(path)
        cached = _cached_performance(destination, before)
        if cached is not None:
            if performance_fingerprint(path) == before:
                return cached
            continue
        try:
            record = performance_record(_read_performance_snapshot(path, before))
        except _PerformanceSnapshotChanged:
            continue
        if performance_fingerprint(path) != before:
            continue
        try:
            cache_performance(path, record, before)
        except (OSError, ValueError, TypeError):
            pass
        if performance_fingerprint(path) == before:
            return record
    raise _PerformanceSnapshotChanged("Snapshot changed while reading performance")


def historical_phase_times(directory, strategy, exhaustive=False):
    """Use a completed comparable fresh capture in this workspace, if available."""
    if strategy not in ("standard", "deep", "targeted"):
        return {}
    files = audit_files(directory)
    if not files:
        return {}
    try:
        previous = read_performance(files[0])
        if (previous.get("strategy") != strategy
                or previous.get("mixed_capture_times")
                or (strategy != "standard" and previous.get("detail_strategy")
                    != ("exhaustive" if exhaustive else "adaptive"))):
            return {}
        times = {}
        for row in previous.get("phases", []):
            phase, seconds = row.get("phase"), row.get("seconds")
            if phase in AUDIT_PHASES and type(seconds) in (float, int) and 0 <= seconds <= 864000:
                times[phase] = times.get(phase, 0) + seconds
        required = {"Configuration scopes", "Additional profile types"}
        if strategy != "standard":
            required.add("Profile details")
        return times if required <= times.keys() and sum(times.values()) > 0 else {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def overall_audit_progress(phase, strategy, history, elapsed, phase_elapsed, done, total, phase_eta):
    phases = [p for p in AUDIT_PHASES if strategy != "standard" or p not in DEEP_ONLY_PHASES]
    position = phases.index(phase) if phase in phases else None
    result = {"stage": position + 1 if position is not None else None,
              "stages": len(phases), "overall_percent": None, "overall_eta_seconds": None,
              "estimate_basis": None}
    if position is None or not history or phase not in history:
        return result
    # Use observed throughput in the active phase where available, not its
    # historical duration. Later phases are estimated from the prior capture.
    remaining_here = (phase_eta if phase_eta is not None else
                      0 if total > 0 and done >= total else
                      max(0, history[phase] - phase_elapsed))
    future = sum(history.get(p, 0) for p in phases[position + 1:])
    remaining = remaining_here + future
    if phase != "Saving snapshot":
        remaining = max(1, remaining)
    if elapsed + remaining > 0:
        result.update(overall_percent=min(99.0, round(100 * elapsed / (elapsed + remaining), 1)),
                      overall_eta_seconds=round(remaining),
                      estimate_basis="Previous comparable capture and current phase progress")
    return result


def library_profile_comparison(bundle, module, *, identities=None):
    """Join only exact profile identities; absence of assignments proves nothing."""
    from .central_tool import canonical, field_differences, profile_body
    library = bundle.get("library", {})
    view = library.get("modules", {}).get(module, {})
    if view.get("status") != "list_parsed":
        return {}
    wanted = set(view["profiles"]) if identities is None else set(identities) & view["profiles"].keys()
    assignments = library.get("assignments", {})
    from collections import defaultdict
    indexed_assignments = defaultdict(list)
    for row in assignments.get("rows", []):
        if row.get("profile-type") == module and type(row.get("profile-instance")) in (str, int) and str(row["profile-instance"]) in wanted:
            indexed_assignments[str(row["profile-instance"])].append(row)
    by_identity = {}
    signatures = {}
    for identity, profile in view["profiles"].items():
        if identity not in wanted:
            continue
        matches = indexed_assignments.get(identity, [])
        by_identity[identity] = {"profile": profile_body(profile), "assignments": matches,
                                 "assignment_completeness_verified": False, "local_variants": []}
        signatures[identity] = canonical(by_identity[identity]["profile"])
    for persona, data in bundle["results"].items():
        scope_names = {s["id"]: s.get("name") or s["id"] for s in data["scopes"]}
        for scope in data["modules"].get(module, {}).get("scope_results", []):
            if not scope["review"]["qualified"]:
                continue
            for row in scope["review"]["profiles"]:
                identity = row["identity"]
                if identity not in by_identity or row.get("local") is None:
                    continue
                target = by_identity[identity]
                differences = field_differences(row["local"], target["profile"])
                target["local_variants"].append({"persona": persona, "scope": scope["scope"],
                                                 "scope_name": scope_names.get(scope["scope"], scope["scope"]),
                                                 "classification": "exact_match" if canonical(row["local"]) == signatures[identity]
                                                 else "different_body", "differences": differences})
    return by_identity


def individual_effective_comparison(bundle, persona, left, right, module, identity):
    """Compare direct individual evidence separately, never copy sampled values."""
    from .central_tool import field_differences
    profiles = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
    def read(scope):
        evidence = profiles.get(str(scope), {}).get(module, {}).get(identity, {}).get("effective", {})
        body = evidence.get("profile")
        return evidence.get("status", "not_collected"), body if (
            evidence.get("status") == "identity_observed" and isinstance(body, dict)) else None
    left_status, left_body = read(left)
    right_status, right_body = read(right)
    return {"left_status": left_status, "right_status": right_status,
            "left": left_body, "right": right_body,
            "fields": field_differences(left_body, right_body)
                      if left_body is not None and right_body is not None else None}


def compare_devices(bundle, persona, left, right, module=None):
    """Compare collection bodies and independent individual evidence within one capture."""
    from .central_tool import field_differences, profile_body
    entry = bundle["results"].get(persona)
    if entry is None or left == right:
        raise ValueError("Select two distinct devices of the same function")
    devices = {s["id"] for s in entry["scopes"] if s["kind"] == "device"}
    if left not in devices or right not in devices:
        raise ValueError("Unknown device")
    results = []
    for name, data in sorted(entry["modules"].items()):
        if module and name != module:
            continue
        # Port IDs are device-specific. Expose them only on explicit selection.
        if not module and name in {"ethernet-interfaces", "vlan-interfaces", "portchannels"}:
            continue
        from .standard_evidence import conflicting_profiles
        records = [[row.get("effective_view", {}) for row in data["scope_results"] if row["scope"] == sid]
                   for sid in (left, right)]
        views = [items[0] if len(items) == 1 else {} for items in records]
        views = [v if v.get("pagination_status") in (None, "complete", "pagination_exhausted")
                 else {**v, "count_confirmed": False} for v in views]
        profiles = [v.get("profiles", {}) if v.get("status") == "list_parsed" else {} for v in views]
        counts = [v.get("status") == "list_parsed" and v.get("count_confirmed") is True for v in views]
        direct = (bundle.get("keyed_profile_details") or {}).get("profiles", {}).get(persona, {})
        positives = [{identity for identity, sides in direct.get(sid, {}).get(name, {}).items()
                      if sides.get("effective", {}).get("status") == "identity_observed"
                      and isinstance(sides["effective"].get("profile"), dict)} for sid in (left, right)]
        conflicts = [conflicting_profiles(bundle, persona, name, sid, v) for sid, v in zip((left, right), views)]
        diffs = []
        qualified_differences = 0
        unqualified = not all(counts) or any(v.get("status") != "list_parsed" for v in views)
        for identity in sorted(set(profiles[0]) | set(profiles[1]) | positives[0] | positives[1]):
            raw_a, raw_b = [p.get(identity) for p in profiles]
            bodies = [profile_body(v) if isinstance(v, dict) else None for v in (raw_a, raw_b)]
            detail = individual_effective_comparison(bundle, persona, left, right, name, identity)
            states = ["individual_conflict" if identity in conflict else "ambiguous_collection" if len(items) > 1
                      else "observed" if body is not None else "individual_only" if identity in positive
                      else "count_confirmed_absent" if counted else "unqualified"
                      for conflict, items, body, positive, counted in zip(conflicts, records, bodies, positives, counts)]
            evidence = {"left_state": states[0], "right_state": states[1],
                        "left_conflict": conflicts[0].get(identity), "right_conflict": conflicts[1].get(identity)}
            row = {"identity": identity, "left": bodies[0], "right": bodies[1], "presence": evidence}
            if any(state in ("individual_conflict", "ambiguous_collection", "individual_only", "unqualified") for state in states):
                row["status"] = "individual_evidence_conflict" if "individual_conflict" in states else "presence_unqualified"
                unqualified = True
                if detail["left"] is not None or detail["right"] is not None:
                    row["individual"] = detail
                diffs.append(row)
                continue
            if states[0] != states[1]:
                row["status"] = "left_only" if states[0] == "observed" else "right_only"
                qualified_differences += 1
                diffs.append(row)
            elif states[0] == "observed":
                fields = field_differences(*bodies)
                if fields:
                    row.update(status="different", fields=fields)
                    qualified_differences += 1
                    if detail["left_status"] != "not_collected" or detail["right_status"] != "not_collected":
                        row["individual"] = detail
                    diffs.append(row)
        comparison_status = "different" if qualified_differences else "unqualified" if unqualified else "exact_match"
        results.append({"module": name, "status": comparison_status, "differences": diffs,
                        "left_collection_status": views[0].get("status", "not_collected"),
                        "right_collection_status": views[1].get("status", "not_collected"),
                        "left_count_confirmed": counts[0], "right_count_confirmed": counts[1],
                        "left_collection_records": len(records[0]), "right_collection_records": len(records[1]),
                        "unqualified_evidence": unqualified})
    return results


class Workspace:
    def __init__(self, directory, refresh=None):
        self.directory = Path(directory).resolve(strict=True)
        if not self.directory.is_dir():
            raise ValueError("Workspace must be a directory")
        self.token = secrets.token_urlsafe(32)
        self.csrf = secrets.token_urlsafe(32)
        self.refresh = refresh
        self.lock = threading.Lock()
        self.connection_test_active=False
        # Keep at most one reviewed snapshot per local workspace. Separate
        # this lock from progress reporting so expensive parsing never blocks
        # the collection status endpoint.
        self.snapshot_lock = threading.Lock()
        self._reviewed_snapshot = None
        self._overview_snapshot = None
        self._reviewed_saved_summary = None
        self._advanced_snapshot = None
        self._consolidation_snapshot = None
        self._assessment_snapshot = None
        self._identity_snapshot = None
        self._policy_snapshots = {}
        self._assignment_snapshot = None
        self._drift_snapshot = None
        self._optimization_worklist = None
        self._vlan_summary = None
        self._coverage_qualification_matrix = None
        self._configuration_search_index = None
        self._configuration_search_pages = {}
        self.state = "idle"
        self.phase = ""
        self.detail = ""
        self.done = 0
        self.total = 0
        self.started = None
        self.phase_started = None
        self.phase_start_count = 0
        self.phase_history = []
        self.finished = None
        self.snapshot = None
        self.collection_strategy = None
        self.historical_times = {}
        self.live_modules = {}

    def publish_module_preview(self, persona, module, data, scopes):
        """Retain read-only structured evidence only for the active capture."""
        with self.lock:
            if self.state == "running":
                self.live_modules[(persona, module)] = (data, scopes)

    def update_progress(self, phase, done, total, detail):
        with self.lock:
            now = time.monotonic()
            if phase != self.phase or done < self.done or (self.total != total and self.total > 0):
                if self.phase_started is not None:
                    self.phase_history.append({"phase": self.phase, "done": self.done,
                                               "total": self.total, "seconds": round(now - self.phase_started, 1)})
                self.phase_started = now
                self.phase_start_count = done
            elif self.phase_started is None:
                self.phase_started = now
                self.phase_start_count = done
            self.phase = phase
            self.done = done
            self.total = total
            self.detail = detail

    def status(self):
        with self.lock:
            now = self.finished if self.finished is not None else time.monotonic()
            elapsed = now - self.started if self.started is not None else 0
            phase_elapsed = now - self.phase_started if self.phase_started is not None else 0
            completed = max(0, self.done - self.phase_start_count)
            rate = completed / phase_elapsed if phase_elapsed > 0 and completed > 0 else None
            eta = round((self.total - self.done) / rate) if (self.state == "running" and rate
                    and completed >= 10 and phase_elapsed >= 10 and self.total > self.done) else None
            overall = overall_audit_progress(self.phase, self.collection_strategy, self.historical_times,
                                             elapsed, phase_elapsed, self.done, self.total, eta)
            if self.state == "complete":
                overall.update(overall_percent=100, overall_eta_seconds=0)
            return {**overall, "phase_elapsed": int(phase_elapsed), "phase_items_per_second": round(rate, 2) if rate else None,
                    "phase_eta_seconds": eta, "phase_history": list(self.phase_history),
                    "state": "failed" if self.state.startswith("failed") else self.state,
                    "message": self.state, "phase": self.phase, "detail": self.detail,
                    "done": self.done, "total": self.total, "elapsed": int(elapsed),
                    "snapshot": self.snapshot, "live_module_count": len(self.live_modules)}

    def test_connection(self,client_id,client_secret,region):
        with self.lock:
            if self.state=="running" or self.connection_test_active:return None
            self.connection_test_active=True
        try:
            return credential_connection_test(client_id,client_secret,region)
        finally:
            with self.lock:self.connection_test_active=False

    def start_refresh(self, one_shot=None, *, checkpoint_path=None, tenant_name=None):
        label = tenant_label(tenant_name)
        with self.lock:
            refresh = one_shot if one_shot is not None else self.refresh
            if refresh is None or self.state == "running" or self.connection_test_active:
                return False
            self.state = "running"
            self.phase = "Connection"
            self.detail = "Starting read-only audit"
            self.done = self.total = 0
            self.started = time.monotonic()
            self.phase_started = self.started
            self.phase_start_count = 0
            self.phase_history = []
            self.finished = None
            self.snapshot = None
            self.collection_strategy = getattr(refresh, "collection_strategy", None)
            self.historical_times = {}
            self.live_modules = {}
        def run():
            try:
                from .central_tool import write_private
                if not getattr(refresh, "resumed", False):
                    times = historical_phase_times(self.directory, self.collection_strategy,
                                                   getattr(refresh, "exhaustive_details", False))
                    with self.lock:
                        self.historical_times = times
                kwargs = {"progress": self.update_progress}
                if getattr(refresh, "supports_module_preview", False):
                    kwargs["module_completed"] = self.publish_module_preview
                bundle = refresh(**kwargs)
                verified_label = verify_workspace_identity(self.directory, bundle)
                # Use the same verified capture, not a second filesystem
                # lookup that might resolve a different snapshot.
                saved_label = tenant_label(verified_label) if tenant_name is None else label
                if saved_label:
                    bundle["tenant_name"] = saved_label
                    bundle["tenant_name_source"] = "operator_label"
                self.update_progress("Saving snapshot", 0, 0, "Publishing the completed audit")
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
                target = self.directory / snapshot_filename(stamp, saved_label)
                temporary = target.with_suffix(".partial")
                try:
                    with self.lock:
                        bundle["collection_timing"] = {
                            "elapsed_before_save_seconds": round(time.monotonic() - self.started, 1),
                            "phases": list(self.phase_history)}
                    write_private(temporary, bundle, compact=True)
                    os.replace(temporary, target)
                    # The optional performance index is built lazily from
                    # the persisted descriptor, not from this in-memory bundle.
                finally:
                    temporary.unlink(missing_ok=True)
                if checkpoint_path is not None:
                    from .collection_checkpoint import mark_complete
                    mark_complete(checkpoint_path)
                state = "complete"
                snapshot = target.name
            except Exception as exc:
                snapshot = None
                # Expose only a known HTTP status, never arbitrary exception data.
                from .central_tool import APIError
                if isinstance(exc, WorkspaceIdentityError):
                    state = "failed; workspace identity not established; use a separate customer directory"
                elif isinstance(exc, APIError):
                    stage = "OAuth" if str(exc).startswith("OAuth:") else "Central API"
                    state = f"failed; {stage} returned HTTP {exc.status}"
                else:
                    state = "failed; check local configuration and API access"
            with self.lock:
                self.state = state
                self.live_modules = {}
                self.finished = time.monotonic()
                if self.phase_started is not None:
                    self.phase_history.append({"phase": self.phase, "done": self.done, "total": self.total,
                                               "seconds": round(self.finished - self.phase_started, 1)})
                self.phase_started = self.finished
                self.phase_start_count = 0
                self.snapshot = snapshot
                self.phase = "Complete" if state == "complete" else "Failed"
                self.detail = "Snapshot saved" if state == "complete" else state
                self.done = self.total = 0
        threading.Thread(target=run, daemon=True).start()
        return True

    def reviewed_snapshot(self, name):
        """Load and review one unchanged private capture per workspace.

        Returned bundles are shared read-only by the rendering functions.
        Never cache failed loads or reuse evidence after a file replacement.
        """
        from .central_tool import refresh_configuration_review
        with self.snapshot_lock:
            before = snapshot_fingerprint(self.directory, name)
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[0] == before:
                return self._reviewed_snapshot[1]
            self._clear_reviewed_snapshot()
            saved = read_audit(self.directory, name)
            try:
                summary = self._saved_snapshot_summary(saved)
                bundle = refresh_configuration_review(saved)
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise SnapshotReadError(name, "The snapshot has missing or invalid configuration evidence.") from exc
            if before != snapshot_fingerprint(self.directory, name):
                raise ValueError("Snapshot changed while loading; open it again")
            self._reviewed_snapshot = (before, bundle)
            self._reviewed_saved_summary = summary
            return bundle

    def _clear_reviewed_snapshot(self):
        """Release the active bundle and all derived caches under snapshot_lock."""
        self._reviewed_snapshot = None
        self._reviewed_saved_summary = None
        self._advanced_snapshot = None
        self._consolidation_snapshot = None
        self._assessment_snapshot = None
        self._identity_snapshot = None
        self._policy_snapshots = {}
        self._assignment_snapshot = None
        self._drift_snapshot = None
        self._optimization_worklist = None
        self._vlan_summary = None
        self._coverage_qualification_matrix = None
        self._configuration_search_index = None
        self._configuration_search_pages.clear()

    @staticmethod
    def _saved_snapshot_summary(bundle):
        """Compute dashboard coverage from saved, not reinterpreted, evidence."""
        from .consolidation import scope_selector_key
        coverage = module_coverage(bundle)
        devices, scopes = set(), set()
        for entry in bundle["results"].values():
            for record in entry["scopes"]:
                sid = scope_selector_key(record.get("id"))
                if sid is not None:
                    (devices if record["kind"] == "device" else scopes).add(sid)
        library = (bundle.get("library") or {}).get("modules", {})
        complete_structure = all(
            {"scope_kind", "local_view", "effective_view"} <= scope.keys()
            for entry in bundle["results"].values() for data in entry["modules"].values()
            for scope in data["scope_results"])
        return {"device_count": len(devices), "scope_count": len(scopes),
                "library_count": sum(len(v["profiles"]) for v in library.values() if v["status"] == "list_parsed"),
                "coverage_count": len(coverage),
                "qualified_count": sum(r["status"] == "qualified" for r in coverage),
                "tenant_name": bundle.get("tenant_name"),
                "captured_at": bundle.get("captured_at", "unknown"),
                "findings_available": complete_structure, "counts": {}}

    def advanced_snapshot(self, bundle):
        """Share read-only engineering evidence for the active reviewed capture.

        Only cache results tied to the exact currently loaded bundle. Requests
        already rendering an older capture may finish but cannot replace this
        cache or retain another full snapshot.
        """
        from .advanced_review import advanced_analysis
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._advanced_snapshot is None:
                    self._advanced_snapshot = advanced_analysis(bundle)
                return self._advanced_snapshot
        return advanced_analysis(bundle)

    def consolidation_snapshot(self, bundle):
        """Cache base recommendations for the active reviewed capture.

        Callers may enrich top-level finding copies, but nested evidence must
        remain read-only, as for the reviewed bundle and engineering cache.
        """
        from .consolidation import profile_recommendations
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._consolidation_snapshot is None:
                    self._consolidation_snapshot = profile_recommendations(bundle)
                return self._consolidation_snapshot
        return profile_recommendations(bundle)

    def assignment_snapshot(self, bundle):
        """Reuse the unfiltered assignment analysis for the exact active capture."""
        from .assignment_review import assignment_review
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._assignment_snapshot is None:
                    self._assignment_snapshot = assignment_review(bundle)
                return self._assignment_snapshot
        return assignment_review(bundle)

    def identity_snapshot(self, bundle):
        """Reuse exact collision groups for the active capture only."""
        from .identity_review import identity_collisions
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._identity_snapshot is None:
                    self._identity_snapshot = identity_collisions(bundle)
                return self._identity_snapshot
        return identity_collisions(bundle)

    def policy_snapshot(self, bundle, kind):
        """Share derived policy evidence only for the active immutable capture."""
        from .policy_variants import policy_variants
        from .policy_rule_review import policy_rule_groups
        from .policy_sequence_review import policy_sequence_reviews
        compute = {"variants": policy_variants, "rules": policy_rule_groups,
                   "sequences": policy_sequence_reviews}[kind]
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if kind not in self._policy_snapshots:
                    self._policy_snapshots[kind] = compute(bundle)
                return self._policy_snapshots[kind]
        return compute(bundle)

    def assessment_snapshot(self, bundle):
        """Reuse aggregate assessment only for the exact active capture."""
        from .assessment_review import assessment
        findings = self.consolidation_snapshot(bundle)
        engineering = self.advanced_snapshot(bundle)
        assignments = self.assignment_snapshot(bundle)
        collisions = self.identity_snapshot(bundle)
        policy = {kind: self.policy_snapshot(bundle, kind) for kind in ('variants', 'rules', 'sequences')}
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._assessment_snapshot is None:
                    self._assessment_snapshot = assessment(bundle, findings=findings, engineering=engineering, assignments=assignments, collisions=collisions, **policy)
                return self._assessment_snapshot
        return assessment(bundle, findings=findings, engineering=engineering, assignments=assignments, collisions=collisions, **policy)

    def drift_snapshot(self, name, bundle, previous):
        """Cache one derived comparison, bound to both unchanged capture files."""
        from .configuration_history import configuration_drift
        from .drift_review import drift_groups
        from .central_tool import refresh_configuration_review, canonical
        import hashlib
        with self.snapshot_lock:
            paths = {p.name: p for p in audit_files(self.directory)}
            def fingerprint(selected):
                path = paths.get(selected)
                if path is None or path.is_symlink():
                    raise ValueError("Unknown snapshot")
                stat = path.stat()
                return (path.name, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            key = (fingerprint(name), fingerprint(previous))
            if (self._reviewed_snapshot is None or self._reviewed_snapshot[0] != key[0]
                    or self._reviewed_snapshot[1] is not bundle):
                raise ValueError("Current snapshot changed; reopen comparison")
            if self._drift_snapshot is not None and self._drift_snapshot[0] == key:
                return self._drift_snapshot[1:]
            self._drift_snapshot = None
            before = refresh_configuration_review(read_audit(self.directory, previous))
            result = configuration_drift(before, bundle, confirmed=True)
            result["profile_change_groups"] = drift_groups(result["records"], bundle)
            if (fingerprint(name), fingerprint(previous)) != key:
                raise ValueError("Snapshot changed during comparison")
            binding = hashlib.sha256(canonical(key).encode()).hexdigest()
            # Retain the derived report, not a second full reviewed snapshot.
            self._drift_snapshot = (key, result, binding)
            return result, binding

    def optimization_worklist(self, bundle):
        """Reuse finding rows; local disposition records are always read separately."""
        from .optimization_worklist import optimization_worklist
        findings = self.consolidation_snapshot(bundle)
        engineering = self.advanced_snapshot(bundle)
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._optimization_worklist is None:
                    self._optimization_worklist = optimization_worklist(bundle, findings, engineering)
                return self._optimization_worklist
        return optimization_worklist(bundle, findings, engineering)

    def configuration_search_index(self, bundle, *, build=True):
        """Cache bounded search preprocessing only for the active capture."""
        from .configuration_search import build_search_index
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._configuration_search_index is None:
                    if not build:
                        return None
                    # Tuple also remembers a rejected (oversized) index.
                    diagnostics = {}
                    self._configuration_search_index = (build_search_index(bundle, diagnostics=diagnostics), diagnostics)
                return self._configuration_search_index[0]
        return None

    def configuration_search_page(self, bundle, query, *, grouped=False, module="", persona="",
                                  scope=None, offset=0, group=""):
        """Reuse exact, bounded result pages even when indexing falls back."""
        from .configuration_search import grouped_search, search_configuration
        from .central_tool import canonical
        key = (query, grouped, module, persona, scope, offset, group)
        def active():
            return self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle
        with self.snapshot_lock:
            if active() and key in self._configuration_search_pages:
                result = self._configuration_search_pages.pop(key)
                self._configuration_search_pages[key] = result
                return result
        # A device or exact scope search should not pay the cost of building
        # a tenant-wide index on its first visit. Reuse the index if available;
        # otherwise use the existing exact scope-filtered streaming path.
        index = self.configuration_search_index(bundle, build=scope is None)
        kwargs = dict(module=module, persona=persona, scope=scope, offset=offset, index=index)
        result = (grouped_search(bundle, query, **kwargs) if grouped
                  else search_configuration(bundle, query, group=group, **kwargs))
        # Limit both entry count and individual serialized payload. Oversized
        # pages remain fully accessible; they simply are not cached.
        if len(canonical(result).encode("utf-8")) <= 1_000_000:
            with self.snapshot_lock:
                if active():
                    self._configuration_search_pages.pop(key, None)
                    self._configuration_search_pages[key] = result
                    while len(self._configuration_search_pages) > 8:
                        self._configuration_search_pages.pop(next(iter(self._configuration_search_pages)))
        return result

    def configuration_search_diagnostics(self, bundle):
        with self.snapshot_lock:
            if (self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle
                    and self._configuration_search_index is not None):
                return dict(self._configuration_search_index[1])
        return {"status": "not_built"}

    def coverage_qualification_matrix(self, bundle):
        """Reuse only filter-independent counts for the active exact capture."""
        from .coverage_diagnostics import structured_qualification_matrix
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._coverage_qualification_matrix is None:
                    self._coverage_qualification_matrix = structured_qualification_matrix(bundle)
                return self._coverage_qualification_matrix
        return structured_qualification_matrix(bundle)

    def vlan_summary(self, bundle):
        """Reuse snapshot-wide aggregate diagnostics for filtered override views."""
        from .central_tool import vlan_evidence_summary
        with self.snapshot_lock:
            if self._reviewed_snapshot is not None and self._reviewed_snapshot[1] is bundle:
                if self._vlan_summary is None:
                    self._vlan_summary = vlan_evidence_summary(bundle)
                return self._vlan_summary
        return vlan_evidence_summary(bundle)

    def nav(self, snapshot=None):
        nav = navigation("/" + self.token + "/", snapshot)
        if getattr(self, "customer_hub", None):
            nav = f'<div class="nav-group"><span>Customer: {e(self.directory.name)}</span><a data-nav="Customer workspaces" href="{e(self.customer_hub)}">Switch customer workspace</a></div>' + nav
        return nav

    def snapshot_overview(self, name):
        """Share one reviewed capture and a small saved-evidence dashboard summary."""
        from .consolidation import profile_recommendations
        from collections import Counter
        from .central_tool import refresh_configuration_review
        with self.snapshot_lock:
            before = snapshot_fingerprint(self.directory, name)
            if self._overview_snapshot is not None and self._overview_snapshot[0] == before:
                return self._overview_snapshot[1]
            self._overview_snapshot = None
            active = self._reviewed_snapshot is not None and self._reviewed_snapshot[0] == before
            if active and self._reviewed_saved_summary is not None:
                summary = dict(self._reviewed_saved_summary)
                reviewed = self._reviewed_snapshot[1]
            else:
                # Dashboard opens this capture as the active selection, not a
                # second large snapshot. Keep saved coverage before reparsing.
                self._clear_reviewed_snapshot()
                saved = read_audit(self.directory, name)
                try:
                    summary = self._saved_snapshot_summary(saved)
                    reviewed = refresh_configuration_review(saved) if summary["findings_available"] else None
                except (KeyError, TypeError, ValueError, AttributeError) as exc:
                    raise SnapshotReadError(name, "The snapshot has missing or invalid configuration evidence.") from exc
            if summary["findings_available"]:
                findings = (self._consolidation_snapshot if active and self._consolidation_snapshot is not None
                            else profile_recommendations(reviewed))
                summary["counts"] = dict(Counter(f["action"] for f in findings))
            if before != snapshot_fingerprint(self.directory, name):
                raise ValueError("Snapshot changed while loading; open it again")
            if summary["findings_available"]:
                self._reviewed_snapshot = (before, reviewed)
                self._reviewed_saved_summary = {**summary, "counts": {}}
                self._consolidation_snapshot = findings
            self._overview_snapshot = (before, summary)
            return summary

    def home(self, query=None):
        root = "/" + self.token + "/"
        files = audit_files(self.directory)
        name = (query or {}).get("snapshot", files[0].name if files else None)
        bundle = self.snapshot_overview(name) if name else None
        status = self.status()
        state = status["state"]
        from .central_tool import EU_REGIONS
        disabled = " disabled" if state == "running" else ""
        name_label = tenant_label(bundle.get("tenant_name")) if bundle else ""
        hidden = f'<input type="hidden" name="csrf" value="{e(self.csrf)}">'
        from .collection_checkpoint import available_checkpoints
        checkpoints = available_checkpoints(self.directory) if state != "running" else []
        checkpoint_options = options([("", "New collection (resumable)") , ("fresh", "New collection without checkpoint")] + [(v["name"], "Resume " + v["created_at"] + " (" + str(v["pairs"]) + " saved scope pairs)") for v in checkpoints])
        connection_context = f'<input type="hidden" name="return_snapshot" value="{e(name)}">' if name else ""
        # Leave no enabled default submitter for Enter in the input fields.
        # The two visible submit buttons retain native keyboard activation.
        refresh = (f'<form class="connection-form" method="post" action="{root}credentials" autocomplete="off">' + hidden + connection_context +
                   '<input type="submit" disabled hidden>'
                   '<label>API region<select name="region">'
                   + options([("", "Detect EU region")] + [(r, urlsplit(r).hostname.split(".")[0].upper()) for r in EU_REGIONS])
                   + '</select></label><label>Client ID<input name="client_id" type="text" required maxlength="1024" autocomplete="off"></label>'
                   '<label>Client secret<input name="client_secret" type="password" required maxlength="4096" autocomplete="new-password" aria-describedby="connection-action-help"></label>'
                   f'<label>Tenant name (optional)<input name="tenant_name" type="text" maxlength="100" value="{e(name_label)}" placeholder="Customer or tenant name"></label>'
                   '<label>Collection depth<select name="depth"><option value="deep">Deep catalog (optimized individual verification)</option><option value="fast">Fast catalog (observed modules; limited discovery)</option><option value="exhaustive">Deep catalog (exhaustive individual verification)</option><option value="standard">Standard (observed functions and Global)</option></select></label>'
                   '<label>Collection recovery<select name="checkpoint">' + checkpoint_options + '</select></label>'
                   f'<button type="submit"{disabled}>Connect and refresh</button> '
                   f'<button type="submit" class="quiet" data-test-connection formaction="{root}test-connection"{disabled}>Test connection only</button></form>'
                   '<p><small id="connection-action-help">Choose an action to continue.</small></p>'
                   '<p><small>Connection test uses the same regional inventory probe without collecting or saving a configuration snapshot.</small></p>'
                   '<p><small>Deep collection can take substantially longer on large tenants. API coverage gaps and rejected reads remain visible.</small></p>'
                   '<p><small>Resume only an interrupted collection with the same tenant, depth and inventory. Resumed evidence has mixed capture times; use a fresh collection for change verification.</small></p>'
                   '<p><small>Use a separate directory per customer. Existing captures require matching region, Global scope and overlapping device serial evidence before collecting configuration.</small></p>'
                   '<p><small>Credentials are used only for this audit, in process memory. '
                   'They are not saved or returned by the application. Decline browser password-saving prompts.</small></p>')
        if self.refresh is not None:
            refresh += (f'<form method="post" action="{root}refresh">' + hidden + '<button type="submit"'
                       + (" disabled" if state == "running" else "")
                       + ">Refresh using environment credentials</button></form>")
        title = {"idle": "Ready to connect", "running": "Audit in progress",
                 "complete": "Audit complete", "failed": "Audit failed"}[state]
        snapshot_link = ""
        if status["snapshot"]:
            href = root + "report?" + urlencode({"snapshot": status["snapshot"]})
            advisor = root + "advisor?" + urlencode({"snapshot": status["snapshot"]})
            snapshot_link = f'<p><a href="{e(advisor)}">Review consolidation recommendations</a> · <a href="{e(href)}">Open new configuration snapshot</a></p>'
        progress_html = (
            f'<div class="audit-state" id="audit-state" data-state="{e(state)}" data-status-url="{root}status">'
            f'<h3 id="audit-title" role="status">{e(title)}</h3>'
            '<div id="audit-overall" hidden><h4>Overall audit progress</h4>'
            '<progress id="audit-overall-progress" max="100"></progress>'
            '<p id="audit-overall-count"></p><p id="audit-overall-estimate" class="muted"></p></div>'
            '<h4>Current phase</h4>'
            f'<p id="audit-detail">{e(status["phase"])} {e(status["detail"])}</p>'
            f'<progress id="audit-progress" max="{max(1, status["total"])}"'
            + (f' value="{status["done"]}"' if status["total"] else "")
            + ("" if state == "running" else " hidden")
            + f'></progress><p id="audit-count">{status["done"]}/{status["total"]} · {status["elapsed"]}s total elapsed</p>'
            + f'<p id="audit-live-preview"{" hidden" if not status["live_module_count"] else ""}><a href="{root}live">Browse collected modules</a> <span id="audit-live-count">{status["live_module_count"]} ready</span></p>'
            + '<p id="audit-rate" class="muted"></p><details id="audit-history"><summary>Completed phases</summary><ul id="audit-phases"></ul></details>'
            + snapshot_link + f'<p><a href="{root}performance">Collection performance history</a></p></div>')
        script = """
<script>
const panel=document.getElementById('audit-state');
const title=document.getElementById('audit-title');
const detail=document.getElementById('audit-detail');
const bar=document.getElementById('audit-progress');
const count=document.getElementById('audit-count');
const rate=document.getElementById('audit-rate');
const history=document.getElementById('audit-phases');
const overall=document.getElementById('audit-overall');
const overallBar=document.getElementById('audit-overall-progress');
const overallCount=document.getElementById('audit-overall-count');
const overallEstimate=document.getElementById('audit-overall-estimate');
const livePreview=document.getElementById('audit-live-preview');
const liveCount=document.getElementById('audit-live-count');
function duration(seconds){
  const s=Math.max(0,Math.round(seconds));
  return (s>=3600?Math.floor(s/3600)+'h ':'')+(s>=60?Math.floor((s%3600)/60)+'m ':'')+(s%60)+'s';
}
for(const form of document.querySelectorAll('form[method=post]')){
  form.addEventListener('submit',event=>{
    if(event.submitter?.hasAttribute('data-test-connection')){
      title.textContent='Testing connection…';
      detail.textContent='No snapshot will be collected.';
      panel.dataset.state='testing';
      bar.hidden=true;count.hidden=true;
    }else{
      title.textContent='Connecting to Central…';
      detail.textContent='Starting audit. Please keep the local application open.';
      panel.dataset.state='running';
      bar.hidden=false;bar.removeAttribute('value');
    }
    for(const button of document.querySelectorAll('form[method=post] button'))button.disabled=true;
  });
}
async function poll(){
  try {
    const response=await fetch(panel.dataset.statusUrl,{cache:'no-store',credentials:'same-origin'});
    if(!response.ok)throw Error('Status unavailable');
    const state=await response.json();
    if(state.state!=='running'){location.reload();return;}
    title.textContent='Audit in progress';
    detail.textContent=[state.phase,state.detail].filter(Boolean).join(' · ');
    overall.hidden=false;
    livePreview.hidden=state.live_module_count===0;
    liveCount.textContent=state.live_module_count+' ready';
    if(state.overall_percent!==null){
      overallBar.value=state.overall_percent;
      overallCount.textContent='Approximately '+state.overall_percent.toFixed(1)+'% · '+duration(state.elapsed)+' elapsed · '+duration(state.overall_eta_seconds)+' remaining';
      overallEstimate.textContent=state.estimate_basis+'. Conditional phases and changing API latency may alter the estimate.';
    }else{
      overallBar.removeAttribute('value');
      overallCount.textContent=duration(state.elapsed)+' elapsed';
      overallEstimate.textContent='Overall time estimate unavailable until a comparable completed capture is available. Current phase progress is shown below.';
    }
    if(state.stage!==null)overallEstimate.textContent+=' · Stage '+state.stage+' of '+state.stages+' (some stages are conditional)';
    bar.hidden=false;
    if(state.total>0){bar.max=state.total;bar.value=state.done;}
    else{bar.removeAttribute('value');}
    count.textContent=(state.total>0?state.done.toLocaleString()+'/'+state.total.toLocaleString()+' · '+(100*state.done/state.total).toFixed(1)+'% · ':'')+duration(state.elapsed)+' total elapsed';
    rate.textContent=duration(state.phase_elapsed)+' in this phase'+
      (state.phase_items_per_second!==null?' · '+state.phase_items_per_second.toFixed(2)+' items/s':'')+
      (state.phase_eta_seconds!==null?' · approximately '+duration(state.phase_eta_seconds)+' remaining in this phase':'');
    history.replaceChildren(...state.phase_history.map(p=>{
      const li=document.createElement('li');li.textContent=p.phase+' · '+duration(p.seconds)+(p.total?' · '+p.done+'/'+p.total:'');return li;
    }));
  } catch(error) {
    detail.textContent='Unable to reach the local status endpoint. Retrying…';
  }
  setTimeout(poll,1000);
}
if(panel.dataset.state==='running')poll();
</script>"""
        summary = ""
        launcher = ""
        if bundle:
            coverage_count = bundle["coverage_count"]
            qualified = bundle["qualified_count"]
            summary = metrics([("Devices", bundle["device_count"], "Captured inventory", root+"scopes?"+urlencode({"snapshot":name,"kind":"device"})),
                               ("Configuration scopes", bundle["scope_count"], "Browse membership evidence", root+"scopes?"+urlencode({"snapshot":name,"mode":"membership"})),
                               ("Library profiles", bundle["library_count"], "Observed definitions", root+"library?"+urlencode({"snapshot":name}))])
            summary = summary
            launcher = tool_launcher(root,name)
            from collections import Counter
            counts = Counter(bundle["counts"])
            opportunities = counts["remove_override"] + counts["promote_local"] + counts["reuse_library"]
            advisor_href = root + "advisor?" + urlencode({"snapshot": name})
            coverage_href = root + "coverage?" + urlencode({"snapshot": name})
            if not bundle["findings_available"]:
                summary += '<section><h2>Consolidation analysis unavailable</h2><p>This snapshot lacks the saved configuration evidence needed for review. Collect a new snapshot to calculate recommendations.</p></section>'
            else:
                from .workspace_ui import icon
                categories = (("remove_override", "Matching Global profiles", "Review lower-scope copies"),
                              ("promote_local", "Repeated local profiles", "Consolidate repeated definitions"),
                              ("reuse_library", "Matching Library profiles", "Reuse an existing definition"))
                breakdown = "".join(
                    f'<a class="opportunity-row" href="{e(advisor_href + "&finding=" + key)}">'
                    f'<div><strong>{e(label)}</strong><small>{e(description)}</small></div>'
                    f'<div class="opportunity-meter"><span style="width:{100 * counts[key] / max(1, opportunities):.2f}%"></span></div>'
                    f'<b>{counts[key]}</b>{icon("chevron")}</a>'
                    for key, label, description in categories)
                gap = coverage_count - qualified
                summary += (f'<div class="overview-layout"><section class="overview-focus"><div class="focus-lead">'
                           '<div class="focus-kicker">' + icon("advisor") + ' Consolidation opportunities</div>'
                           f'<div class="focus-number">{opportunities}</div>'
                           '<h2>Review consolidation</h2>'
                           '<p>Captured opportunities for review, not approved changes.</p>'
                           f'<a class="button primary" href="{e(advisor_href)}">Review opportunities {icon("arrow")}</a></div>'
                           '<div class="overview-breakdown"><h3>Review by recommendation</h3>' + breakdown + '</div></section>'
                           '<section class="coverage-focus"><div class="focus-kicker">' + icon("coverage") + ' Data readiness</div>'
                           f'<div class="coverage-number">{qualified}<small> / {coverage_count}</small></div>'
                           '<h3>Fully qualified module reads</h3>'
                           f'<div class="coverage-meter" role="img" aria-label="{qualified} of {coverage_count} module reads fully qualified">'
                           f'<span style="width:{100 * qualified / max(1, coverage_count):.2f}%"></span></div>'
                           f'<p>{gap} incomplete or unavailable module reads.</p><a href="{e(coverage_href)}">Inspect coverage {icon("arrow")}</a></section></div>'
)
        else:
            summary = '<section><h2>Saved snapshots</h2><p>No snapshots yet. Connect to Central to start a read-only configuration audit.</p></section>'
        picker = snapshot_picker(root, "", files, name) if files else ""
        capture_note = (f'<p class="muted capture-context">Captured: {e(bundle.get("captured_at", "unknown"))} · Saved snapshots: {len(files)}</p>' if bundle else "")
        # The connection form is secondary once an audit is available. Keep
        # active/failed progress visible and never store credentials.
        connection = (f'<section><details class="connection-details"{" open" if not bundle or state in ("running", "failed", "complete") else ""}>'
                      f'<summary>Collect a new snapshot</summary>{progress_html}{refresh}'
                      '<p class="note">Use a separate workspace directory for each customer. Tenant identity is not independently verified.</p></details></section>')
        # Keep common tasks, named findings and the open toolbox ahead of secondary metrics.
        overview = intro("Overview", "", picker) + capture_note
        if bundle:
            tasks = (
                ("What is configured on a device?", "Open a switch, AP or gateway and see its settings.", "scopes", {"kind": "device"}),
                ("Where is a VLAN used?", "See which devices have it, what refers to it and what protects it.", "scopes", {"mode": "vlan-lifecycle"}),
                ("Which device overrides can go?", "Compare local settings with the inherited standard.", "overrides", {}),
                ("How do two devices differ?", "Pick two devices and see only the settings that differ.", "compare", {}),
                ("Which policy rules match this traffic?", "Pick two roles and a port to see the matching rules.", "advanced", {"workflow": "flow"}),
                ("What should I clean up?", "Find repeated profiles that could become one shared profile.", "advisor", {}),
            )
            task_html = (f'<section class="maintenance-tasks"><h2>What do you want to know?</h2>'
                f'<form class="quick-find" method="get" action="{e(root + "report")}" role="search"><input type="hidden" name="snapshot" value="{e(name)}">'
                '<input type="hidden" name="mode" value="entities"><label><span class="sr-only">Find a device, VLAN, role or profile</span>'
                '<input type="search" name="q" maxlength="200" placeholder="Find a device, VLAN, role or profile" required></label><button type="submit">Find</button></form>'
                '<div class="maintenance-task-grid">' + "".join(
                f'<a class="maintenance-task" href="{e(root + route + "?" + urlencode({"snapshot": name, **params}))}"><strong>{e(title)}</strong><span>{e(detail)}</span></a>'
                for title, detail, route, params in tasks) + '</div></section>')
            findings_html = ""
            if bundle["findings_available"]:
                reviewed = self.reviewed_snapshot(name)
                rows = []
                categories = {"remove_override": "Redundant override review", "promote_local": "Repeated local profiles",
                              "reuse_library": "Reuse Library profile", "duplicates": "Duplicate Library names",
                              "ports": "Repeated port settings"}
                findings_by_id = {item["id"]: item for item in self.consolidation_snapshot(reviewed)}
                for row in self.optimization_worklist(reviewed)[:8]:
                    href = root + row["route"] + "?" + urlencode({"snapshot": name, **row["params"]})
                    context = module_label(row["module"]) + " / " + persona_label(row["persona"])
                    finding = findings_by_id.get(row["params"].get("group"), {})
                    comparison = ""
                    if finding.get("local") is not None or finding.get("reference") is not None:
                        comparison = '<div class="inline-compare">' + inline_diff(finding.get("differences"), "Local / override", "Parent / target") + '</div>'
                    profile_label = row["profile"]
                    if row["module"] == "layer2-vlan" and not str(profile_label).startswith("VLAN "):
                        profile_label = "VLAN " + str(profile_label)
                    rows.append(tr(
                        f'<strong>{e(profile_label)}</strong><span class="row-context">{e(categories[row["category"]])}</span>' + comparison,
                        e(context),
                        e("Hold: more evidence needed" if row["next_step"] == "Evidence blocks preview" else row["next_step"]),
                        finding_actions(
                            f'<a href="{e(href)}">Review finding</a>',
                            copy_button(remediation_text(row["profile"], categories[row["category"]], context, row["next_step"])))))
                if rows:
                    findings_html = ('<section class="overview-findings"><h2>Actionable findings</h2>'
                                     + table(("Finding", "Context", "Next step", "Actions"), rows, mobile_records=True)
                                     + '</section>')
            from .override_view import device_override_rows, RESULTS as OVERRIDE_RESULTS
            override_rows = []
            if bundle.get("findings_available"):
                snapshot_bundle = self.reviewed_snapshot(name)
                persona = "ACCESS_SWITCH" if "ACCESS_SWITCH" in snapshot_bundle["results"] else next(iter(snapshot_bundle["results"]), "")
                found, _ = device_override_rows(snapshot_bundle, persona) if persona else ([], [])
                for item in found[:6]:
                    override_rows.append(tr(
                        e(item["device_name"]),
                        e(("VLAN " + item["identity"]) if item["module"] == "layer2-vlan" and not str(item["identity"]).startswith("VLAN ") else item["identity"]),
                        badge(OVERRIDE_RESULTS[item["result"]], "warn" if item["result"] == "different" else "info"),
                        f'<a href="{e(root + "overrides?" + urlencode({"snapshot": name, "device": item["device"], "module": item["module"]}))}">Open</a>'))
            override_href = root + "overrides?" + urlencode({"snapshot": name})
            override_html = ('<section class="overview-overrides"><h2>Device overrides snapshot</h2>'
                             + (table(("Switch", "Profile", "Comparison", ""), override_rows, mobile_records=True) if override_rows else "<p>No device-local overrides in this capture.</p>")
                             + f'<p class="section-link"><a href="{e(override_href)}">Open overrides</a></p></section>')
            overview += task_html + findings_html + launcher + override_html + summary
        else:
            overview += summary
        return page("Snapshots", overview + connection + script, self.nav(name))

    def overrides(self, query):
        from .override_view import overrides_view
        return overrides_view(self, query)

    def advisor(self, query):
        from .workspace_views import advisor_view
        return advisor_view(self, query)

    def advanced(self, query):
        from .workspace_views import engineering_view
        return engineering_view(self, query)

    def library(self, query):
        from .workspace_views import library_view
        return library_view(self, query)

    def unadapted(self, query):
        from .workspace_ui import property_table, table, tr, status, raw, module_label, persona_label, badge, diff_table
        from .central_tool import qualify_observed_identities, keyed_profile_contracts, observed_profile_candidates, field_differences, profile_body
        root = "/" + self.token + "/"
        name, module = query["snapshot"], query["module"]
        bundle = self.reviewed_snapshot(name)
        evidence = bundle.get("unadapted_profiles", {}).get(module)
        if evidence is None:
            return page("Profile evidence", "<p>No captured evidence for this profile type. Collect a fresh audit.</p>", self.nav(name))
        def link(**params):
            return e(root + "unadapted?" + urlencode({"snapshot": name, "module": module, **params}))
        def individual(persona, scope):
            from .workspace_views import keyed_profile_evidence
            records = ((bundle.get("keyed_profile_details") or {}).get("profiles", {})
                       .get(persona, {}).get(str(scope), {}).get(module, {}))
            if not records:
                return ""
            return '<section><h3>Individual profile reads</h3>' + "".join(
                '<details><summary>' + e(identity) + '</summary>' +
                keyed_profile_evidence(bundle, persona, scope, module, identity) + '</details>'
                for identity in sorted(records)) + '</section>'
        def settings(read):
            payload = read.get("raw")
            if isinstance(payload, dict):
                fields = {k: v for k, v in payload.items() if k != "metadata"}
                display = property_table(fields) if fields else '<p class="empty">No configuration values returned.</p>'
            else:
                display = '<p class="empty">Structured settings unavailable.</p>'
            return status(read["status"]) + display + raw(read, "Complete captured response")
        identity_key = keyed_profile_contracts(include_raw=True).get(module)
        selected_identity = query.get("profile")
        def profile_table(reads, persona=None, scope=None):
            if not identity_key:
                return ""
            candidates = {label: observed_profile_candidates(read, identity_key)
                          for label, read in reads.items()}
            identities = sorted(set().union(*(set(rows) for rows in candidates.values())))
            if not identities:
                return ""
            params = {} if persona is None else {"persona": persona, "scope": scope}
            def comparison(identity):
                if len(candidates) != 2:
                    return "Observed"
                left, right = (rows.get(identity) for rows in candidates.values())
                if left is None or right is None:
                    return "One view observed; other unverified"
                return "Identical observed settings" if profile_body(left) == profile_body(right) else "Different observed settings"
            html = '<section><h3>Observed profiles</h3><p>Positive identities from the documented key. Missing records are not proof of absence; source and completeness remain unverified.</p>'
            if selected_identity is not None:
                if selected_identity not in identities:
                    raise ValueError("Unknown observed profile")
                html += '<p><a href="' + link(**params) + '">Back to observed profiles</a></p><h4>' + e(selected_identity) + '</h4>'
                for label, rows in candidates.items():
                    html += '<h4>' + e(label) + '</h4>'
                    if selected_identity in rows:
                        html += property_table(profile_body(rows[selected_identity]))
                    else:
                        html += '<p class="note">No independently qualified record observed.</p>'
                if len(candidates) == 2:
                    left, right = (rows.get(selected_identity) for rows in candidates.values())
                    if left is not None and right is not None:
                        html += diff_table(field_differences(profile_body(left), profile_body(right)),
                                           *candidates.keys())
                return html + '</section>'
            return html + table(("Profile", *candidates.keys(), "Comparison", ""), [
                tr(e(identity), *("Observed" if identity in rows else "Unverified" for rows in candidates.values()),
                   e(comparison(identity)), '<a href="' + link(**params, profile=identity) + '">Inspect profile</a>')
                for identity in identities], search=True) + '</section>'
        names = {(persona, str(s["id"])): s.get("name") or s["id"]
                 for persona, entry in bundle["results"].items() for s in entry["scopes"]}
        identities = qualify_observed_identities(evidence)
        selected_persona, selected_scope = query.get("persona"), query.get("scope")
        body = intro(module_label(module), "System configuration and captured evidence." if "singleton_library" in evidence else
                     "Supplemental captured configuration evidence." if evidence.get("status") == "supplemental_raw" else
                     "Captured configuration without a qualified comparison adapter.",
                     lead="See everything Central returned for this profile type.")
        body += f'<div class="collection-nav"><a href="{e(root + "coverage?" + urlencode({"snapshot": name}))}">Back to coverage</a></div>'
        body += '<p class="note">Read-only evidence. A captured value does not establish profile identity, source precedence or safe removal.</p>'
        if selected_persona is not None or selected_scope is not None:
            matches = [v for v in evidence["source_views"] if v["persona"] == selected_persona and v["scope"] == selected_scope]
            if len(matches) != 1:
                raise ValueError("Unknown source scope")
            view = matches[0]
            label = names.get((selected_persona, selected_scope), selected_scope)
            body += f'<section><a href="{link()}">All captured scopes</a><h2>{e(label)} · {e(persona_label(selected_persona))}</h2>'
            review = view.get("singleton_review")
            if review:
                body += '<h3>System settings comparison</h3>'
                differences = review.get("differences")
                if differences is None:
                    body += '<p class="note">Comparison unavailable. Both configuration objects must be observed.</p>'
                else:
                    body += '<p>Identical observed settings.</p>' if not differences else property_table({"Differences": differences})
                for side in ("committed", "effective"):
                    item = review[side]
                    body += f'<h4>{e(side.title())} settings</h4>' + status(item["status"])
                    if item.get("settings") is not None:
                        body += property_table(item["settings"])
            body += profile_table({"Committed": view["committed"], "Effective": view["effective"]},
                                  selected_persona, selected_scope)
            body += '<details><summary>Committed configuration (complete response)</summary>' + settings(view["committed"]) + '</details>'
            body += '<details><summary>Effective configuration (complete response)</summary>' + settings(view["effective"]) + '</details></section>'
            body += individual(selected_persona, selected_scope)
        else:
            library = evidence["library"]
            body += '<section><h2>Library</h2>'
            if evidence.get("singleton_library", {}).get("settings") is not None:
                body += property_table(evidence["singleton_library"]["settings"])
            body += profile_table({"Library": library})
            body += '<details><summary>Complete Library response</summary>' + settings(library) + '</details></section>'
            body += individual("Library", "")
            views = evidence["source_views"]
            if identities:
                body += '<section><h2>Identity evidence</h2>' + table(("Device function", "Identity field", "Comparable observed source scopes"),
                    [tr(e(persona_label(p)), e(v.get("identity_field", "Unavailable")),
                        f'{v.get("comparable_source_scopes", 0)}/{v["source_scopes"]}')
                     for p, v in identities.items()]) + '</section>'
            body += '<section><h2>Captured scopes</h2>' + table(("Device function", "Scope", "Committed", "Effective", ""),
                    [tr(e(persona_label(v["persona"])), e(names.get((v["persona"], v["scope"]), v["scope"])),
                        status(v["committed"]["status"]), status(v["effective"]["status"]),
                        f'<a href="{link(persona=v["persona"], scope=v["scope"])}">Inspect settings</a>')
                     for v in views], search=True) + '</section>'
        return page("Profile evidence", body, self.nav(name))

    def coverage(self, query):
        from .workspace_views import coverage_view
        return coverage_view(self, query)

    def performance_history(self):
        root = "/" + self.token + "/"
        rows = []
        records = []
        for path in audit_files(self.directory)[:5]:
            try:
                records.append((path.name, read_performance(path)))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
        baseline = records[0][1] if records else {}
        def display(value):
            return e(value) if value is not None else '<span class="muted">Not recorded</span>'
        for name, record in records:
            comparable = bool(record.get("topology") and record.get("topology") == baseline.get("topology")
                              and record.get("strategy") == baseline.get("strategy")
                              and record.get("detail_strategy") == baseline.get("detail_strategy")
                              and not record.get("mixed_capture_times") and not baseline.get("mixed_capture_times"))
            elapsed = record.get("elapsed")
            attempts = record.get("attempts")
            duration = f"{elapsed / 60:.1f} min" if type(elapsed) in (int, float) and elapsed > 0 else None
            throughput = f"{attempts / elapsed:.2f}" if type(attempts) is int and type(elapsed) in (int, float) and elapsed > 0 else None
            rows.append(tr(f'<strong>{e(name.removeprefix("config-audit-").removesuffix(".json"))}</strong>', *(display(value) for value in (
                duration, attempts, throughput, record.get("rate_limits"), record.get("scope_pairs"),
                record.get("detail_reads"), record.get("strategy"), record.get("detail_strategy"))),
                "Same scopes and profile types" if comparable else "Different or unknown work"))
        body = intro("Collection performance history")
        body += f'<p><a href="{root}">Back to overview</a></p>'
        body += '<section><h2>Last five snapshots</h2>'
        body += table(("Snapshot", "Duration", "Requests", "Requests per second", "Rate limited", "Scope reads",
                       "Profile reads", "Mode", "Detail strategy", "Compared with latest"), rows, search=True,
                      default_hidden=("Mode", "Detail strategy"), mobile_records=True,
                      empty_text="No snapshots yet. Collect one from Overview to see its timing.")
        body += ('<p class="muted">Only compare durations when the work is the same. Saving the snapshot file is not timed, '
                 'and a resumed collection cannot be compared.</p></section>')
        return page("Collection performance history", body, self.nav())

    def live_preview(self, query):
        """Separate live inspection route; never treated as a snapshot or plan."""
        root = "/" + self.token + "/"
        with self.lock:
            modules = dict(self.live_modules)
            running = self.state == "running"
            snapshot = self.snapshot
        heading = intro("Live collection") + f'<p><a href="{root}">Back to collection progress</a></p>'
        if not running:
            action = (f'<a class="button primary" href="{root}report?{e(urlencode({"snapshot": snapshot}))}">Open completed snapshot</a>'
                      if snapshot else f'<a class="button primary" href="{root}">Collect a snapshot</a>')
            return page("Live collection", heading + '<section class="empty"><h2>Nothing is being collected right now</h2>'
                        '<p>Start a collection from Overview, then come back to watch what it reads.</p>' + action + '</section>', self.nav())
        notice = ('<p class="note">This collection is still running, so results are incomplete. '
                  'Wait for the finished snapshot before you plan a change.</p>')
        links = []
        for (persona, module), (data, scopes) in sorted(modules.items()):
            total = len(data["scope_results"])
            qualified = sum(row["review"]["qualified"] is True for row in data["scope_results"])
            href = root + "live?" + urlencode({"persona": persona, "module": module})
            links.append(tr(f'<a href="{e(href)}">{e(module_label(module))}</a>', e(persona_label(persona)),
                            f"{qualified} of {total}"))
        body = heading + notice
        selected = (query.get("persona"), query.get("module"))
        if selected != (None, None):
            if selected not in modules:
                raise ValueError("Module not yet collected")
            data, scopes = modules[selected]
            names = {str(scope["id"]): scope.get("name") or str(scope["id"]) for scope in scopes}
            body += f'<section><h2>{e(module_label(selected[1]))} on {e(persona_label(selected[0]))}</h2>'
            rows = []
            chosen = query.get("scope")
            selected_scope = None
            for scope in data["scope_results"]:
                sid = str(scope["scope"])
                href = root + "live?" + urlencode({"persona": selected[0], "module": selected[1], "scope": sid})
                local = scope["local_view"]
                effective = scope["effective_view"]
                rows.append(tr(f'<a href="{e(href)}">{e(names.get(sid, sid))}</a>', e(pretty(scope["scope_kind"])),
                               *(status(view["status"]) + f' {len(view.get("profiles", {}))} profiles' for view in (local, effective))))
                if sid == chosen:
                    selected_scope = scope
            if chosen is not None and selected_scope is None:
                raise ValueError("Unknown collected scope")
            if selected_scope is not None:
                body += f'<h3>{e(names.get(chosen, chosen))}</h3>'
                for label, key in (("Saved", "local_view"), ("Effective", "effective_view")):
                    body += f'<details open><summary>{label} response</summary><pre>{e(json.dumps(selected_scope[key], indent=2, ensure_ascii=False))}</pre></details>'
            body += table(("Scope", "Type", "Saved", "Effective"), rows, search=True, mobile_records=True) + '</section>'
        body += '<section><div class="section-head"><h2>Read so far</h2>' + f'<a class="button" href="{root}live">Refresh</a></div>'
        body += table(("Profile type", "Device function", "Usable scopes"), links, search=True,
                      empty_text="Nothing has been read yet. Refresh in a moment.") + '</section>'
        return page("Live collection", body, self.nav())

    def report(self, query):
        from .workspace_views import explorer_view
        return explorer_view(self, query)

    def scopes(self, query):
        from .workspace_views import inventory_view
        return inventory_view(self, query)

    def nac(self, query):
        from .nac_view import nac_view
        return nac_view(self, query)

    def assessment(self, query):
        from .assessment_view import assessment_view
        return assessment_view(self, query)

    def assignments(self, query):
        from .assignment_view import assignments_view
        return assignments_view(self, query)

    def sources(self, query):
        from .source_view import source_view
        return source_view(self, query)

    def impact(self, query):
        from .impact_view import impact_view
        return impact_view(self, query)

    def comparison(self, query):
        from .workspace_views import comparison_view
        return comparison_view(self, query)

    def drift(self, query):
        from .history_view import drift_view
        return drift_view(self, query)

    def remediation(self, query):
        from .remediation_view import remediation_view
        return remediation_view(self, query)

    def trends(self, query):
        from .trends_view import trends_view
        return trends_view(self, query)

    def standards(self, query):
        from .history_view import standards_view
        return standards_view(self, query)


def handler_for(workspace):
    root = "/" + workspace.token + "/"
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def valid_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def security_headers(self):
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # no-referrer can cause an opaque Origin on browser form POSTs.
            # Never send the private session URL to a different origin.
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Permissions-Policy", PERMISSIONS_POLICY)
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")

        def accepts_gzip(self):
            accepted = []
            for item in self.headers.get("Accept-Encoding", "").split(","):
                token = item.strip().split(";", 1)[0].lower()
                if token:
                    accepted.append(token)
            return "gzip" in accepted

        def reply(self, body, status=200, content_type="text/html; charset=utf-8"):
            data = body.encode("utf-8")
            encoding = None
            if self.accepts_gzip() and len(data) >= 512:
                compressed = gzip.compress(data, compresslevel=5)
                if len(compressed) < len(data):
                    data = compressed
                    encoding = "gzip"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.security_headers()
            self.send_header("Vary", "Accept-Encoding")
            if encoding:
                self.send_header("Content-Encoding", encoding)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_download(self, data, content_type, filename):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.security_headers()
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def snapshot_recovery(self, error, route, query):
            from .workspace_catalog import NAVIGATION, WORKBENCHES, QUICK_WORKBENCHES
            routes = {entry[0] for _, entries in NAVIGATION for entry in entries}
            routes.update(entry[0] for entry in WORKBENCHES + QUICK_WORKBENCHES)
            if route not in routes:
                route = ""
            task = snapshot_task_params(route, query)
            alternatives = [p for p in audit_files(workspace.directory) if p.name != error.name]
            body = intro("Snapshot unavailable", "The requested evidence was not opened.")
            body += '<section><h2>Recover the workspace</h2><p role="alert">' + e(error.reason) + '</p>'
            if alternatives:
                body += '<p>Choose another saved snapshot. The application will validate it before opening the task.</p><ul>'
                for path in alternatives:
                    href = root + route + "?" + urlencode({"snapshot":path.name, **task})
                    body += f'<li><a href="{e(href)}">{e(path.name)}</a></li>'
                body += '</ul>'
            else:
                body += '<p>No other saved snapshot is available. Restore a valid backup or move the unreadable file out of this workspace, then reopen the application.</p>'
            body += '<p>No snapshot files were modified.</p></section>'
            self.reply(page("Snapshot unavailable", body, workspace.nav()), 400)

        def do_GET(self):
            parsed = urlsplit(self.path)
            if not self.valid_host():
                self.reply("Not found", 404)
                return
            if not parsed.path.startswith(root):
                self.reply(EXPIRED_LINK_PAGE, 404)
                return
            query = {}
            try:
                # The reference worklist has seventeen filter parameters plus
                # paging/export selectors. Retain the existing limit elsewhere.
                field_limit = 24 if parsed.path == root + "advanced" else 16
                query = {k: v[-1] for k, v in parse_qs(parsed.query, max_num_fields=field_limit).items()}
                if parsed.path == root+"assignment-matrix-xlsx":
                    from .assignment_matrix import assignment_matrix
                    from .private_xlsx import assignment_matrix_xlsx
                    bundle=workspace.reviewed_snapshot(query["snapshot"])
                    filters={key:query.get(key,"") for key in ("profile_filter","device_filter","cohort")}
                    if any(len(value)>256 for value in filters.values()):raise ValueError("Matrix filter too long")
                    matrix=assignment_matrix(bundle,query["persona"],query["module"],offset=int(query.get("offset","0")),device_offset=int(query.get("device_offset","0")),**filters)
                    data=assignment_matrix_xlsx(query["snapshot"],query["persona"],query["module"],matrix,**filters)
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-assignment-matrix.xlsx")
                    return
                if parsed.path == root+"scope-health-xlsx":
                    from .configuration_health import health_selection
                    from .private_xlsx import scope_health_xlsx
                    bundle=workspace.reviewed_snapshot(query["snapshot"])
                    persona,grouping,selected,records=health_selection(bundle,query)
                    data=scope_health_xlsx(query["snapshot"],persona,grouping,records,selected=selected)
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-scope-health.xlsx")
                    return
                if parsed.path == root+"customer-assessment-xlsx":
                    from .private_xlsx import customer_assessment_xlsx
                    bundle=workspace.reviewed_snapshot(query["snapshot"])
                    data=customer_assessment_xlsx(workspace.assessment_snapshot(bundle),bundle=bundle)
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-customer-assessment.xlsx")
                    return
                if parsed.path == root+"consistency-xlsx":
                    from .family_consistency import family_consistency
                    from .private_xlsx import consistency_xlsx
                    bundle=workspace.reviewed_snapshot(query["snapshot"])
                    filters={k:query.get(k,"") for k in ("cohort","keyword")}
                    report=family_consistency(bundle,query["persona"],query["module"],offset=int(query.get("offset","0")),**filters)
                    data=consistency_xlsx(query["snapshot"],query["persona"],query["module"],report,**filters)
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-configuration-consistency.xlsx")
                    return
                if parsed.path == root+"project-template-json":
                    from .engineering_projects import list_projects
                    from .project_review_template import project_template
                    project=next((row for row in list_projects(workspace.directory) if row["id"]==query["project"]),None)
                    if project is None:raise ValueError("Unknown project")
                    data=json.dumps(project_template(workspace,project["manifest"]),ensure_ascii=False).encode("utf-8")
                    self.send_download(data, "application/json; charset=utf-8", "portable-review-template.json")
                    return
                if parsed.path == root+"project-review-xlsx":
                    from .engineering_projects import list_projects
                    from .review_manifest import reconstruct_selection
                    from .private_xlsx import project_review_xlsx
                    project=next((row for row in list_projects(workspace.directory) if row["id"]==query["project"]),None)
                    if project is None:raise ValueError("Unknown project")
                    data=project_review_xlsx(project,reconstruct_selection(workspace,project["manifest"]))
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-engineering-project.xlsx")
                    return
                if parsed.path == root+"architecture-xlsx":
                    from .architecture_report import architecture_report
                    from .private_xlsx import architecture_xlsx
                    data=architecture_xlsx(architecture_report(workspace.reviewed_snapshot(query["snapshot"])))
                    self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-network-architecture.xlsx")
                    return
                if parsed.path == root + "status":
                    self.reply(json.dumps(workspace.status()), content_type="application/json; charset=utf-8")
                    return
                if parsed.path == root:
                    body = workspace.home(query)
                elif parsed.path == root + "performance":
                    body = workspace.performance_history()
                elif parsed.path == root + "live":
                    body = workspace.live_preview(query)
                elif parsed.path == root + "report":
                    body = workspace.report(query)
                elif parsed.path == root + "legacy-report":
                    from .central_tool import configuration_html
                    bundle = workspace.reviewed_snapshot(query["snapshot"])
                    body = configuration_html(bundle).replace("<main>", f'<main><p><a href="{root}report?{e(urlencode({"snapshot": query["snapshot"]}))}">Back to workspace</a></p>', 1)
                elif parsed.path == root + "overrides":
                    body = workspace.overrides(query)
                elif parsed.path == root + "advisor-plan":
                    from .workspace_views import advisor_export_evidence
                    self.reply(json.dumps(advisor_export_evidence(workspace,query)),content_type="application/json; charset=utf-8")
                    return
                elif parsed.path == root + "advisor":
                    body = workspace.advisor(query)
                elif parsed.path == root + "nac":
                    body = workspace.nac(query)
                elif parsed.path == root + "assessment":
                    body = workspace.assessment(query)
                elif parsed.path == root + "filters":
                    from .filter_presets import filters_view
                    body = filters_view(workspace, query)
                elif parsed.path == root + "assignments":
                    body = workspace.assignments(query)
                elif parsed.path == root + "sources":
                    body = workspace.sources(query)
                elif parsed.path == root + "impact":
                    body = workspace.impact(query)
                elif parsed.path == root + "advanced":
                    body = workspace.advanced(query)
                elif parsed.path == root + "library":
                    body = workspace.library(query)
                elif parsed.path == root + "unadapted":
                    body = workspace.unadapted(query)
                elif parsed.path == root + "coverage":
                    body = workspace.coverage(query)
                elif parsed.path == root + "scopes":
                    body = workspace.scopes(query)
                elif parsed.path == root + "compare":
                    body = workspace.comparison(query)
                elif parsed.path == root + "drift":
                    body = workspace.drift(query)
                elif parsed.path == root + "remediation":
                    body = workspace.remediation(query)
                elif parsed.path == root + "trends":
                    body = workspace.trends(query)
                elif parsed.path == root + "standards":
                    body = workspace.standards(query)
                else:
                    self.reply(page("Page not found", intro("Page not found")
                                    + '<section class="empty"><h2>Pick a tool instead</h2><p>Use the menu, or start from Overview.</p>'
                                    + f'<a class="button primary" href="{e(root)}">Open Overview</a></section>', workspace.nav()), 404)
                    return
                self.reply(body)
            except FormValidationError as exc:
                self.reply(exc.body, 400)
            except SnapshotReadError as exc:
                self.snapshot_recovery(exc, parsed.path[len(root):], query)
            except (ValueError, KeyError, OSError, TypeError):
                body = intro("Invalid request", "Invalid snapshot or selection.")
                body += ('<section class="empty"><p role="alert">Go back and choose again. If you followed a saved link, the snapshot may have changed since.</p>'
                         '<div class="workspace-actions"><button type="button" class="primary" id="return-to-task" hidden>Return to previous page</button>'
                         f'<a class="button" href="{e(root)}">Open Overview</a></div></section>'
                         '<script>(()=>{const b=document.getElementById("return-to-task");'
                         'try{const u=new URL(document.referrer);'
                         f'if(u.origin===location.origin&&u.pathname.startsWith({json.dumps(root)}))'
                         '{b.hidden=false;b.addEventListener("click",()=>history.back());}}catch{}})();</script>')
                self.reply(page("Invalid request", body, workspace.nav()), 400)

        def do_POST(self):
            expected = f"http://127.0.0.1:{self.server.server_port}"
            origin = self.headers.get("Origin")
            fetch_site = self.headers.get("Sec-Fetch-Site")
            # Explicit cross-origin requests are always rejected. Older cached
            # form pages or privacy settings may send an opaque/null Origin;
            # permit that only with same-origin fetch metadata and a CSRF token.
            origin_ok = origin == expected or (origin in (None, "null") and fetch_site == "same-origin")
            if (not self.valid_host() or self.path not in (root + "refresh", root + "credentials", root + "test-connection", root + "save-standard", root + "approve-exception", root + "revoke-exception", root + "review-disposition", root + "bulk-review-disposition", root + "save-filter", root + "delete-filter", root + "verify-plan", root + "audit-collection", root + "save-project", root + "delete-project", root + "port-template", root + "project-template")
                    or not origin_ok or fetch_site not in (None, "same-origin")):
                self.reply("Forbidden: local session or origin check failed. Reopen the application.", 403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                # The audit definition remains bounded to 16,000 decoded bytes.
                # URL-encoding can expand each byte to three ASCII characters.
                body_limit = 49152 if self.path == root + "audit-collection" else 24576
                if not 0 < length <= body_limit or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    raise ValueError("Invalid form")
                self.connection.settimeout(10)
                values = parse_qs(self.rfile.read(length).decode("utf-8"),
                                  keep_blank_values=True, strict_parsing=True,
                                  max_num_fields=206 if self.path == root+"audit-collection" else 36 if self.path == root+"project-template" else 512 if self.path == root + "save-standard" else 12 if self.path in (root + "save-standard", root + "approve-exception", root + "revoke-exception") else 9 if self.path in (root + "review-disposition", root + "bulk-review-disposition")
                                  else 8 if self.path in (root + "credentials", root + "test-connection") else 7)
                fields = values.pop("field_selection", []) if self.path == root + "save-standard" else []
                if any(len(v) != 1 for v in values.values()):
                    raise ValueError("Invalid form")
                token = values.pop("csrf", [""])[0]
                if not secrets.compare_digest(token.encode("utf-8"), workspace.csrf.encode("utf-8")):
                    self.reply("Forbidden: stale or invalid form token. Reopen the application.", 403)
                    return
                if self.path == root+"project-template":
                    from .engineering_projects_view import portable_template_view
                    from .project_review_template import validate_template
                    form={key:value[0] for key,value in values.items()}
                    operation=form.pop("operation","")
                    if len(form.get("template","").encode("utf-8"))>16000:raise ValueError("Invalid template size")
                    template=json.loads(form["template"])
                    slots=validate_template(template)
                    if operation=="map" and set(form)=={"snapshot","template"}:
                        self.reply(portable_template_view(workspace,form["snapshot"],template))
                    elif operation=="preview" and form.get("confirmed")=="yes" and set(form)=={"snapshot","template","confirmed","binding",*("slot_"+str(s["slot"]) for s in slots)}:
                        mappings=[json.loads(form["slot_"+str(s["slot"])]) for s in slots]
                        self.reply(portable_template_view(workspace,form["snapshot"],template,mappings=mappings,expected_binding=form["binding"]))
                    else:raise ValueError("Invalid portable template form")
                    return
                if self.path in (root+"save-project",root+"delete-project"):
                    from .engineering_projects import create_project,delete_project
                    form={key:value[0] for key,value in values.items()}
                    workspace.reviewed_snapshot(form["snapshot"])
                    if self.path==root+"save-project":
                        if set(form) not in ({"snapshot","name","note","manifest"},{"snapshot","name","note","manifest","parent"}):raise ValueError("Invalid project form")
                        created=create_project(workspace,form["name"],form["note"],json.loads(form["manifest"]),parent=form.get("parent",""))
                    else:
                        if set(form)!={"snapshot","id","confirmed"} or form["confirmed"]!="yes":raise ValueError("Invalid project deletion")
                        delete_project(workspace.directory,form["id"])
                    self.send_response(303)
                    self.send_header("Location",root+"assessment?"+urlencode({"snapshot":form["snapshot"],"mode":"projects",**({"project":created["id"]} if self.path==root+"save-project" else {})}))
                    self.security_headers()
                    self.send_header("Content-Length","0")
                    self.end_headers()
                    return
                if self.path == root + "port-template":
                    from .local_port_templates import save_template,delete_template
                    form={key:value[0] for key,value in values.items()}
                    workspace.reviewed_snapshot(form["snapshot"])
                    if form.get("operation")=="save" and set(form)=={"snapshot","operation","name","template"}:
                        identity=save_template(workspace.directory,{"schema":1,"kind":"literal_port_template","name":form["name"],"fields":json.loads(form["template"])})
                        query={"snapshot":form["snapshot"],"workflow":"port-designer","template_id":identity}
                    elif form.get("operation")=="delete" and set(form)=={"snapshot","operation","template_id","confirmed"} and form["confirmed"]=="yes":
                        delete_template(workspace.directory,form["template_id"])
                        query={"snapshot":form["snapshot"],"workflow":"port-designer"}
                    else:raise ValueError("Invalid port template form")
                    self.send_response(303)
                    self.send_header("Location",root+"advanced?"+urlencode(query))
                    self.security_headers()
                    self.send_header("Content-Length","0")
                    self.end_headers()
                    return
                if self.path == root + "audit-collection":
                    form={key:value[0] for key,value in values.items()}
                    operation=form.pop("operation","evaluate")
                    from .audit_rule_collection_view import collection_view
                    from .local_audit_collections import save_collection,delete_collection,read_collection
                    if operation=="rebind":
                        required={"snapshot","collection_id","rebind_name","rebind_confirmed"}
                        if not required<=set(form) or form["rebind_confirmed"]!="yes":
                            raise ValueError("Confirm explicit target mapping")
                        workspace.reviewed_snapshot(form["snapshot"])
                        document=read_collection(workspace.directory,form["collection_id"])
                        expected=required|{f"{key}_{i}" for i in range(len(document["rules"]))
                                           for key in ("target_persona","target_scope","identity_mode","target_identity")}
                        if set(form)!=expected:
                            raise ValueError("Invalid audit collection target mapping")
                        self.reply(collection_view(workspace,{**form,"mode":"audit-collections","rebind":"preview"}))
                        return
                    if operation=="delete":
                        if set(form)!={"snapshot","collection_id","confirmed"} or form["confirmed"]!="yes":
                            raise ValueError("Invalid audit collection deletion")
                        workspace.reviewed_snapshot(form["snapshot"])
                        delete_collection(workspace.directory,form["collection_id"])
                        query={"snapshot":form["snapshot"],"mode":"audit-collections"}
                    else:
                        if operation not in ("prepare","evaluate","save","xlsx") or set(form)!={"snapshot","collection"} or len(form["collection"].encode("utf-8"))>16000:
                            raise ValueError("Invalid audit collection form")
                        workspace.reviewed_snapshot(form["snapshot"])
                        from .audit_rule_collections import validate_collection
                        task={"snapshot":form["snapshot"],"mode":"audit-collections","collection_task":"edit"}
                        try:
                            document=validate_collection(json.loads(form["collection"]))
                        except (ValueError,TypeError,KeyError,RecursionError):
                            self.reply(collection_view(workspace,task,draft=form["collection"],
                                error="Invalid rule collection. Correct the JSON, then open the structured editor. No rules were evaluated or saved."),400)
                            return
                        if operation=="prepare":
                            self.reply(collection_view(workspace,task,document))
                            return
                        if operation=="xlsx":
                            from .audit_rule_collections import evaluate_collection
                            from .private_xlsx import audit_collection_xlsx
                            bundle=workspace.reviewed_snapshot(form["snapshot"])
                            data=audit_collection_xlsx(form["snapshot"],document,evaluate_collection(bundle,document))
                            self.send_download(data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "private-configuration-audit.xlsx")
                            return
                        if operation=="evaluate":
                            self.reply(collection_view(workspace,{"snapshot":form["snapshot"]},document))
                            return
                        workspace.reviewed_snapshot(form["snapshot"])
                        identity=save_collection(workspace.directory,document)
                        query={"snapshot":form["snapshot"],"mode":"audit-collections","collection_id":identity}
                    self.send_response(303)
                    self.send_header("Location",root+"assessment?"+urlencode(query))
                    self.security_headers()
                    self.send_header("Content-Length","0")
                    self.end_headers()
                    return
                if self.path == root + "verify-plan":
                    form = {key: value[0] for key, value in values.items()}
                    operation = form.pop("operation", "verify")
                    if set(form) != {"snapshot", "manifest", "confirmed"} or form["confirmed"] != "yes" or operation not in ("verify", "revalidate"):
                        raise ValueError("Invalid plan verification form")
                    if operation == "revalidate":
                        from .plan_preflight import revalidate_plan
                        from .plan_verification_view import preflight_result
                        report = revalidate_plan(workspace, json.loads(form["manifest"]), form["snapshot"], confirmed=True)
                        self.reply(preflight_result(workspace, report))
                    else:
                        from .plan_verification import verify_plan
                        from .plan_verification_view import plan_result
                        report = verify_plan(workspace, json.loads(form["manifest"]), form["snapshot"], confirmed=True)
                        self.reply(plan_result(workspace, report))
                    return
                if self.path in (root + "save-filter", root + "delete-filter"):
                    from .filter_presets import save_preset, delete_preset
                    form = {key: value[0] for key, value in values.items()}
                    destination=root+"filters?"+urlencode({"snapshot":form.get("snapshot","")})
                    if self.path == root + "save-filter":
                        return_view=form.pop("return_view","")
                        if return_view not in ("","1") or set(form) != {"snapshot", "route", "params", "name", "binding"}:
                            raise ValueError("Invalid filter form")
                        record=save_preset(workspace, form["snapshot"], form["route"], json.loads(form["params"]), form["name"], form["binding"])
                        if return_view=="1":
                            destination=root+record["route"]+"?"+urlencode({"snapshot":form["snapshot"],**record["params"]})
                    else:
                        if set(form) != {"snapshot", "id"}:
                            raise ValueError("Invalid filter form")
                        workspace.reviewed_snapshot(form["snapshot"])
                        delete_preset(workspace.directory, form["id"])
                    self.send_response(303)
                    self.send_header("Location", destination)
                    self.security_headers()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == root + "bulk-review-disposition":
                    from .review_dispositions import update_dispositions
                    form = {key: value[0] for key, value in values.items()}
                    from .review_dispositions import review_return_filters
                    return_filters = review_return_filters(form.pop("return_category", ""), form.pop("return_state", ""))
                    if set(form) != {"snapshot", "keys", "state", "note", "replace_notes", "confirmed"} or form["confirmed"] != "yes" or form["replace_notes"] not in ("yes", "no"):
                        raise ValueError("Invalid bulk review form")
                    update_dispositions(workspace, form["snapshot"], json.loads(form["keys"]), form["state"],
                                        form["note"], replace_notes=form["replace_notes"] == "yes")
                    self.send_response(303)
                    self.send_header("Location", root + "assessment?" + urlencode({"snapshot": form["snapshot"], **return_filters}))
                    self.security_headers()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == root + "review-disposition":
                    from .review_dispositions import update_disposition
                    form = {key: value[0] for key, value in values.items()}
                    from .review_dispositions import review_return_filters
                    return_filters = review_return_filters(form.pop("return_category", ""), form.pop("return_state", ""))
                    if set(form) != {"snapshot", "key", "state", "note"}:
                        raise ValueError("Invalid review form")
                    update_disposition(workspace, **form)
                    self.send_response(303)
                    self.send_header("Location", root + "assessment?" + urlencode({"snapshot": form["snapshot"], **return_filters}))
                    self.security_headers()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path in (root + "save-standard", root + "approve-exception", root + "revoke-exception"):
                    from .local_standards import create_standard, approve_exception, revoke_exception
                    form = {key: value[0] for key, value in values.items()}
                    confirmed = form.pop("confirmed", "") == "yes"
                    if self.path == root + "save-standard":
                        if set(form) != {"name", "snapshot", "baseline_name", "persona", "reference", "module", "target"}:
                            raise ValueError("Invalid standard form")
                        record = create_standard(workspace.directory, **form, confirmed=confirmed,
                                                 field_selection=json.dumps(fields) if fields else None)
                        standard_id = record["id"]
                    elif self.path == root + "revoke-exception":
                        if set(form) != {"standard_id", "snapshot", "exception_id", "reason"}:
                            raise ValueError("Invalid revocation form")
                        read_audit(workspace.directory, form["snapshot"])
                        revoke_exception(workspace.directory, form["standard_id"], form["exception_id"], form["reason"])
                        standard_id = form["standard_id"]
                    else:
                        if set(form) != {"standard_id", "snapshot", "candidate", "reason", "expiry"}:
                            raise ValueError("Invalid exception form")
                        approve_exception(workspace.directory, **form, confirmed=confirmed)
                        standard_id = form["standard_id"]
                    self.send_response(303)
                    self.send_header("Location", root + "standards?" + urlencode({
                        "snapshot": form["snapshot"], "standard": standard_id,
                        "confirmed": "yes" if confirmed else ""}))
                    self.security_headers()
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == root + "test-connection":
                    return_snapshot = values.pop("return_snapshot", [""])[0]
                    values.pop("depth",None)
                    values.pop("checkpoint",None)
                    values.pop("tenant_name",None)
                    if set(values)!={"client_id","client_secret","region"}:raise ValueError("Invalid connection form")
                    report=workspace.test_connection(values["client_id"][0],values["client_secret"][0],values["region"][0])
                    values.clear()
                    if report is None:
                        self.reply("Connection test or refresh already running",409)
                        return
                    from .history_view import private_export
                    from .workspace_ui import property_table
                    body=intro("Connection test","Bounded read-only regional inventory probe. No configuration snapshot or credentials are saved.")
                    body+=property_table(report)
                    body+=private_export("anonymous_browser_connection_acceptance",report)
                    # Preserve only an existing capture in this workspace.
                    selected = next((p.name for p in audit_files(workspace.directory) if p.name == return_snapshot), None) if return_snapshot else None
                    return_url = root + ("?" + urlencode({"snapshot": selected}) if selected else "")
                    body+=f'<p><a class="button" href="{e(return_url)}">Return to workspace</a></p>'
                    self.reply(page("Connection test",body,workspace.nav(selected)))
                    return
                if self.path == root + "credentials":
                    values.pop("return_snapshot", None)  # Return-only context must not affect collection.
                    depth = values.pop("depth", ["standard"])[0]
                    recovery = values.pop("checkpoint", ["fresh"])[0]
                    label = tenant_label(values.pop("tenant_name", [""])[0])
                    if set(values) != {"client_id", "client_secret", "region"} or depth not in ("standard", "deep", "exhaustive", "fast"):
                        raise ValueError("Invalid credential form")
                    from .collection_checkpoint import available_checkpoints
                    import uuid
                    checkpoint_path = None
                    resume = recovery not in ("", "fresh")
                    if resume:
                        if recovery not in {v["name"] for v in available_checkpoints(workspace.directory)}:
                            raise ValueError("Unknown or expired checkpoint")
                        checkpoint_path = workspace.directory / recovery
                    elif recovery == "":
                        checkpoint_path = workspace.directory / ("collection-" + uuid.uuid4().hex + ".db")
                    # Preserve compatibility for callers using a non-resumable refresh.
                    kwargs = {"deep_catalog": depth != "standard"}
                    if depth == "exhaustive":
                        kwargs["exhaustive_details"] = True
                    if depth == "fast":
                        kwargs["targeted_catalog"] = True
                    if checkpoint_path is not None:
                        kwargs.update(checkpoint_path=checkpoint_path, resume=resume)
                    if audit_files(workspace.directory):
                        kwargs["identity_guard"] = lambda incoming: verify_workspace_identity(workspace.directory, incoming)
                    refresh = credential_refresh(values["client_id"][0], values["client_secret"][0], values["region"][0], **kwargs)
                    values.clear()
                    started = workspace.start_refresh(refresh, checkpoint_path=checkpoint_path, tenant_name=label or None)
                else:
                    if values:
                        raise ValueError("Invalid refresh form")
                    started = workspace.start_refresh()
            except (ValueError, OSError, UnicodeError, KeyError, TypeError):
                self.reply("Invalid form or unavailable evidence", 400)
                return
            if not started:
                self.reply(page("Refresh unavailable", "<p>Refresh unavailable or already running.</p>",
                                workspace.nav()), 409)
                return
            self.send_response(303)
            self.send_header("Location", root)
            self.security_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
    return Handler


def serve(directory, refresh=None, port=0, open_browser=True, *, customer_directories=()):
    if customer_directories:
        if refresh is not None:
            raise ValueError("Multi-customer mode requires separate transient credentials for each collection")
        from .customer_workspaces import customer_workspaces, customer_handler
        root, workspaces = customer_workspaces([directory, *customer_directories])
        handler = customer_handler(root, workspaces)
    else:
        workspace = Workspace(directory, refresh)
        root = "/" + workspace.token + "/"
        handler = handler_for(workspace)
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}{root}"
        print("Local configuration workspace started on loopback. Press Ctrl+C to stop.", flush=True)
        if open_browser:
            webbrowser.open(url)
        else:
            print(url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
