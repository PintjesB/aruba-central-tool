"""Optional SNMPv3 authPriv transport. Fixed system, chassis, LLDP, telemetry and syslog reads only."""
import asyncio
from datetime import datetime
from importlib.util import find_spec

from .local_network import targets
from .log_review import Review, sample

SYSLOG = (1, 3, 6, 1, 2, 1, 192, 1, 2, 1)

SYSTEM = (1, 3, 6, 1, 2, 1, 1)
ENTITY = (1, 3, 6, 1, 2, 1, 47, 1, 1, 1, 1)
LLDP = (1, 0, 8802, 1, 1, 2, 1)
LOCAL = LLDP + (3,)
REMOTE = LLDP + (4, 1, 1)
LIMIT = 128


def available():
    return all(find_spec(name) is not None for name in ("pysnmp", "cryptography"))


def text(value):
    if not isinstance(value, bytes):
        return ""
    return "".join(c if c.isprintable() else " " for c in value[:256].decode("utf-8", "replace")).strip()


def identifier(subtype, value, *, port=False):
    """Preserve raw typed octets for joins, independently of display decoding."""
    if not isinstance(value, bytes) or not 1 <= len(value) <= 255:
        return "", ""
    is_mac = subtype == (3 if port else 4)
    if is_mac:
        return (value.hex(":"), f"{subtype}:{value.hex()}" if len(value) == 6 and any(value) else "")
    if subtype == (4 if port else 5):
        from ipaddress import ip_address
        if (value[0], len(value)) in ((1, 5), (2, 17)):
            return str(ip_address(value[1:])), f"{subtype}:{value.hex()}"
        return value.hex(":"), ""
    label = text(value)
    return label, f"{subtype}:{value.hex()}" if label and subtype in range(1, 8) else ""


class Unavailable(Exception):
    pass


def checked(reply):
    indication, status, _, values = reply
    if indication or status or not values:
        raise Unavailable()
    return values


def primitive(value):
    from pyasn1.type import univ
    # noSuchObject, noSuchInstance and endOfMibView all derive from Null,
    # which pyasn1 also considers an OctetString.
    if isinstance(value, univ.Null):
        return None
    if isinstance(value, univ.OctetString):
        return value.asOctets()
    if isinstance(value, univ.ObjectIdentifier):
        return tuple(value)
    if isinstance(value, univ.Integer):
        return int(value)
    return None


class Reader:
    def __init__(self, api, engine, user, target):
        self.api = api
        self.args = (engine, user, target, api.ContextData())

    def variable(self, oid):
        return self.api.ObjectType(self.api.ObjectIdentity(oid))

    async def get(self, oids):
        result = {}
        for start in range(0, len(oids), 8):
            batch = oids[start:start + 8]
            reply = await self.api.get_cmd(*self.args, *(self.variable(oid) for oid in batch), lookupMib=False)
            values = checked(reply)
            if [tuple(name) for name, _ in values] != batch:
                raise Unavailable()
            result.update((tuple(name), primitive(value)) for name, value in values)
        return result

    async def column(self, prefix, limit=LIMIT):
        cursor = prefix
        result = {}
        for _ in range(40):
            reply = await self.api.bulk_cmd(*self.args, 0, 12, self.variable(cursor), lookupMib=False)
            for name, value in checked(reply):
                oid = tuple(name)
                val = primitive(value)
                if oid[:len(prefix)] != prefix or val is None:
                    return result, False
                if oid <= cursor:
                    raise Unavailable()
                if len(result) >= limit:
                    return result, True
                result[oid[len(prefix):]] = val
                cursor = oid
        return result, True


async def hardware(reader, row):
    classes, limited = await reader.column(ENTITY + (5,), 256)
    chassis = [idx for idx, value in classes.items() if value == 3 and len(idx) == 1]
    if limited or len(chassis) != 1:
        return
    fields = {"model": 13, "serial": 11, "software": 10}
    oids = {key: ENTITY + (column,) + chassis[0] for key, column in fields.items()}
    raw = await reader.get(list(oids.values()))
    row.update({key: text(raw[oid]) for key, oid in oids.items()})


async def lldp(reader, row):
    try:
        local = await reader.get([LOCAL + (1, 0), LOCAL + (2, 0)])
        row["chassis"], row["chassis_key"] = identifier(local[LOCAL + (1, 0)], local[LOCAL + (2, 0)])
    except Unavailable:
        row["chassis"] = row["chassis_key"] = ""
    # Time mark, local LLDP port number, remote index. Never zip columns by position.
    ids, limited = await reader.column(REMOTE + (5,))
    indexes = [key for key, val in ids.items() if len(key) == 3 and isinstance(val, bytes) and val]
    if not indexes:
        row["lldp"] = "No rows returned" if not ids and not limited else "Incomplete"
        return
    row["lldp"] = "Incomplete"
    for idx in indexes:
        # Re-read the identity in the same response as the port and name.
        # A neighbor may have aged out or changed during the initial walk.
        remote = await reader.get([REMOTE + (col,) + idx for col in (4, 5, 6, 7, 9)])
        if remote[REMOTE + (5,) + idx] != ids[idx]:
            continue
        chassis, key = identifier(remote[REMOTE + (4,) + idx], ids[idx])
        remote_port, _ = identifier(remote[REMOTE + (6,) + idx], remote[REMOTE + (7,) + idx], port=True)
        row["neighbors"].append({"local_number": idx[1], "local_port": "", "name": text(remote[REMOTE + (9,) + idx]),
                                 "chassis": chassis, "chassis_key": key, "remote_port": remote_port})
    ports = sorted({peer["local_number"] for peer in row["neighbors"]})
    prefix = LOCAL + (7, 1)
    local_ports = await reader.get([prefix + (col, number) for number in ports for col in (2, 3, 4)])
    for peer in row["neighbors"]:
        number = peer["local_number"]
        label, _ = identifier(local_ports[prefix + (2, number)], local_ports[prefix + (3, number)], port=True)
        peer["local_port"] = label or text(local_ports[prefix + (4, number)])
    if limited:
        row["lldp"] = "Row limit reached"
    elif len(row["neighbors"]) == len(ids) and all(p["chassis_key"] and p["local_port"] and p["remote_port"]
                                         for p in row["neighbors"]):
        row["lldp"] = "Observed"


async def logs(reader, row):
    # RFC 5676 SYSLOG-MSG-MIB is optional. Recheck severity together with
    # the message because a circular log can change during the walk.
    result = row["logs"] = sample()
    levels, limited = await reader.column(SYSLOG + (3,))
    if not levels:
        return
    review = Review()
    result["status"] = "Partial"
    try:
        for index, level in levels.items():
            if len(index) != 1 or type(level) is not int or not 0 <= level <= 7:
                continue
            if level <= 4:
                severity, stamp, body = [SYSLOG + (column,) + index for column in (3, 5, 11)]
                values = await reader.get([severity, stamp, body])
                if values[severity] != level or not text(values[body]):
                    continue
                reference = f"Index {index[0]} · severity {level}"
                try:
                    when = datetime.fromisoformat(text(values[stamp]))
                except ValueError:
                    pass  # NILVALUE, absent or invalid timestamp. Keep the table index.
                else:
                    if when.tzinfo is not None:
                        reference += " · " + when.isoformat()
                review.add(row["ip"], "SNMPv3 syslog", text(values[body]),
                           0 if level <= 2 else level-2, reference)
            result["checked"] += 1
        if not limited and result["checked"] == len(levels):
            result["status"] = "Sampled"
    finally:
        result["tasks"] = review.tasks()


async def inventory(reader, row):
    fields = {"name": 5, "description": 1, "location": 6, "uptime": 3}
    oids = {key: SYSTEM + (col, 0) for key, col in fields.items()}
    data = await reader.get(list(oids.values()))
    if not any(isinstance(v, int) or text(v) for v in data.values()):
        raise Unavailable()
    for key, oid in oids.items():
        if key == "uptime":
            if isinstance(data[oid], int):
                row["uptime_seconds"] = data[oid] // 100
        else:
            row[key] = text(data[oid])
    row["lldp"] = "Unavailable"
    for read, seconds in ((lldp, 14), (hardware, 5), (logs, 5)):
        try:
            async with asyncio.timeout(seconds):
                await read(reader, row)
        except (Unavailable, TimeoutError):
            continue


async def read_device(address, credentials):
    """One validated endpoint, one explicit security profile and no fallback."""
    import pysnmp.hlapi.v3arch.asyncio as api
    if targets(address) != [address]:
        raise ValueError("Expected one private IPv4 address.")
    protocols = {"sha256": api.USM_AUTH_HMAC192_SHA256, "sha1": api.USM_AUTH_HMAC96_SHA}
    user = api.UsmUserData(credentials["username"].encode(), credentials["auth"].encode(),
                           credentials["privacy"].encode(), authProtocol=protocols[credentials["algorithm"]],
                           privProtocol=api.USM_PRIV_CFB128_AES)
    engine = api.SnmpEngine()
    row = {"ip": address, "neighbors": []}
    try:
        async with asyncio.timeout(42):
            target = await api.UdpTransportTarget.create((address, 161), timeout=2, retries=0)
            from .network_telemetry import measure
            reader = Reader(api, engine, user, target)
            await inventory(reader, row)
            await measure(reader, row)
    except (Unavailable, TimeoutError):
        if "lldp" not in row:
            row["error"] = "No authenticated system data"
    finally:
        engine.close_dispatcher()
    return row
