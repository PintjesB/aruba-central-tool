"""Turn bounded, read-only log samples into evidence-backed investigation tasks."""

import re

# Keep fixed labels and guidance. Device messages can contain credentials and client data.
RULES = {
    "hardware": (
        r"\b(fan|temperature|overheat\w*|thermal|power supply|psu|hardware)\b",
        "Check hardware health",
        "Check fan, temperature and power status. Verify redundancy and confirm the alarm clears before closing.",
    ),
    "power": (
        r"\b(poe|power over ethernet|power budget)\b",
        "Check PoE delivery",
        "Compare the port demand with the switch power budget. Verify the powered device stays online.",
    ),
    "loop": (
        r"\b(stp|mstp|rstp|bpdu|loop|spanning.tree)\b",
        "Review spanning tree",
        "Compare the LLDP path with the intended uplinks and root bridge. Confirm topology changes stop.",
    ),
    "auth": (
        r"\b(authenticat\w*|radius|tacacs|aaa|802\.1x|eap)\b",
        "Investigate authentication",
        "Compare the failure time with AAA server logs and check time sync and policy. Verify a permitted login succeeds.",
    ),
    "dhcp": (
        r"\bdhcp\w*\b",
        "Check address assignment",
        "Check the VLAN, relay and available leases. Confirm a client obtains the expected address.",
    ),
    "routing": (
        r"\b(ospf|bgp|bfd|vrrp|routing)\b",
        "Check routing peers",
        "Review peer reachability and recent changes. Verify adjacencies and routes recover.",
    ),
    "config": (
        r"\b(config\w*|deploy\w*|provision\w*)\b",
        "Review deployment failure",
        "Compare the intended configuration with device health and recent assignments. Confirm a fresh capture reports successful deployment.",
    ),
    "link": (
        r"\b(link|crc|transceiver|sfp|flap\w*)\b|\b(?:port|interface)\b.{0,48}\b(?:down|offline|disabled)\b",
        "Check the physical link",
        "Check both ends in the LLDP map, optics and error counters. Confirm the link stays up and counters stop increasing.",
    ),
    "other": (
        None,
        "Investigate the event",
        "Find the referenced event in the source log, check impact and recent changes, then confirm the condition has cleared.",
    ),
}
PRIORITIES = ("Critical", "High", "Review")
PORT = re.compile(r"\b(?:port|interface|intf)(?:\s*[:=]\s*|\s+)((?:[a-z]{0,3}\d+)(?:/\d+){0,3})\b", re.IGNORECASE)


def sample(status="Unavailable"):
    return {"status": status, "checked": 0, "tasks": []}


class Review:
    def __init__(self):
        self.groups = {}

    def add(self, device, source, message, priority, reference, *, code="", category=None):
        msg = message[:2048]
        if not category:
            category = next(
                key
                for key, (pattern, *_) in RULES.items()
                if not pattern or re.search(pattern, msg, re.IGNORECASE)
            )
        match = PORT.search(msg)
        port = match[1] if match else ""
        key = device, source, category, port, code
        entry = self.groups.setdefault(
            key,
            {
                "device": device,
                "source": source,
                "category": category,
                "port": port,
                "code": code,
                "priority": priority,
                "count": 0,
                "references": [],
            },
        )
        entry["priority"] = min(priority, entry["priority"])
        entry["count"] += 1
        if len(entry["references"]) < 3:
            entry["references"].append(reference)

    def tasks(self):
        return sorted(self.groups.values(), key=lambda t: (t["priority"], -t["count"], t["device"]))


def health_tasks(bundle):
    from .coverage_evidence import health_records

    review = Review()
    for item in health_records(bundle):
        serial = item["serial"]
        if item["inventory_state"] == "ambiguous":
            continue
        before = len(review.groups)
        state = item["issue_identity_state"]
        if state in ("identity_observed", "request_scope_only"):
            raw = item["active_issue_response"]["raw"]
            for field in (
                "issues",
                "activeIssues",
                "active-issue",
                "active-issues",
                "configPullFailures",
                "configPushFailures",
                "invalidConfig",
                "filteredConfig",
                "items",
            ):
                values = raw.get(field)
                if isinstance(values, list):
                    for i, issue in enumerate(values):
                        if not isinstance(issue, (str, dict)) or not issue:
                            continue
                        if isinstance(issue, dict):
                            if any(k in issue and issue[k] != serial for k in ("serial", "serialNumber")):
                                continue
                            issue = str(issue.get("message", ""))
                        scope = " · request scope only" if state == "request_scope_only" else ""
                        review.add(
                            serial,
                            "Active issues",
                            issue,
                            1,
                            f"{field} #{i + 1}{scope}",
                            code=field,
                            category="config",
                        )
        if len(review.groups) == before and item["summary_state"] == "observed":
            row = item["summaries"][0]
            count = row.get("activeIssues")
            status = re.sub(r"[ -]+", "_", str(row.get("configStatus", "")).lower())
            if (
                (isinstance(count, list) and count)
                or (type(count) is int and count > 0)
                or status in ("failed", "error", "failure", "out_of_sync", "in_sync_with_errors")
            ):
                review.add(
                    serial,
                    "Deployment health",
                    "",
                    1,
                    "Health summary · configStatus / activeIssues",
                    category="config",
                )
    return review.tasks()
