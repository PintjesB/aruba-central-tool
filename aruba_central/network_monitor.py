"""Opt-in operator CLI for read-only collection, backups, reporting and integration delivery."""

import argparse
import asyncio
import base64
import getpass
import json
import re
import sys
import tempfile
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from . import network_checks
from . import twin_history as history
from .central_tool import (
    Central,
    NoRedirect,
    configuration_audit,
    regional_base,
    write_private,
)
from .config_app import snapshot_filename, verify_workspace_identity
from .local_network import collect, targets, validate_form
from .network_twin import build, digest
from .private_files import publish_text, workspace_collection_lock
from .twin_reports import integration, monthly

BACKENDS = {
    "keyring.backends.Windows.WinVaultKeyring",
    "keyring.backends.macOS.Keyring",
    "keyring.backends.SecretService.Keyring",
}
DELIVERY = ("servicenow", "jira", "teams")


def vault(directory, profile, action):
    import keyring

    backend = keyring.get_keyring()
    if type(backend).__module__ + "." + type(backend).__name__ not in BACKENDS:
        raise ValueError("An OS credential store is required")
    # Bind secrets to the workspace and every endpoint, role and account in the profile.
    account = digest([str(directory.resolve()), profile])
    # Windows stores a primary credential per service. Use a distinct service
    # per workspace/profile so concurrent customer updates cannot displace it.
    identifier = ("Aruba network monitor " + account, account)
    if action == "forget":
        backend.delete_password(*identifier)
        return
    if action == "store":
        prompts = {
            "ssh": ["password"],
            "snmp": ["auth", "privacy"],
            "central": ["secret"],
            "jira": ["token"],
            "servicenow": ["token"],
            "teams": ["webhook"],
        }
        values = {}
        if not sys.stdin.isatty():
            raise ValueError("Use an interactive terminal")
        for idx, cfg in enumerate(profile):
            print(f"Account {idx + 1} · {cfg['method']} · {cfg.get('username', '')}")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                values[str(idx)] = {k: getpass.getpass(f"{k} > ") for k in prompts[cfg["method"]]}
            if not all(values[str(idx)].values()):
                raise ValueError("Missing credential")
        backend.set_password(*identifier, json.dumps(values))
        return
    raw = backend.get_password(*identifier)
    if not raw:
        raise ValueError("No matching stored credentials")
    return json.loads(raw)


def configuration(path):
    profile = history.read_json(path)
    if not isinstance(profile, list) or not 1 <= len(profile) <= 12:
        raise ValueError("Use one to twelve entries")
    seen = set()
    methods = set()
    for cfg in profile:
        method = cfg["method"]
        fields = {
            "ssh": {"addresses", "platform", "username"},
            "snmp": {"addresses", "algorithm", "username"},
            "central": {"region", "username"},
            "servicenow": {"host"},
            "jira": {"host", "username", "project"},
            "teams": set(),
        }
        if (
            method not in fields
            or set(cfg) != fields[method] | {"method"}
            or not all(isinstance(s, str) and s.strip() and s.isprintable() for s in cfg.values())
        ):
            raise ValueError("Invalid profile")
        if method in ("ssh", "snmp"):
            ips = targets(cfg["addresses"])
            if seen.intersection(ips) or len(seen) + len(ips) > 32:
                raise ValueError("Use unique management IPs")
            seen.update(ips)
            if method == "ssh" and cfg["platform"] not in ("cx", "switch", "wlc"):
                raise ValueError("Invalid platform")
            if method == "snmp" and cfg["algorithm"] not in ("sha256", "sha1"):
                raise ValueError("Invalid algorithm")
        elif method in methods:
            raise ValueError("Duplicate service")
        elif method == "central":
            regional_base(cfg["region"])
        elif method in ("jira", "servicenow"):
            suffix = "atlassian.net" if method == "jira" else "service-now.com"
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}\." + re.escape(suffix), cfg["host"]):
                raise ValueError("Unrecognized service hostname")
        methods.add(method)
    return profile


def workflow_host(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.username is not None
        or parts.port not in (443, None)
        or not re.fullmatch(
            r"[a-z0-9.-]+\.(?:logic\.azure\.com|environment\.api\.powerplatform\.com)", parts.hostname or ""
        )
        or "/workflows/" not in parts.path
        or parts.fragment
    ):
        raise ValueError("Unsupported Teams workflow URL")
    return parts.hostname


def send(cfg, auth, payload):
    """No implicit delivery or redirects. Only operator-selected vendor HTTPS endpoints."""
    method = cfg["method"]
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if method == "teams":
        url = auth["webhook"]
        workflow_host(url)
    elif method == "jira":
        url = "https://" + cfg["host"] + "/rest/api/3/issue"
        headers["Authorization"] = (
            "Basic " + base64.b64encode((cfg["username"] + ":" + auth["token"]).encode()).decode()
        )
    elif method == "servicenow":
        url = "https://" + cfg["host"] + "/api/now/table/incident"
        headers["Authorization"] = "Bearer " + auth["token"]
    else:
        raise ValueError("Select an integration")
    req = Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=15) as result:
        if result.status not in (200, 201, 202, 204):
            raise RuntimeError("Delivery unconfirmed")


def local_form(cfg, auth):
    method = cfg["method"]
    form = {k: v for k, v in cfg.items() if k != "method"}
    form.update(auth, authorized="yes", action="ssh" if method == "ssh" else "collect")
    return validate_form(form), form


def preflight(directory, profile):
    """Check the current scheduler account locally without authenticating to any endpoint."""
    try:
        credentials = vault(directory, profile, "read")
    except Exception:  # noqa: BLE001 - never emit keyring diagnostics or credentials
        return ["Native credential store unavailable or no matching workspace and profile"]
    failures = []
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            probe = Path(tmp) / "write-check"
            publish_text(probe, "test")
            if probe.read_text() != "test":
                failures.append("Workspace file verification failed")
        for idx, cfg in enumerate(profile):
            method = cfg["method"]
            label = f"Profile entry {idx + 1} ({method})"
            try:
                auth = credentials[str(idx)]
                if method in ("ssh", "snmp"):
                    ips, _ = local_form(cfg, auth)
                    if method == "ssh":
                        import asyncssh

                        from .local_ssh import known_hosts

                        hosts = asyncssh.read_known_hosts(str(known_hosts()))
                        for ip in ips:
                            keys, cas, revoked, *_ = hosts.match(ip, ip, None)
                            if not any(k not in revoked for k in (*keys, *cas)):
                                failures.append(label + " missing trusted host key")
                                break
                    else:
                        from pysnmp.hlapi.v3arch import asyncio as snmp

                        from .local_snmp import available

                        if not available() or not snmp.UsmUserData:
                            failures.append(label + " missing SNMP dependencies")
                elif method == "teams":
                    workflow_host(auth["webhook"])
                elif not auth["secret" if method == "central" else "token"].strip():
                    failures.append(label + " empty credential")
                if method == "jira" and not re.fullmatch("[A-Z][A-Z0-9_]{1,39}", cfg["project"]):
                    failures.append(label + " invalid project")
            except (ImportError, OSError, KeyError, TypeError, ValueError, AttributeError):
                failures.append(label + " check credentials, dependencies and SSH trust settings")
    finally:
        credentials.clear()
    return failures


def deliver_once(directory, model, config, auth, payload):
    # Reserve before opening the connection. A timeout may happen after a ticket was created.
    target = auth["webhook"] if config["method"] == "teams" else [config["host"], config.get("project")]
    key = digest([config["method"], target, model])
    base = directory / ("network-delivery-" + key)
    started = base.with_suffix(".started")
    accepted = base.with_suffix(".accepted")
    if accepted.exists():
        raise SystemExit("Service already accepted this sample for this destination. Nothing sent.")
    try:
        publish_text(started, datetime.now(UTC).isoformat())
    except FileExistsError:
        raise SystemExit(
            "Delivery in progress or outcome unknown. Check the destination. Nothing resent."
        ) from None
    send(config, auth, payload)
    publish_text(accepted, datetime.now(UTC).isoformat())


def collect_once(directory, profile, secrets, observations=None):
    devices = []
    bundle = None
    started = datetime.now(UTC)
    for i, cfg in enumerate(profile):
        method = cfg["method"]
        if method in DELIVERY:
            continue
        auth = secrets[str(i)]
        if method == "central":
            client = Central(regional_base(cfg["region"]), None, cfg["username"], auth["secret"])
            try:
                bundle = configuration_audit(
                    client, identity_guard=lambda b: verify_workspace_identity(directory, b)
                )
            finally:
                client.token = client.client_id = client.client_secret = None
            label = verify_workspace_identity(directory, bundle)
            if label:
                bundle["tenant_name"] = label
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
            write_private(directory / snapshot_filename(stamp, label or ""), bundle, compact=True)
            continue
        addresses, form = local_form(cfg, auth)
        credentials = {k: v for k, v in form.items() if k not in ("addresses", "authorized", "action")}
        try:
            for d in asyncio.run(collect(addresses, credentials, lambda: None)):
                devices.append(dict(d, method="SSH" if method == "ssh" else "SNMPv3"))
        finally:
            credentials.clear()
            form.clear()
    if not devices and not bundle:
        raise ValueError("No collection source")
    report = (
        {"devices": devices, "started": started.isoformat(), "finished": datetime.now(UTC).isoformat()}
        if devices
        else None
    )
    extras = None
    if observations:
        from .operations_review import capture_time

        extra = history.read_json(observations)
        when = capture_time(extra.get("captured"))
        if not when or abs((started - when).total_seconds()) > 900:
            raise ValueError("Only fresh instrument readings are accepted")
        extras = extra["measurements"]
    model = build(bundle, report, measurements=extras)
    model.update(monitor=digest(profile), monitor_started=started.isoformat())
    if extras:
        model["external_at"] = when.isoformat()
    return history.save(directory, model)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("store", "forget", "preflight", "collect", "verify", "monthly", "checkmk", "preview", "send"),
    )
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--expectations", type=Path, help="Private expected device and link JSON for verify")
    parser.add_argument(
        "--authorized", action="store_true", help="I have permission to read these configured systems"
    )
    parser.add_argument("--every-minutes", type=int)
    parser.add_argument("--monthly", action="store_true")
    parser.add_argument("--month")
    parser.add_argument("--max-age-minutes", type=int, default=1440)
    parser.add_argument("--service", choices=DELIVERY)
    parser.add_argument("--sample")
    parser.add_argument("--confirm-send", help="Exact preview digest for a single delivery")
    args = parser.parse_args(argv)
    if args.max_age_minutes < 1:
        parser.error("Use a positive sample age")
    if args.action == "verify" and not args.expectations:
        parser.error("verify requires --expectations")
    if args.every_minutes is not None and (args.action != "collect" or not 5 <= args.every_minutes <= 43200):
        parser.error("Choose a collection interval from 5 to 43200 minutes")
    try:
        directory = args.directory.resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("Select a private directory")
        if args.action == "monthly":
            print(monthly(directory, args.month), "observations in report period")
            return
        if args.action == "checkmk":
            names = history.files(directory)
            if not names:
                print('3 "Aruba network" - No saved samples')
                return
            try:
                model = history.load(directory, names[0])
                if not network_checks.current(model, timedelta(minutes=args.max_age_minutes), datetime.now(UTC)):
                    print('3 "Aruba network" - Sample stale or timestamp unverified')
                    return
                print(integration(model, "checkmk"), end="")
            except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
                print('3 "Aruba network" - Latest sample unreadable')
            return
        if not args.profile:
            parser.error("--profile is required")
        profile = configuration(args.profile)
        if args.action in ("preflight", "verify"):
            if args.action == "preflight":
                failures = preflight(directory, profile)
                success = "Local profile, credential store and workspace checks passed. No endpoint contacted."
            else:
                reference = network_checks.read_reference(args.expectations)
                failures = network_checks.verify(directory, profile, reference, args.max_age_minutes)
                success = f"Two monitor samples matched {len(reference[0])} expected devices and {len(reference[1])} links. No endpoint contacted."
            if failures:
                for failure in failures[:100]:
                    print(failure, file=sys.stderr)
                parser.exit(1, f"{len(failures)} checks need review.\n")
            print(success)
            return
        if args.action in ("store", "forget"):
            vault(directory, profile, args.action)
            return
        if args.action in ("preview", "send"):
            config = next((c for c in profile if c["method"] == args.service), None)
            if not config or not args.sample:
                parser.error("Choose a configured --service and an exact --sample")
            model = history.load(directory, args.sample)
            payload = integration(model, args.service, config.get("project", ""))
            auth = None
            destination = config.get("host")
            if args.service == "teams":
                auth = vault(directory, profile, "read")[str(profile.index(config))]
                destination = workflow_host(auth["webhook"])
            confirmation = digest(
                [str(directory), profile, args.sample, payload, auth and digest(auth["webhook"])]
            )
            if args.action == "preview":
                print("Destination", destination)
                print(json.dumps(payload, indent=2))
                print("Confirmation digest", confirmation)
                return
            if args.confirm_send != confirmation:
                parser.error("Preview and confirm this exact destination and sample before sending")
            if auth is None:
                auth = vault(directory, profile, "read")[str(profile.index(config))]
            deliver_once(directory, model, config, auth, payload)
            print("Service accepted the request")
            return
        if not args.authorized:
            parser.error("Confirm permission with --authorized")
        while True:
            try:
                with workspace_collection_lock(directory):
                    secrets = vault(directory, profile, "read")
                    try:
                        name = collect_once(directory, profile, secrets, args.observations)
                    finally:
                        secrets.clear()
                    print("Saved", name, flush=True)
                    if args.monthly:
                        previous = datetime.now(UTC).replace(day=1) - timedelta(days=1)
                        monthly(directory, previous.strftime("%Y-%m"))
            except Exception:
                if not args.every_minutes:
                    raise
                print(
                    "Collection or reporting failed. Check service access and workspace.",
                    file=sys.stderr,
                    flush=True,
                )
            if not args.every_minutes:
                return
            time.sleep(args.every_minutes * 60)
    except Exception:  # noqa: BLE001 - prevent credentials in vendor error messages
        parser.exit(
            1,
            "Operation unavailable. Check profile, native credential store, permissions and workspace. Check delivery status before retrying.\n",
        )


if __name__ == "__main__":
    main()
