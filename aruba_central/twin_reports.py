"""Private, local-only report rendering. Outbound delivery lives in the explicit CLI."""

import io
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean

from .network_checks import incomplete
from .network_twin import incidents, summary
from .operations_review import capture_time
from .private_xlsx import workbook
from .twin_history import files, load, read_json


def site_scores(model):
    sites = defaultdict(list)
    for node in model["nodes"].values():
        sites[node["site"]].append(node)
    for site, devices in sorted(sites.items()):
        scores = [d["score"] for d in devices if d["score"] is not None]
        yield (site, len(devices), len(scores), round(mean(scores), 1) if scores else "Unknown")


def report_tables(model, brand, history=()):
    stats = summary(model)
    overview = [
        ("Prepared for", brand, "Private network health review"),
        ("Captured", stats["captured"], "Most recent observations in this report"),
        (
            "Health score",
            stats["score"] if stats["score"] is not None else "Unknown",
            f"{stats['scored']} of {stats['devices']} devices scored. Missing evidence is unscored.",
        ),
        ("Issues", stats["issues"], "Review alerts and verify against device records."),
        ("Observed links", stats["links"], "LLDP adjacency cannot prove forwarding."),
    ]
    nodes = model["nodes"]
    tasks = [
        (nodes[r["id"]]["name"], r["title"], r["event"]["count"], len(r["related"]), r["action"])
        for r in incidents(model)
    ]
    readings = [
        (n["name"], k, v, n.get("metric_sources", {}).get(k))
        for n in nodes.values()
        for k, v in n["values"].items()
    ]
    coverage = [("Central", key, value) for key, value in model.get("coverage", {}).items()]
    for node in nodes.values():
        coverage.extend((node["name"], key + " logs", status) for key, status in node["logs"].items())
        for field, label in (
            ("interface_status", "Interfaces"),
            ("lldp_status", "LLDP"),
            ("radio_status", "Radios"),
        ):
            if field in node:
                coverage.append((node["name"], label, node[field]))
    return [
        ("Overview", ("Indicator", "Value", "Interpretation"), overview),
        ("Sites", ("Site", "Devices", "Scored", "Health"), list(site_scores(model))),
        (
            "Inventory",
            ("Device", "Site", "Role", "Serial", "Platform", "Release", "Score", "Source"),
            [
                (
                    n["name"],
                    n["site"],
                    n["role"],
                    n["serial"],
                    n.get("model"),
                    n.get("software"),
                    n["score"],
                    n["source"],
                )
                for n in nodes.values()
            ],
        ),
        ("Incidents", ("Device", "Investigation", "Count", "Related", "Next steps"), tasks),
        ("Measurements", ("Device", "Measurement", "Value", "Source"), readings),
        ("Read coverage", ("Device or source", "Check", "Outcome"), coverage),
        ("Alerts", ("Device", "Observation"), [(n["name"], v) for n in nodes.values() for v in n["flags"]]),
        (
            "Trend",
            ("Capture", "Devices", "Scored", "Health", "Issues"),
            [(s["captured"], s["devices"], s["scored"], s["score"], s["issues"]) for s in history],
        ),
    ]


def render(model, kind, brand="Network engineering", history=()):
    sheets = report_tables(model, brand, history)
    if kind == "xlsx":
        return workbook(sheets, customer=True)
    if kind != "pdf":
        raise ValueError("Invalid report")
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.utils import simpleSplit
        from reportlab.pdfgen.canvas import Canvas
    except ImportError:
        raise ValueError("Install requirements-monitor.txt for PDF reports") from None
    data = io.BytesIO()
    w, h = landscape(A4)
    pdf = Canvas(data, pagesize=(w, h))
    pdf.setTitle("Network health report")
    pdf.setAuthor(brand)

    def wrap(value, width):
        text = " ".join(str(value if value is not None else "Unknown").split())
        if len(text) > 240:
            text = text[:237] + "..."
        lines = []
        for line in simpleSplit(text, "Helvetica", 9, width):
            # ReportLab preserves unbroken identifiers even if they overflow the cell.
            while pdf.stringWidth(line, "Helvetica", 9) > width:
                lo, hi = 1, len(line)
                while lo + 1 < hi:
                    mid = (lo + hi) // 2
                    if pdf.stringWidth(line[:mid], "Helvetica", 9) <= width:
                        lo = mid
                    else:
                        hi = mid
                lines.append(line[:lo])
                line = line[lo:]
            lines.append(line)
        return lines

    def header(section):
        pdf.setFillColorRGB(0.05, 0.20, 0.21)
        pdf.rect(0, h - 68, w, 68, fill=1, stroke=0)
        pdf.setFillColorRGB(1, 1, 1)
        pdf.setFont(
            "Helvetica-Bold", min(16, 565 * 16 / max(1, pdf.stringWidth(brand[:52], "Helvetica-Bold", 16)))
        )
        pdf.drawString(30, h - 40, brand[:52])
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawRightString(w - 30, h - 40, section)
        pdf.setFillColorRGB(0.21, 0.32, 0.36)
        pdf.setFont("Helvetica", 9)
        pdf.drawString(30, 18, "Private   /   Network health     " + str(model["captured"]))
        pdf.drawRightString(w - 30, 18, str(pdf.getPageNumber()))
        return h - 86

    for name, cols, rows in sheets:
        if not rows:
            continue
        ratios = [1] * len(cols)
        if name in ("Incidents", "Overview"):
            ratios[-1] = 3
        widths = [(w - 60) * r / sum(ratios) for r in ratios]

        def head(name=name, cols=cols, widths=widths):
            y = header(name)
            pdf.setFillColorRGB(0.02, 0.38, 0.35)
            pdf.setFont("Helvetica-Bold", 10)
            x = 32
            for col, width in zip(cols, widths):
                pdf.drawString(x, y - 12, col)
                x += width
            return y - 20

        y = head()
        for i, row in enumerate(rows):
            cells = [wrap(v, width - 10) for v, width in zip(row, widths)]
            height = 12 * max(1, max(map(len, cells))) + 10
            if y - height < 34:
                pdf.showPage()
                y = head()
            if i % 2 == 0:
                pdf.setFillColorRGB(0.92, 0.96, 0.96)
                pdf.rect(30, y - height, w - 60, height, fill=1, stroke=0)
            x = 32
            pdf.setFillColorRGB(0.08, 0.16, 0.22)
            pdf.setFont("Helvetica", 9)
            for cell, width in zip(cells, widths):
                for j, line in enumerate(cell):
                    pdf.drawString(x, y - 14 - 12 * j, line)
                x += width
            y -= height
        pdf.showPage()
    pdf.save()
    return data.getvalue()


def integration(model, kind, project=""):
    """Aggregate only. No raw device names, client records, notes or log messages."""
    stats = summary(model)
    title = (
        f"Network review | {stats['issues']} observations | {stats['scored']}/{stats['devices']} devices scored"
    )
    top = [r["title"] for r in incidents(model)[:5]]
    message = f"{stats['captured']} · " + (" / ".join(top) or "Review coverage and telemetry")
    if kind == "checkmk":
        state = (
            3
            if not stats["scored"]
            else 2
            if any(n["score"] is not None and n["score"] < 65 for n in model["nodes"].values())
            else 1
            if stats["issues"] or stats["scored"] < stats["devices"] or incomplete(model)
            else 0
        )
        return f'{state} "Aruba network" issues={stats["issues"]}|scored={stats["scored"]} {title}\n'
    if kind == "servicenow":
        return {"short_description": title, "description": message}
    if kind == "jira":
        import re

        if not re.fullmatch("[A-Z][A-Z0-9_]{1,39}", project):
            raise ValueError("Select a Jira project key")
        return {
            "fields": {
                "project": {"key": project},
                "issuetype": {"name": "Task"},
                "summary": title,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [{"type": "paragraph", "content": [{"type": "text", "text": message}]}],
                },
            }
        }
    if kind == "teams":
        return {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "content": {
                        "type": "AdaptiveCard",
                        "version": "1.4",
                        "body": [
                            {"type": "TextBlock", "text": title, "weight": "Bolder", "wrap": True},
                            {"type": "TextBlock", "text": message, "wrap": True},
                        ],
                    },
                }
            ],
        }
    raise ValueError("Unknown integration")


def settings(directory):
    path = Path(directory) / "network-brand.json"
    if not path.exists():
        return "Network engineering"
    brand = read_json(path)["brand"]
    if not isinstance(brand, str) or not brand.isprintable() or not 1 <= len(brand) <= 52:
        raise ValueError("Invalid report label")
    return brand


def monthly(directory, month):
    """Use UTC measurement dates even when the report job runs in another time zone."""
    from .private_files import publish_bytes

    if datetime.strptime(month, "%Y-%m").strftime("%Y-%m") != month:
        raise ValueError("Select a calendar month")
    if all((Path(directory) / f"network-health-{month}.{fmt}").is_file() for fmt in ("xlsx", "pdf")):
        return 0
    series = []
    latest = None
    for name in files(directory):
        model = load(directory, name)
        stamp = capture_time(model["captured"])
        if stamp and stamp.astimezone(UTC).strftime("%Y-%m") == month:
            series.append((stamp, summary(model)))
            if not latest or latest[0] < stamp:
                latest = stamp, model
    if not latest:
        return 0
    history = [v for _, v in sorted(series, key=lambda p: p[0])]
    for fmt in ("xlsx", "pdf"):
        path = Path(directory) / f"network-health-{month}.{fmt}"
        if not path.exists():
            publish_bytes(path, render(latest[1], fmt, settings(directory), history))
    return len(history)
