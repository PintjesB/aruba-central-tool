"""Private, explicitly scoped SNMPv3 and SSH inventory, independent of Central captures."""
import asyncio
import re
import secrets
from collections import defaultdict, deque
from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv4Network
from threading import Lock, Thread

PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
MAX_DEVICES = 32
MAX_RETIRED_LOCAL_IDS = 32


def targets(text):
    """Validate the entire list before opening any transport. No DNS or ranges."""
    addresses = []
    for item in re.split(r"[,;\s]+", text.strip()):
        if not item:
            continue
        try:
            ip = IPv4Address(item)
        except ValueError:
            raise ValueError("Enter individual IPv4 addresses without names, ranges or ports.") from None
        if not any(ip in block and ip not in (block.network_address, block.broadcast_address)
                   for block in PRIVATE):
            raise ValueError("Use private management addresses in 10/8, 172.16/12 or 192.168/16.")
        if item not in addresses:
            addresses.append(item)
        if len(addresses) > MAX_DEVICES:
            raise ValueError(f"Enter up to {MAX_DEVICES} different addresses per collection.")
    if not addresses:
        raise ValueError("Enter at least one device address.")
    return addresses


def validate_form(form):
    if form.get("action") == "ssh":
        from .local_ssh import COMMANDS
        if (set(form) != {"action", "addresses", "username", "password", "platform", "authorized"}
                or form["authorized"] != "yes" or form["platform"] not in COMMANDS):
            raise ValueError("Confirm permission and select the device operating system.")
        for key, size in (("username", 64), ("password", 256)):
            if not form[key].strip() or not form[key].isprintable() or len(form[key].encode()) > size:
                raise ValueError("Use an SSH username up to 64 bytes and a password up to 256 bytes.")
        return targets(form["addresses"])
    if (set(form) != {"action", "addresses", "username", "auth", "privacy", "algorithm", "authorized"}
            or form["action"] != "collect" or form["authorized"] != "yes"
            or form["algorithm"] not in ("sha256", "sha1")):
        raise ValueError("Confirm permission to read these devices and complete the form.")
    addresses = targets(form["addresses"])
    for key in ("username", "auth", "privacy"):
        value = form[key]
        lower, upper = (1, 32) if key == "username" else (8, 128)
        if not lower <= len(value.encode("utf-8")) <= upper or not value.isprintable() or not value.strip():
            raise ValueError("Use a username of 1–32 bytes and two passphrases of 8–128 bytes each.")
    return addresses


def topology(devices):
    """A port observation stays directed. Never infer identity from display names."""
    by_chassis = defaultdict(list)
    for device in devices:
        if device.get("chassis_key"):
            by_chassis[device["chassis_key"]].append(device["ip"])
    observations = []
    for device in devices:
        for peer in device["neighbors"]:
            matches = by_chassis.get(peer.get("chassis_key"), [])
            target = matches[0] if len(matches) == 1 and matches[0] != device["ip"] else None
            observations.append({**peer, "source": device["ip"], "target": target,
                                 "identity": "matched" if target else "ambiguous" if matches else "unlinked"})
    return observations


async def collect(addresses, credentials, progress):
    if "platform" in credentials:
        from .local_ssh import planned_checks, read_device
    else:
        from .local_snmp import read_device
    slots = asyncio.Semaphore(4)

    async def one(address):
        async with slots:
            try:
                result = await read_device(address, credentials)
            except Exception:  # noqa: BLE001 - sanitize third-party transport failures per device
                # Raw protocol exceptions can include identifiers or credentials.
                result = {"ip": address, "neighbors": [], "error": "Device read failed"}
            finally:
                progress()
            if "platform" in credentials:
                result["role"] = "Controller" if credentials["platform"] == "wlc" else "Switch"
                if not result.get("checks"):
                    # The transport may have run before an unexpected error.
                    # Preserve this device without implying commands were sent.
                    result["checks"] = planned_checks(credentials["platform"], "Unknown")
            return result

    return await asyncio.gather(*(one(ip) for ip in addresses))


class ExpiredLocalCollection(ValueError):
    """A previously held local result in this workspace has been retired."""


class LocalNetwork:
    """One bounded job and a single in-memory result per workspace."""
    def __init__(self):
        self.lock = Lock()
        self.running = False
        self.done = self.total = 0
        self.report = None
        self._retired = deque(maxlen=MAX_RETIRED_LOCAL_IDS)
        self.notes = {}
        self.error = ""

    def state(self):
        with self.lock:
            return {"running": self.running, "done": self.done, "total": self.total,
                        "report": self.report, "notes": self.notes.copy(), "error": self.error}

    def log_state(self, capture):
        """Resolve one exact local log source; never fall back to another report."""
        with self.lock:
            if self.report and self.report["id"] == capture:
                return self.report, self.notes.copy()
            if capture in self._retired:
                raise ExpiredLocalCollection("This local result has expired.")
            raise ValueError("Invalid local log collection.")

    def _replace_report(self, report):
        # Called under the workspace lock; remember IDs only, never retired evidence.
        if self.report is not None:
            self._retired.append(self.report["id"])
        self.report = report
        self.notes.clear()

    def update_note(self, capture, key, state, note):
        with self.lock:
            if self.running or not self.report or self.report["id"] != capture:
                raise ValueError("Reopen the latest local collection.")
            self.notes[key] = {"state": state, "note": note}

    def clear(self, capture):
        with self.lock:
            if self.running or not self.report or self.report["id"] != capture:
                raise ValueError("This result has changed. Reopen Local network.")
            self._replace_report(None)
            self.done = self.total = 0
            self.error = ""

    def start(self, form):
        addresses = validate_form(form)
        ssh = form["action"] == "ssh"
        fields = ("username", "password", "platform") if ssh else ("username", "auth", "privacy", "algorithm")
        credentials = {k: form[k] for k in fields}

        def progress():
            with self.lock:
                self.done += 1

        def run():
            report = None
            started = datetime.now(UTC).isoformat(timespec="seconds")
            try:
                devices = asyncio.run(collect(addresses, credentials, progress))
                report = {"id": secrets.token_hex(16), "started": started,
                          "finished": datetime.now(UTC).isoformat(timespec="seconds"),
                          "method": "SSH" if ssh else "SNMPv3",
                          "devices": devices, "observations": topology(devices)}
                if ssh:
                    report["platform"] = credentials["platform"]
            except Exception:  # noqa: BLE001 - never include private input in thread tracebacks
                # Preserve the last completed result when the collector itself fails.
                report = None
            finally:
                credentials.clear()
                with self.lock:
                    if report is None:
                        self.error = "Collection stopped. Check the local dependencies and try again."
                    else:
                        self._replace_report(report)
                    self.running = False

        with self.lock:
            if self.running:
                raise ValueError("A local collection is already running.")
            self.running, self.done, self.total, self.error = True, 0, len(addresses), ""
            try:
                Thread(target=run, daemon=True).start()
            except RuntimeError:
                self.running = False
                raise ValueError("Could not start a local collection.") from None
