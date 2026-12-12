"""Bounded Central device events. Never persist free text or pagination tokens."""

import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from .api_coverage import EVENTS_PATH
from .central_tool import APIError, audit_progress, health_serial
from .log_review import Review, sample

SITE_LIMIT, PAGE_LIMIT, PAGE_SIZE = 50, 3, 200
SOURCES = ("Switch", "Gateway", "Access Point", "Bridge")


def capture_events(client, records, progress=None, now=None, *, persona=None):
    end = (now or datetime.now(UTC)) - timedelta(seconds=1)
    end = end.replace(microsecond=end.microsecond // 1000 * 1000)
    start = end - timedelta(hours=24)

    def stamp(value):
        return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    # Resolve serial uniqueness against the full inventory even in a persona-specific run.
    serials = Counter(health_serial(r.get("inventory")) for r in records)
    if persona:
        records = [r for r in records if r.get("identity", {}).get("persona") == persona]
    devices = [r["inventory"] for r in records if isinstance(r.get("inventory"), dict)]
    sites = defaultdict(set)
    for row in devices:
        serial, site = health_serial(row), str(row.get("siteId", ""))
        if serial and serials[serial] == 1 and re.fullmatch("[0-9]{1,32}", site):
            sites[site].add(serial)
    results = []
    review = Review()
    result = dict(
        sample(),
        persona=persona,
        start=stamp(start),
        end=stamp(end),
        sites=results,
        unscoped=len(records) - sum(map(len, sites.values())),
        omitted_sites=max(0, len(sites) - SITE_LIMIT),
    )
    selected = sorted(sites)[:SITE_LIMIT]
    for i, site in enumerate(selected):
        audit_progress(progress, "Device events", i, len(selected), "Reading recent Central events")
        params = {
            "context-type": "SITE",
            "context-identifier": site,
            "site-id": site,
            "start-at": stamp(start),
            "end-at": stamp(end),
            "sort": "timeAt desc",
            "limit": PAGE_SIZE,
            "filter": "sourceType in ('Switch','Gateway','Access Point','Bridge')",
        }
        info = {"site": site, "status": "Partial", "checked": 0, "skipped": 0}
        results.append(info)
        seen, cursors = set(), set()
        total = None
        for _ in range(PAGE_LIMIT):
            try:
                payload = client.get(EVENTS_PATH, **params)
            except APIError as exc:
                if exc.status in (401, 429):
                    raise
                info["status"] = f"HTTP {exc.status}"
                break
            except (OSError, RuntimeError, ValueError):
                info["status"] = "Read failed"
                break
            batch = payload.get("events") if isinstance(payload, dict) else None
            if not isinstance(batch, list) or len(batch) > PAGE_SIZE:
                info["status"] = "Invalid event page"
                break
            if "count" not in payload:
                info["status"] = "Missing page count"
            elif type(payload["count"]) is not int or payload["count"] != len(batch):
                info["status"] = "Inconsistent page count"
                break
            if "total" in payload:
                value = payload["total"]
                if type(value) is not int or value < 0 or (total is not None and value != total):
                    info["status"] = "Inconsistent event total"
                    break
                total = value
            for row in batch:
                if not add_event(review, row, site, sites[site], start, end, seen):
                    info["skipped"] += 1
                else:
                    info["checked"] += 1
            cursor = payload.get("next")
            if cursor in (None, ""):
                if not info["skipped"] and total == info["checked"] and info["status"] == "Partial":
                    info["status"] = "Observed"
                break
            if not isinstance(cursor, str) or len(cursor) > 2048 or cursor in cursors or not batch:
                break
            cursors.add(cursor)
            params["next"] = cursor
        else:
            info["status"] = "Page limit reached"
        result["checked"] += info["checked"]
    if results:
        audit_progress(progress, "Device events", len(selected), len(selected), "Checked Central event coverage")
        result["status"] = (
            "Observed"
            if all(r["status"] == "Observed" for r in results)
            and not result["omitted_sites"]
            and not result["unscoped"]
            else "Partial"
        )
    result["tasks"] = review.tasks()
    return result


def add_event(review, row, site, serials, start, end, seen):
    serial = health_serial(row)
    if not serial or serial not in serials or str(row.get("siteId", site)) != site:
        return False
    uid, code = row.get("eventIdentifier"), row.get("eventId")
    if (
        not isinstance(uid, str)
        or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,128}", uid)
        or uid in seen
        or not isinstance(code, str)
        or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,64}", code)
        or row.get("sourceType") not in SOURCES
        or row.get("severity") not in ("negative", "neutral", "positive")
    ):
        return False
    try:
        when = datetime.fromisoformat(row["timeAt"])
        if not start <= when <= end:
            return False
    except (TypeError, ValueError, KeyError):
        return False
    seen.add(uid)
    if row["severity"] == "negative":
        message = " ".join(
            row[k][:512] for k in ("eventName", "category", "reason", "description") if isinstance(row.get(k), str)
        )
        review.add(serial, "Central events", message, 1, f"{when.isoformat()} · {uid}", code=code)
    return True
