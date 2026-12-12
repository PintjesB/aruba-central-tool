"""Generate self-contained maps with literal labels and no remote resources."""

import re
from collections import defaultdict
from xml.etree.ElementTree import Element, SubElement, tostring

from .network_twin import routes

LIMIT = 80


def label(value):
    return re.sub(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]", " ", str(value))[:120]


def layout(model, *, mode="physical", search="", site="", vid="", focus=""):
    nodes = model["nodes"]
    matches = {
        k
        for k, n in nodes.items()
        if (not site or site == n["site"])
        and (not search or search.casefold() in " ".join((n["name"], k, n["role"], n.get("ip", ""))).casefold())
    }
    edges = model["links"]
    if search:
        matches |= {
            other
            for link in edges
            for key, other in ((link["a"], link["b"]), (link["b"], link["a"]))
            if key in matches and not site
        }
    ordered = sorted(matches, key=lambda k: (k != focus, nodes[k]["name"], k))
    visible = {k: nodes[k] for k in ordered[:LIMIT]}
    omitted = len(ordered) - len(visible)
    edges = [l for l in edges if l["a"] in visible and l["b"] in visible]
    if mode == "logical":
        edges = []
        for key, node in list(visible.items()):
            memberships = set(node.get("configured_vlans", [])) | set(node["vlans"])
            for vlan in sorted(memberships):
                if not re.fullmatch(r"[0-9]{1,4}", vlan) or (vid and vlan != vid):
                    continue
                group = "vlan:" + str((node.get("site_id") or node["site"], vlan))
                if group not in visible and len(visible) >= LIMIT + 40:
                    omitted += 1
                    continue
                visible[group] = {"name": "VLAN " + vlan, "site": node["site"], "score": None, "role": "VLAN"}
                edges.append(
                    {
                        "a": key,
                        "b": group,
                        "pa": "Reported" if vlan in node["vlans"] else "Configured",
                        "pb": "",
                        "load": None,
                    }
                )
    adj = {k: set() for k in visible}
    for l in edges:
        adj[l["a"]].add(l["b"])
        adj[l["b"]].add(l["a"])
    coords = {}
    base = 24
    if mode == "logical":
        for col, is_group in enumerate((True, False)):
            for i, k in enumerate(k for k in visible if (visible[k]["role"] == "VLAN") == is_group):
                coords[k] = (24 + col * 440, 24 + i * 110)
    else:
        remaining = set(visible)
        while remaining:
            root = focus if focus in remaining else min(remaining, key=lambda k: (-len(adj[k]), k))
            parents = routes(adj, root)
            levels = defaultdict(list)
            depths = {}
            for key, parent in parents.items():
                depths[key] = depths[parent] + 1 if parent else 0
                levels[depths[key]].append(key)
            height = max(map(len, levels.values()))
            for depth, keys in levels.items():
                for j, k in enumerate(keys):
                    coords[k] = (24 + depth * 364, base + int((height - len(keys)) * 56) + j * 112)
            base += height * 112
            remaining -= set(parents)
    return visible, edges, coords, omitted


def color(score):
    return "#59687b" if score is None else "#b1373e" if score < 65 else "#98530a" if score < 90 else "#06745e"


def export_map(view, kind="svg"):
    nodes, links, coords, _ = view
    width = max(660, max((x for x, y in coords.values()), default=0) + 240)
    height = max(180, max((y for x, y in coords.values()), default=0) + 104)
    ids = {key: f"v{i}" for i, key in enumerate(nodes)}
    if kind == "drawio":
        root = Element("mxfile")
        graph = SubElement(SubElement(root, "diagram", name="Network"), "mxGraphModel")
        cells = SubElement(graph, "root")
        SubElement(cells, "mxCell", id="0")
        SubElement(cells, "mxCell", id="1", parent="0")
    else:
        root = Element(
            "svg",
            xmlns="http://www.w3.org/2000/svg",
            width=str(width),
            height=str(height),
            viewBox=f"0 0 {width} {height}",
            role="img",
            **{"aria-label": "Network topology"},
        )
        SubElement(root, "rect", width="100%", height="100%", fill="#f3f7f8")
    for i, link in enumerate(links):
        a, b = link["a"], link["b"]
        load = link.get("load")
        ink = color(100 - load * 0.35 if load is not None and load < 85 else 40 if load is not None else None)
        if link.get("health") in ("Poor", "Bad", "Down"):
            ink = color(30)
        ports = label(" ↔ ".join(filter(None, [link["pa"], link["pb"]])))
        caption = ports + (f" · {float(load):g}%" if load is not None else "")
        if kind == "drawio":
            cell = SubElement(
                cells,
                "mxCell",
                id="e" + str(i),
                parent="1",
                source=ids[a],
                target=ids[b],
                edge="1",
                value=caption,
                style=f"endArrow=none;html=0;strokeColor={ink};",
            )
            SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
        else:
            x, y = coords[a]
            u, v = coords[b]
            path = SubElement(
                root, "path", d=f"M{x + 104} {y + 37} L{u + 104} {v + 37}", stroke=ink, **{"stroke-width": "2.5"}
            )
            SubElement(path, "title").text = caption
            if len(links) <= 35:
                SubElement(
                    root,
                    "text",
                    x=str((x + u) // 2 + 104),
                    y=str((y + v) // 2 + 30),
                    fill="#253748",
                    **{
                        "font-size": "12",
                        "text-anchor": "middle",
                        "font-family": "sans-serif",
                        "stroke": "#f3f7f8",
                        "stroke-width": "4",
                        "paint-order": "stroke",
                    },
                ).text = caption[:25]
    for key, n in nodes.items():
        x, y = coords[key]
        ink = color(n["score"])
        title = label(n["name"])
        status = "Unscored" if n["score"] is None else f"{int(n['score'])}/100"
        sub = label(n["site"] if n["role"] == "VLAN" else n["role"] + " · " + status)
        if kind == "drawio":
            cell = SubElement(
                cells,
                "mxCell",
                id=ids[key],
                parent="1",
                vertex="1",
                value=title + "\n" + sub,
                style=f"rounded=1;html=0;fillColor=#ffffff;strokeColor={ink};",
            )
            SubElement(cell, "mxGeometry", x=str(x), y=str(y), width="208", height="74", **{"as": "geometry"})
        else:
            group = SubElement(root, "g", transform=f"translate({x},{y})")
            SubElement(group, "title").text = title + " · " + label(n["site"])
            SubElement(group, "rect", width="208", height="74", rx="12", fill="white", stroke=ink)
            SubElement(group, "circle", cx="18", cy="25", r="5", fill=ink)
            for value, dy, size in ((title, 31, 15), (sub, 54, 12)):
                SubElement(
                    group,
                    "text",
                    x="32",
                    y=str(dy),
                    fill="#192f40" if size == 15 else ink,
                    **{"font-family": "sans-serif", "font-size": str(size), "font-weight": "600"},
                ).text = value if len(value) <= (22 if size == 12 else 18) else value[:17] + "…"
    return tostring(root, encoding="unicode")
