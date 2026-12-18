"""All distances in the SVG viewBox are physical points."""

from assumption_and_stats_engine import *
import struct, importlib.metadata as md

PT = 72 / 25.4
INK = "#19334A"
GRID = "#d8e2e8"


def transform(scale):
    return {
        "linear": (lambda x: x, lambda x: x),
        "log10": (math.log10, lambda x: 10**x),
        "log2": (math.log2, lambda x: 2**x),
        "ln": (math.log, math.exp),
    }[scale]


def axis(vals, start, end, scale="linear", zero=False):
    f, inv = transform(scale)
    a, b = min(map(f, vals)), max(map(f, vals))
    span = b - a or max(1, abs(b) * 0.1)
    a, b = a - span * 0.07, b + span * 0.07
    if zero:
        a, b = min(0, a), max(0, b)

    def pos(v):
        return start + (end - start) * (f(v) - a) / (b - a)

    def read(px):
        return inv(a + (px - start) * (b - a) / (end - start))

    ticks = [read(start + (end - start) * i / 4) for i in range(5)]
    return pos, read, ticks


def render(c, r):
    cid = c["chart_id"]
    typ = c["chart_type"]
    pts = r["points"]
    labels = r["labels"]
    w, h = c["width_mm"] * PT, c["height_mm"] * PT
    fs = c["min_font_pt"]
    lw = c["line_width_pt"]
    cats = r.get("categories", [])
    svg = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        width=str(c["width_mm"]) + "mm",
        height=str(c["height_mm"]) + "mm",
        viewBox=f"0 0 {w} {h}",
    )
    svg.set("font-family", STYLE["font"])

    def node(tag, **attrs):
        return ET.SubElement(svg, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})

    def text(x, y, s, anchor="middle", size=fs, color=INK, rotate=None):
        el = node("text", x=x, y=y, font_size=size, fill=color, text_anchor=anchor)
        if rotate:
            el.set("transform", f"rotate({rotate} {x} {y})")
        el.text = str(s)

    def line(x, y, u, v, col=INK, **kw):
        return node("line", x1=x, y1=y, x2=u, y2=v, stroke=col, stroke_width=lw, **kw)

    def rect(x, y, u, v, col, stroke="none", **kw):
        return node(
            "rect",
            x=min(x, u),
            y=min(y, v),
            width=abs(u - x),
            height=abs(v - y),
            fill=col,
            stroke=stroke,
            stroke_width=lw,
            **kw,
        )

    def path(points, col, fill="none", **kw):
        return node(
            "polyline",
            points=" ".join(f"{a},{b}" for a, b in points),
            stroke=col,
            fill=fill,
            stroke_width=lw,
            **kw,
        )

    def fmt(v):
        return f"{v:.4g}"

    title = c.get("title") or STYLE["chart_type_policy"][typ].capitalize()
    text(6, 11, "(a)  " + title, "start", fs + 1.5)
    text(w - 5, 11, "n=" + str(r["n_valid"]), "end", fs + 1)
    method = r["selected_primary_method"]
    info = f"{c['center']} · {c['error_bar_type']}"
    if typ == FIT:
        info = "OLS · CI95"
    if typ == BAR:
        info = c["aggregate"] + " · none"
    if typ == STACK:
        info = "share · none"
    if r["p_adj"] != None:
        info += "   |   " + method + "   Holm p_adj=" + fmt(r["p_adj"])
    text(6, 22, info, "start")
    if not pts:
        text(w / 2, h / 2, "empty_after_filter")
        return ET.tostring(svg, encoding="unicode"), []
    left, right, top, bottom = 40, w - 9, 38, h - 36
    if typ == FIT:
        bottom = h * 0.57
    if typ == BAR:
        left = max(45, min(w * 0.4, max(map(len, labels)) * fs * 0.65 + 12))
    if typ == STACK:
        top += fs * 2
    colors = c["colors"]
    checks = []
    yy = [
        v
        for p in pts
        if p["metric"] != "residual"
        for v in (p["low"], p["value"], p["high"])
        if v != None
    ]
    X, ix, xt = (
        axis([p["x"] for p in pts], left, right, c["x_scale"])
        if typ in (FIT, TREND)
        else axis([-0.5, len(labels) - 0.5], left, right)
    )
    Y, iy, yt = axis(yy, bottom, top, c["y_scale"])
    if typ == BAR:
        Y, iy, yt = axis(yy, left, right, zero=True)
    if typ == STACK:
        Y = lambda v: bottom - v * (bottom - top) / 100
        iy = lambda z: 100 * (bottom - z) / (bottom - top)
        yt = [0, 25, 50, 75, 100]
    if typ == FACET:
        cols = min(3, len(labels))
        rows = math.ceil(len(labels) / cols)
        require((bottom - top) / rows >= fs * 5, "increase height_mm for facets")

        def panel(j):
            a = left + (right - left) * (j % cols) / cols
            b = top + (bottom - top) * (j // cols) / rows
            return a, b, a + (right - left) / cols - 5, b + (bottom - top) / rows - 6

        for j, k in enumerate(labels):
            a, b, u, v = panel(j)
            text((a + u) / 2, b + fs, k)
            line(a, v, u, v)
            line(a, b + fs + 2, a, v)
            for tick in (yt[0], yt[2], yt[-1]):
                z = axis(yy, v, b + fs + 2, c["y_scale"])[0](tick)
                line(a, z, u, z, GRID)
                if j % cols == 0:
                    text(a - 2, z + 2, fmt(tick), "end")
    else:
        for tick in yt:
            z = Y(tick)
            if typ == BAR:
                line(z, top, z, bottom, GRID)
                text(z, bottom + fs + 3, fmt(tick))
            else:
                line(left, z, right, z, GRID)
                text(left - 3, z + 2, fmt(tick), "end")
        if typ == BAR:
            line(Y(0), top, Y(0), bottom)
        else:
            line(left, top, left, bottom)
            line(left, bottom, right, bottom)
        if typ == FIT:
            for v in xt:
                text(X(v), bottom + fs + 2, fmt(v))
        elif typ == TREND:
            times = time_coordinates(labels)
            for k in labels[:: max(1, math.ceil(len(labels) / 5))]:
                text(X(times[k]), bottom + fs + 2, k)
        elif typ != BAR:
            for j, k in enumerate(labels):
                angle = -35 if len(k) * fs * 0.65 > (right - left) / len(labels) else None
                text(X(j), bottom + fs + 2, k, "end" if angle else "middle", rotate=angle)
                if not angle:
                    text(X(j), bottom + 2 * fs + 4, "n=" + str(r["sample_sizes"]["n_per_group"][k]))
        else:
            for j, k in enumerate(labels):
                text(left - 4, top + (j + 0.5) * (bottom - top) / len(labels) + 2, k, "end")
    for axis_name in ("x", "y"):
        label = c.get(axis_name + "_label") or c[axis_name]
        label += f" ({c[axis_name+'_unit'] if axis_name=='x' else c['unit']})"
        if c[axis_name + "_scale"] != "linear":
            label += " · " + c[axis_name + "_scale"]
        if (axis_name == "x") != (typ == BAR):
            text((left + right) / 2, h - 5, label, size=fs + 0.5)
        else:
            text(8, (top + bottom) / 2, label, size=fs + 0.5, rotate=-90)
    if typ not in (BAR, STACK) and min(yt) > 0 and c["y_scale"] == "linear":
        text(right, top - 5, "nonzero baseline", "end")
    if typ == FIT:
        residuals = r.get("residuals") or []
        text(
            left,
            bottom + fs * 3 + 2,
            "(b)  Residuals" if residuals else "(b)  Fit unavailable",
            "start",
        )
        if residuals:
            R, ir, rt = axis(residuals, h - 20, bottom + fs * 4, zero=True)
            line(left, R(0), right, R(0), INK, stroke_dasharray="3 2")
            for tick in rt[::2]:
                text(left - 2, R(tick) + 2, fmt(tick), "end")
    if typ in (TREND, FIT):
        curve = [p for p in pts if p["metric"] in ("summary", "fit")]
        if curve:
            if all(p["low"] != None for p in curve):
                path(
                    [(X(p["x"]), Y(p["low"])) for p in curve]
                    + [(X(p["x"]), Y(p["high"])) for p in curve[::-1]],
                    "none",
                    colors[0],
                    opacity=0.16,
                )
            path([(X(p["x"]), Y(p["value"])) for p in curve], colors[0])
    if typ == STACK:
        for j, k in enumerate(cats):
            u = left + j * (right - left) / len(cats)
            rect(u, 29, u + 5, 34, colors[j % len(colors)])
            text(u + 7, 34, str(j + 1) + " " + k, "start")
    if r["p_adj"] != None and len(labels) == 2 and typ in (BOX, DOT):
        path([(X(0), top + 2), (X(0), top - 2), (X(1), top - 2), (X(1), top + 2)], INK)
    for j, p in enumerate(pts):
        metric = p["metric"]
        v = p["value"]
        u = p["x"]
        k = p["series"]
        lo, hi = p["low"], p["high"]
        data = dict(
            data_chart_id=cid,
            data_series=k,
            data_metric=metric,
            data_value=v,
            data_err_low=lo,
            data_err_high=hi,
            data_err_type=c["error_bar_type"],
            data_n=p["n"],
            data_unit=c["unit"],
            data_x_order=u,
            data_index=j,
        )
        if metric == "bar":
            dy = (bottom - top) / len(labels)
            b = top + dy * (u + 0.5)
            el = rect(Y(0), b - dy * 0.31, Y(v), b + dy * 0.31, colors[0], **data)
            checks.append((el, "horizontal", iy, v))
            continue
        if metric == "part":
            n = cats.index(k)
            dx = (right - left) / len(labels) * 0.28
            el = rect(
                X(u) - dx,
                Y(p["base"]),
                X(u) + dx,
                Y(p["base"] + v),
                colors[n % len(colors)],
                "white",
                **data,
            )
            checks.append((el, "stack", iy, v))
            if v > 0:
                text(
                    X(u),
                    (Y(p["base"]) + Y(p["base"] + v)) / 2 + 2,
                    n + 1,
                    color=(
                        "white"
                        if lab(colors[n % len(colors)], [[1, 0, 0], [0, 1, 0], [0, 0, 1]])[0] < 55
                        else INK
                    ),
                )
            continue
        x = X(u)
        project, back = Y, iy
        if typ == FACET:
            a, b, uu, vv = panel(u)
            x = (a + uu) / 2
            project, back, _ = axis(yy, vv, b + fs + 2, c["y_scale"])
        if metric == "residual":
            project, back = R, ir
        if "index" in p:
            x += ((p["index"] * 0.618034) % 1 - 0.5) * min(21, (right - left) / len(labels) * 0.48)
        y = project(v)
        if lo != None:
            if typ == BOX:
                rect(x - 9, project(lo), x + 9, project(hi), colors[0], colors[0], opacity=0.25)
                line(x - 9, y, x + 9, y)
            el = line(
                x,
                project(lo),
                x,
                project(hi),
                colors[0],
                data_interval=j,
                opacity=0.12 if metric == "fit" else 0.9,
            )
            checks.extend([(el, "y1", back, lo), (el, "y2", back, hi)])
            if metric != "fit":
                for q in (lo, hi):
                    line(x - 3, project(q), x + 3, project(q), colors[0])
        dot = node(
            "circle",
            cx=x,
            cy=y,
            r=(
                0.55
                if metric == "fit"
                else 2.4 if metric == "summary" else 1.15 if len(pts) > 500 else 1.8
            ),
            fill=INK if metric == "summary" else colors[0],
            opacity=0.42 if metric in ("observation", "residual") else 1,
            **data,
        )
        checks.append((dot, "cy", back, v))
        if typ in (TREND, FIT):
            checks.append((dot, "cx", ix, u))
    indexes = {id(el): j for j, el in enumerate(svg)}
    return ET.tostring(svg, encoding="unicode"), [
        (indexes[id(el)], k, fn, v) for el, k, fn, v in checks
    ]


def audit(path, c, r):
    expected, checks = render(c, r)
    disk = readable(path).read_bytes()
    root = ET.fromstring(disk)
    errors = []
    for i, k, fn, v in checks:
        el = root[i]

        def get(key):
            return float(el.attrib[key])

        if k == "horizontal":
            a, b = fn(get("x")), fn(get("x") + get("width"))
            errors.append(abs(a if v >= 0 else b))
            actual = b if v >= 0 else a
        elif k == "stack":
            actual = fn(get("y")) - fn(get("y") + get("height"))
        else:
            actual = fn(get(k))
        errors.append(abs(actual - v))
    err = max(errors, default=0)
    require(
        err <= 1e-9 and disk == expected.encode(),
        "SVG geometry or annotation drift " + c["chart_id"],
    )
    for el in root:
        if "font-size" in el.attrib:
            require(float(el.get("font-size")) >= c["min_font_pt"], "font")
        if "stroke-width" in el.attrib:
            require(float(el.get("stroke-width")) >= c["line_width_pt"], "line")
    count = len(r.get("categories", [])) if c["chart_type"] == STACK else 1
    return dict(
        max_element_err=err,
        elements=len(r["points"]),
        measurements=len(checks),
        svg_sha256=digest(disk),
        color=mapped_palette(c, count),
    )


def export_name(cid, fmt):
    return cid + (".mpl.svg" if fmt == "mpl_svg" else "." + fmt)


def export(path, c):
    requested = set(c["formats"]) - {"svg"}
    if not requested:
        return {}
    import matplotlib as mpl

    mpl.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib import font_manager as fm
    from matplotlib.ft2font import FT2Font
    from matplotlib.patches import Rectangle, Circle, Polygon
    from matplotlib.lines import Line2D

    mpl.rcParams.update({"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none"})
    root = ET.parse(path).getroot()
    needed = {ord(x) for el in root for x in el.text or "" if not x.isspace()}
    for font in sorted(
        fm.fontManager.ttflist,
        key=lambda f: (f.name != "DejaVu Sans", f.style != "normal", f.fname),
    ):
        try:
            if needed <= FT2Font(font.fname).get_charmap().keys():
                break
        except Exception:
            continue
    else:
        raise ValueError("font_glyph_missing")
    prop = fm.FontProperties(fname=font.fname)
    w, h = map(float, root.get("viewBox").split()[2:])
    dpi = c["dpi"]
    fig = Figure(figsize=(w / 72, h / 72), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, w), ylim=(h, 0))
    ax.axis("off")
    for i, el in enumerate(root):
        kind = el.tag.split("}")[-1]

        def num(k):
            return float(el.get(k, 0))

        kw = dict(alpha=float(el.get("opacity", 1)), zorder=i)
        if kind == "text":
            rot = el.get("transform")
            ax.text(
                num("x"),
                num("y"),
                el.text or "",
                fontproperties=prop,
                fontsize=num("font-size"),
                color=el.get("fill"),
                ha={"middle": "center", "start": "left", "end": "right"}[el.get("text-anchor")],
                rotation=-float(rot[7:].split()[0]) if rot else 0,
                rotation_mode="anchor",
                **kw,
            )
        elif kind == "line":
            ax.add_line(
                Line2D(
                    [num("x1"), num("x2")],
                    [num("y1"), num("y2")],
                    linewidth=num("stroke-width"),
                    color=el.get("stroke"),
                    linestyle="--" if el.get("stroke-dasharray") else "-",
                    **kw,
                )
            )
        else:
            kw.update(
                facecolor=el.get("fill"),
                edgecolor=el.get("stroke", "none"),
                linewidth=num("stroke-width"),
            )
            if kind == "circle":
                patch = Circle((num("cx"), num("cy")), num("r"), **kw)
            elif kind == "rect":
                patch = Rectangle((num("x"), num("y")), num("width"), num("height"), **kw)
            else:
                patch = Polygon(
                    [list(map(float, t.split(","))) for t in el.get("points").split()],
                    closed=el.get("fill") != "none",
                    **kw,
                )
            ax.add_patch(patch)
    info = dict(font=font.name)
    for fmt in sorted(requested):
        dest = path.with_suffix(".mpl.svg" if fmt == "mpl_svg" else "." + fmt)
        with atomic(dest) as tmp:
            if fmt == "png":
                fig.set_size_inches(math.ceil(w * dpi / 72) / dpi, math.ceil(h * dpi / 72) / dpi)
            else:
                fig.set_size_inches(w / 72, h / 72)
            fig.savefig(tmp, format=fmt.split("_")[-1], dpi=dpi)
            if fmt == "png":
                raw = tmp.read_bytes()
                width = struct.unpack(">I", raw[16:20])[0]
                require(raw[12:16] == b"IHDR" and width >= round(w * dpi / 72), "PNG width")
                info.update(width_px=width, dpi=dpi)
        info[dest.name] = sha(dest)
    return info


def read_frozen(w):
    p = locked(w)
    for k, v in load(w / "freeze.json").items():
        require(sha(safe_boundary(w, k)) == v, "frozen drift " + k)
    f = load(w / "stats_frozen.json")
    plot = load(w / "plot_spec.json")
    require(
        sig(p) == f["plan_sha256"] and plot == dict(charts=p["charts"], stats_sha256=sig(f)),
        "plot lock",
    )
    return p, f


def reviewed(w, p, overlay):
    charts = copy.deepcopy(p["charts"])
    resolved = []
    for ref in arr(obj(overlay).get("updates")):
        evidence(w, ref)
        patch = ref["changes"]
        require(
            set(patch)
            <= {"title", "palette", "colors", "redundant_encoding", "x_label", "y_label"},
            "unsafe overlay",
        )
        c = next(c for c in charts if c["chart_id"] == ref["chart_id"])
        resolved.append(dict(anchor=ref["anchor"], old={k: c.get(k) for k in patch}, new=patch))
        if "palette" in patch:
            c.pop("colors", None)
        c.update(patch)
        maps = {m["column"]: m for m in p["column_mappings"] if m["table_id"] == c["table_id"]}
        t = next(t for t in inventory(w)["tables"] if t["table_id"] == c["table_id"])
        chart_type_policy(c, dict(t, dedup_keys=p["dedup_policy"][c["table_id"]]), maps, charts)
    return charts, resolved


def rollback(w, inv):
    root = absolute(inv["input"])
    require(
        [(str(p.relative_to(root)), err) for p, err in walk(root, inv["exclude"])]
        == [(a["relpath"], "" if a.get("snapshot") else a["issues"][0]) for a in inv["assets"]],
        "input listing drift",
    )
    with tempfile.TemporaryDirectory() as tmp:
        for a in inv["assets"]:
            if a.get("snapshot"):
                path = safe_boundary(w, a["snapshot"])
                dest = safe_boundary(Path(tmp), a["snapshot"])
                write(dest, readable(path).read_bytes())
                require(
                    sha(dest) == a["sha256"] == sha(safe_boundary(root, a["relpath"])),
                    "snapshot drift",
                )
        restore_tables(Path(tmp), inv)
    audit = trace_rows(w / "row_changes.jsonl")
    require(
        [v["original"] for v in audit] == [r for t in inv["tables"] for r in t["rows"]],
        "row changes",
    )
    return dict(verified=True, audit_sha256=sig(audit), manifest_sha256=sig(inv["assets"]))


def fingerprint(f, audits):
    return sig(strip_private_raw_fields([f, audits]))


def repro(w, p, charts, fp):
    inv = inventory(w)
    portable = {k: inv[k] for k in ["tables", "assets"]}
    files = {
        str(f.relative_to(ROOT)): f.read_bytes()
        for d in ("scripts", "config")
        for f in sorted((ROOT / d).glob("*"))
        if f.suffix in (".py", ".yaml")
    }
    for a in inv["assets"]:
        if a.get("snapshot") and a["role"] in ("data_table", "control_meta"):
            files[a["snapshot"]] = readable(safe_boundary(w, a["snapshot"])).read_bytes()
    files["batch"] = dump([portable, p, charts]).encode()
    pack = base64.b64encode(
        zlib.compress(dump({k: base64.b64encode(v).decode() for k, v in files.items()}).encode())
    ).decode()
    return """# Private archive includes observations. python3 -B "$O"/repro_viz.py [new_directory]
import sys, tempfile, base64, json, zlib, os
from pathlib import Path
sys.dont_write_bytecode=True
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp).resolve()
 for name,data in json.loads(zlib.decompress(base64.b64decode('%s'))).items():
  path=root/name
  assert path.resolve().is_relative_to(root)
  path.parent.mkdir(parents=True,exist_ok=True)
  os.chmod(path.parent,0o755)
  with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as t:t.write(base64.b64decode(data))
  os.chmod(t.name,0o644)
  os.replace(t.name,path)
 sys.path.insert(0,str(root/'scripts'))
 from viz_code_and_integrity_auditor import *
 inv,p,charts=load(root/'batch')
 restore_tables(root,inv)
 art,_=compute(inv,p,True)
 f=strip_private_raw_fields(art['stats_frozen.json'])
 out=absolute(sys.argv[1]) if len(sys.argv)>1 else root/'out'
 require(not out.exists(),'use new directory')
 checks=[]
 for k,v in art.items():write(out/k,v)
 for c,r in zip(charts,f['charts']):
  path=out/'charts'/(c['chart_id']+'.svg')
  write(path,render(c,r)[0])
  checks.append(audit(path,c,r))
 fp=fingerprint(f,checks)
 require(fp=='%s','replay mismatch')
 print(fp)
""" % (pack, fp)


def rerun(path, fp):
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(readable(path))],
            cwd=tmp,
            capture_output=True,
            timeout=180,
        )
        require(
            proc.returncode == 0 and proc.stdout.decode().strip() == fp,
            "replay mismatch " + proc.stderr.decode(errors="replace")[-350:],
        )


def main(a):
    w = a.work
    o = a.output
    inv = inventory(w)
    if a.rollback_verify:
        record = rollback(w, inv)
        write(w / "rollback_verification.json", record)
        return record
    p, f = read_frozen(w)
    overlay = load(a.review_overlay) if a.review_overlay else {}
    charts, resolved = reviewed(w, p, overlay)
    write(w / "reviewed.json", overlay)
    checks = []
    issues = []
    extras = {}
    export_status = {}
    for c, r in zip(charts, f["charts"]):
        path = o / "charts" / (c["chart_id"] + ".svg")
        data = render(c, r)[0]
        write(path, data)
        write(w / "charts" / path.name, data)
        checks.append(audit(path, c, r))
        cid = c["chart_id"]
        for fmt in sorted(set(c["formats"]) - {"svg"}):
            try:
                require(not a.stdlib_only, "optional export disabled")
                info = export(path, dict(c, formats=["svg", fmt]))
                extras.setdefault(cid, {}).update(info)
                export_status.setdefault(cid, {})[fmt] = dict(state="ok", summary="")
            except Exception as exc:
                message = str(exc)[:120]
                state = (
                    "disabled"
                    if "optional export disabled" in message
                    else "font_glyph_missing"
                    if "font_glyph_missing" in message
                    else "failed"
                )
                export_status.setdefault(cid, {})[fmt] = dict(state=state, summary=message)
                issues.append(f"{cid}:export:{export_name(cid, fmt)}:{message}")
    fp = fingerprint(f, checks)
    script = repro(w, p, charts, fp)
    write(o / "repro_viz.py", script)
    rerun(o / "repro_viz.py", fp)
    env = dict(python=sys.version.split()[0], stdlib_only=a.stdlib_only)
    for lib in ["matplotlib", "scipy"]:
        try:
            env[lib] = md.version(lib)
        except md.PackageNotFoundError:
            env[lib] = None
    write(o / "env_requirements.json", env)
    report = dict(
        charts=charts,
        checks=checks,
        exports=extras,
        export_status=export_status,
        blocking_issues=issues,
        resolved_conflicts=resolved,
        fingerprint=fp,
        replay_mismatch=0,
        max_element_err=max(v["max_element_err"] for v in checks),
    )
    write(w / "viz_audit.json", report)
    return {k: v for k, v in report.items() if k not in ("charts", "checks")}


if __name__ == "__main__":
    p = parser()
    p.add_argument("--review-overlay", type=absolute)
    p.add_argument("--rollback-verify", action="store_true")
    cli("viz_rollback_verify" if "--rollback-verify" in sys.argv else "viz_render", p, main)
