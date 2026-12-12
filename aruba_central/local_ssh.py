"""Authenticated, pinned-host SSH reads with fixed Aruba CLI profiles."""

import asyncio
import re
from importlib.util import find_spec
from pathlib import Path

from .local_network import targets
from .log_review import Review, sample

COMMANDS = {
    "cx": ("show system", "show lldp local-device", "show lldp neighbor-info detail", "show events -r"),
    "switch": ("show system", "show lldp info local-device", "show lldp info remote-device", "show logging -r"),
    "wlc": ("show version", "show inventory", "show lldp neighbor", "show log system 100"),
}
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
PROMPT = re.compile(r"(?:[\w.:-]+|\([\w. :-]+\)\s*\*?\s*(?:\[[\w. /:-]+\])?)\s*[>#]")
MORE = re.compile(r"(?i)(?:--\s*more\s*--|--\s*more\s*--[^\r\n]{1,100}quit[^\r\n]*)\s*$")
DENIED = re.compile(
    r"(?im)^[ \t]*(?:%[ \t]*)?(?:invalid (?:input|command)|access denied|incomplete command|"
    r"permission denied|authorization failed|unknown command|not authorized|ambiguous command)"
)
MAC = r"(?:[a-f0-9]{2}[:-]){5}[a-f0-9]{2}|[a-f0-9]{6}-[a-f0-9]{6}|(?:[a-f0-9]{2} ){5}[a-f0-9]{2}|[a-f0-9]{12}"
STAMP = re.compile(
    r"\b(?:\d{4}-\d\d-\d\d[T ]|\d\d/\d\d/\d{2,4}\s+|[A-Z][a-z]{2}\s+\d{1,2}\s+)"
    r"\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)?"
)
LEVEL = re.compile(
    r"(?:^|[<|\[\s])(?:LOG_)?(EMERG(?:ENCY)?|ALERT|CRIT(?:ICAL)?|FATAL|ERR(?:OR)?|"
    r"WARN(?:ING)?|NOTICE|INFO(?:RMATIONAL)?|DEBUG)(?=[>\]|:\s]|$)",
    re.IGNORECASE,
)


def available():
    return find_spec("asyncssh") is not None


def known_hosts():
    return Path.home() / ".ssh" / "known_hosts"


def field(body, labels):
    match = re.search(r"(?im)^[ \t]*(?:" + labels + r")[ \t]*[:=][ \t]*([^\r\n]+)", body)
    return match[1].strip()[:160] if match else ""


def chassis(value):
    if re.fullmatch(MAC, value, re.IGNORECASE):
        raw = bytes.fromhex(re.sub("[:-]", "", value))
        if any(raw) and raw != b"\xff" * 6:
            return raw.hex(":"), "4:" + raw.hex()
    return value[:80], ""


def system(row, platform, body):
    if platform == "switch":
        # ArubaOS-Switch prints two labelled columns on some revisions.
        body = re.sub(r"(?i)(?<![ \t])[ \t]{2,}(?=[a-z][a-z #_-]{1,28}:[ \t])", "\n", body)
    for key, labels in (
        ("name", "System Name|Hostname|Host Name"),
        ("model", "Product Name|Product Model|Model|Product SKU"),
        ("serial", "(?:System |Chassis )?Serial(?: Number| *#)"),
        ("software", "Software revision|ArubaOS-CX Version|Software Version|Firmware Version"),
        ("description", "System Description|Description"),
        ("uptime", "Up Time|System Up Time|Uptime"),
    ):
        value = field(body, labels)
        if value and not row.get(key):
            row[key] = value
    for key, labels in (("cpu_pct", "CPU (?:usage|utilization)"), ("memory_pct", "Memory (?:usage|utilization)")):
        value = field(body, labels)
        match = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*%", value)
        if match and float(match[1]) <= 100:
            row.setdefault("metrics", {})[key] = float(match[1])
    if platform == "wlc":
        version = re.search(r"(?im)^.*?\(MODEL:\s*([\w-]+)\),?\s*Version\s+([\w.-]+)", body)
        if version:
            row.update(model=version[1], software=version[2])
        uptime = re.search(r"(?im)^([\w.-]+) uptime is (.{1,120})", body)
        if uptime:
            row.update(name=uptime[1], uptime=uptime[2])
    else:
        identity = field(body, "Chassis[- ]ID")
        if identity:
            row["chassis"], row["chassis_key"] = chassis(identity)


def neighbors(row, platform, body):
    peers = row["neighbors"]

    def append(local, remote, identity, name=""):
        label, key = chassis(identity)
        if len(peers) < 128:
            peers.append(
                {
                    "local_port": local[:80],
                    "remote_port": remote[:80],
                    "chassis": label,
                    "chassis_key": key,
                    "name": name[:160],
                }
            )

    if platform == "cx":
        expected = len(re.findall(r"(?im)^[ \t]*Neighbor Chassis-ID[ \t]*:", body))
        for block in re.split(r"(?im)(?=^[ \t]*Port[ \t]*:)", body):
            local = field(block, "Port")
            if not local:
                continue
            for peer in re.split(r"(?im)(?=^[ \t]*Neighbor Chassis-Name[ \t]*:)", block):
                identity = field(peer, "Neighbor Chassis-ID")
                if identity:
                    append(local, field(peer, "Neighbor Port-ID"), identity, field(peer, "Neighbor Chassis-Name"))
    else:
        expected = 0
        name_at = next(
            (m.start() for line in body.splitlines() if (m := re.search("Sys(?:tem)? Name", line, re.IGNORECASE))),
            -1,
        )
        for line in body.splitlines():
            if platform == "switch":
                if not re.match(r"^\s*[a-z]*\d[\w/-]*\s*\|", line, re.IGNORECASE):
                    continue
                expected += 1
                match = re.match(r"^\s*(\S+)\s*\|\s*(" + MAC + r")\s+(\S+)(.*)", line, re.IGNORECASE)
                if match:
                    # Port description and system name are separate fixed-width fields.
                    name = line[name_at:].strip() if name_at >= 0 else ""
                    append(match[1], match[3], match[2], name)
            else:
                if not re.match(r"^\s*(?:GE|FE|XGE|eth|port-channel)\d", line, re.IGNORECASE):
                    continue
                expected += 1
                match = re.match(r"^\s*(\S+)\s+(" + MAC + r")\s+\S+\s+(\S+)\s+\d+\b", line, re.IGNORECASE)
                if match:
                    append(match[1], match[3], match[2])
    if peers:
        row["lldp"] = (
            "Observed"
            if len(peers) == expected and all(p["chassis_key"] and p["remote_port"] for p in peers)
            else "Incomplete"
        )
    elif re.search(r"(?i)no (?:lldp )?neighbors|total (?:neighbors|entries)\s*:\s*0\b", body):
        row["lldp"] = "No rows returned"
    elif body.strip():
        row["lldp"] = "Incomplete"


def logs(address, command, body, truncated=False):
    review, result = Review(), sample()
    skipped = False
    for number, line in enumerate(body.splitlines(), 1):
        line = line.strip()[:2048]
        stamp = STAMP.search(line)
        single = re.match(r"^([IWDME])\s+\d{2}/\d{2}/", line)
        level = LEVEL.search(line)
        if single:
            severity = single[1]
        elif level and (stamp or level.start() == 0 or line[level.start()] in "<|["):
            severity = level[1].upper()
        else:
            skipped |= bool(stamp)
            continue
        result["checked"] += 1
        if severity.startswith(("I", "D", "N")):
            continue
        if severity.startswith("W"):
            priority = 2
        elif severity in ("E", "ERR", "ERROR"):
            priority = 1
        else:
            priority = 0
        code = re.search(r"(?i)\bEvent\|(\d{1,10})\||\b\d\d:\d\d:\d\d\s+(\d{5})\b|<(\d{4,8})>", line)
        ref = f"Line {number} · {severity}" + (f" · {stamp[0]}" if stamp else "")
        review.add(address, command, line, priority, ref, code=next(filter(None, code.groups())) if code else "")
    if result["checked"]:
        result.update(status="Partial" if truncated or skipped else "Sampled", tasks=review.tasks())
    return result


async def response(process, prompt=None):
    """Stop at the exact session prompt. Bound pager and output even for a noisy peer."""
    data, pages, received = "", 0, 0
    for _ in range(512):
        try:
            async with asyncio.timeout(3):
                chunk = await process.stdout.read(min(8192, 131072 - received))
        except TimeoutError:
            break
        if not chunk:
            break
        received += len(chunk)
        data += chunk.decode("utf-8", "replace")
        tail = ANSI.sub("", data[-512:]).replace("\r", "\n").rstrip(" \t")
        last = tail.rstrip().rsplit("\n", 1)[-1].strip()
        if (prompt and last == prompt) or (prompt is None and PROMPT.fullmatch(last)):
            clean = ANSI.sub("", data).replace("\r\n", "\n").replace("\r", "\n")
            return clean.rstrip().rpartition("\n")[0], last
        if received >= 131072 or pages >= 20:
            break
        if MORE.search(tail):
            pages += 1
            data = MORE.sub("", ANSI.sub("", data))
            process.stdin.write(b" ")
        elif prompt is None and re.search("press any key to continue", tail, re.IGNORECASE) and not pages:
            pages += 1
            process.stdin.write(b" ")
    # A timeout, closed channel or size cap invalidates the last unfinished
    # line. Do not send further commands unless the prompt was seen.
    return ANSI.sub("", data).rpartition("\n")[0], None


async def read_device(address, credentials):
    import asyncssh

    commands = COMMANDS[credentials["platform"]]
    if targets(address) != [address]:
        raise ValueError("Expected one private IPv4 address.")
    row = {"ip": address, "neighbors": [], "lldp": "Unavailable", "logs": sample()}
    path = known_hosts()
    if not path.is_file():
        return dict(row, error="Missing SSH known_hosts")
    try:
        async with (
            asyncio.timeout(35),
            asyncssh.connect(
                address,
                port=22,
                config=None,
                known_hosts=str(path),
                username=credentials["username"],
                password=credentials["password"],
                client_keys=None,
                agent_path=None,
                preferred_auth="password",
                public_key_auth=False,
                kbdint_auth=False,
                disable_trivial_auth=True,
                login_timeout=10,
                connect_timeout=10,
            ) as connection,
        ):
            process = await connection.create_process(
                term_type="vt100", term_size=(200, 1000), encoding=None, stderr=asyncssh.STDOUT
            )
            async with asyncio.timeout(5):
                _, prompt = await response(process)
            if not prompt:
                return dict(row, error="Unsupported SSH prompt")
            for index, command in enumerate(commands):
                process.stdin.write(command.encode("ascii") + b"\n")
                async with asyncio.timeout(8):
                    body, ready = await response(process, prompt)
                body = body.replace(credentials["password"], "[hidden]")
                if not DENIED.search(body):
                    if index < 2:
                        system(row, credentials["platform"], body)
                    elif index == 2:
                        neighbors(row, credentials["platform"], body)
                        if not ready:
                            row["lldp"] = "Incomplete"
                    else:
                        row["logs"] = logs(address, command, body, not ready)
                if not ready:
                    break
    except asyncssh.HostKeyNotVerifiable:
        return dict(row, error="Unknown or changed SSH host key")
    except asyncssh.PermissionDenied:
        return dict(row, error="SSH authentication denied")
    except (asyncssh.Error, OSError, ValueError, TimeoutError):
        row["warning"] = "SSH session interrupted"
    if not any(row.get(k) for k in ("name", "model", "serial", "description", "software")):
        row["error"] = row.get("warning", "System details unavailable")
    return row
