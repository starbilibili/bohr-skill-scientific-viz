from viz_data_inventory import *
from itertools import combinations

BOX, DOT, TREND, FIT, BAR, STACK, FACET = (
    "boxplot_with_jitter grouped_mean_ci_dotplot line_trend_with_error_band scatter_regression_with_ci_and_residuals horizontal_sorted_bar stacked_proportion_bar faceted_small_multiples".split()
)
ROUTE = dict(
    methods=RULE["methods"],
    charts={k: k for k in ["paired", "continuous", "categorical", "normal", "skew"]},
)


def unit(u):
    return string(u).strip().replace("μ", "u").replace("µ", "u").replace("℃", "degC")


def factor(u, v):
    u, v = unit(u), unit(v)
    if u == v:
        return D(1)
    a, b = RULE["units"][u]
    c, d = RULE["units"][v]
    require(a == c, "incompatible units")
    return D(b) / D(d)


def design(h):
    d = h["design_type"]
    return {"paired": "paired_two", "ols_regression": "regression"}.get(d, d)


def missing_flag(v, m):
    if v in RULE["nd"]:
        return "NOT_DETECTED"
    if v in RULE["below"] or v.startswith("<"):
        return "BELOW_LOD"
    if v in RULE["missing"] or v in map(str, arr(m.get("missing_codes"))):
        return "MISSING_SENTINEL"


def levels(m):
    order = (
        m.get("ordinal_levels")
        or m.get("time_order")
        or m.get("order_levels")
        or m.get("levels")
        or m.get("group_order")
        or m.get("level")
    )
    if isinstance(order, list):
        return {str(label).strip(): i for i, label in enumerate(order, 1)}
    return obj(order)


NUMBER_UNIT = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*)")


def convert(x, u, v, delta=False):
    u, v = unit(u), unit(v)
    scale = factor(u, v)
    off = {"K": D("273.15"), "degF": D(32)}
    if delta:
        return D(str(x)) * scale
    return (D(str(x)) - off.get(u, 0)) * scale + off.get(v, 0)


def lab(color, matrix):
    c = [int(color[j : j + 2], 16) / 255 for j in (1, 3, 5)]
    rgb = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    r, g, b = [max(0, min(1, math.fsum(a * b for a, b in zip(row, rgb)))) for row in matrix]
    x, y, z = [
        v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116
        for v in (
            (0.412456 * r + 0.357576 * g + 0.180438 * b) / 0.95047,
            0.212673 * r + 0.715152 * g + 0.072175 * b,
            (0.019334 * r + 0.119192 * g + 0.950304 * b) / 1.08883,
        )
    ]
    return [116 * y - 16, 500 * (x - y), 200 * (y - z)]


def palette_audit(colors, redundant):
    # Linear sRGB simulations, full severity. Distances are CIE76.
    modes = dict(
        standard=[[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        protan=[[0.152, 1.053, -0.205], [0.115, 0.786, 0.099], [-0.004, -0.048, 1.052]],
        deutan=[[0.367, 0.861, -0.228], [0.28, 0.673, 0.047], [-0.012, 0.043, 0.969]],
        tritan=[[1.256, -0.077, -0.179], [-0.078, 0.931, 0.147], [0.005, 0.691, 0.304]],
    )
    require(colors and all(re.fullmatch("#[0-9a-fA-F]{6}", s) for s in colors), "palette")
    d = {}
    for name, m in modes.items():
        values = [lab(c, m) for c in colors]
        d[name] = min((math.dist(a, b) for a, b in combinations(values, 2)), default=100)
        if name == "standard":
            d["gray"] = min((abs(a[0] - b[0]) for a, b in combinations(values, 2)), default=100)
    require(
        redundant
        or (min(d.values()) >= STYLE["min_delta_E"] and d["gray"] >= STYLE["min_delta_L"]),
        "color or grayscale conflict",
    )
    return d


def evidence(w, ref, roles=None):
    chunks = trace_rows(w / "rule_chunks.jsonl")
    ids = {a["asset_id"] for a in inventory(w)["assets"] if not roles or a["role"] in roles}
    require(
        ref.get("quote")
        and any(
            c["asset_id"] in ids
            and c["anchor"] == ref.get("anchor")
            and not c["in_references"]
            and quote_in_text(ref["quote"], c["text"])
            for c in chunks
        ),
        "unsupported quote",
    )


def numeric(v, m, row):
    v = v.strip()
    flag = missing_flag(v, m)
    if flag:
        return "", flag
    if m["scale"] not in ("count", "continuous"):
        if levels(m):
            require(v in levels(m), "unknown ordinal level " + v)
        return v, "VALID"
    match = NUMBER_UNIT.fullmatch(v)
    if not match:
        return "", "INVALID_RAW_VALUE"
    x = D(match[1])
    u = unit(match[2] or row.get(m.get("unit_col")) or m.get("source_unit"))
    target = unit(m.get("unit"))
    if u and u != target:
        if u not in m["allowed_units"]:
            return "", "UNKNOWN_UNIT"
        x = convert(x, u, target, m.get("delta", False))
    if not math.isfinite(float(x)):
        return "", "INVALID_RAW_VALUE"
    if m.get("bounds") and not D(str(m["bounds"][0])) <= x <= D(str(m["bounds"][1])):
        return str(x), "OUTLIER_PHYSICAL"
    return str(x), "MEASURED_ZERO" if x == 0 else "VALID"


def classify_rows(t, keys, maps, charts, issues):
    tid = t["table_id"]
    used = {
        c[k] for c in charts if c["table_id"] == tid for k in ("x", "y", "pairing_col") if c.get(k)
    }
    seen = {}
    out = []
    for j, row in enumerate(t["rows"], 1):
        r = dict(_row=j, _status="KEEP")
        for k, m in maps.items():
            r[k], flag = numeric(row[k], m, row)
            r[k + "__flag"] = flag
            if levels(m):
                r[k + "__order"] = levels(m).get(r[k])
            if flag == "UNKNOWN_UNIT":
                issues.append(tid + ":UNKNOWN_UNIT:" + k)
            if k in used:
                if flag in ("OUTLIER_PHYSICAL", "INVALID_RAW_VALUE", "UNKNOWN_UNIT"):
                    r["_status"] = "invalid_quarantined"
                elif not r[k] and r["_status"] == "KEEP":
                    r["_status"] = "missing_excluded"
        key = tuple(row[k].strip() for k in keys)
        if key and all(key):
            if key in seen:
                prev = seen[key]
                if row == t["rows"][prev]:
                    r["_status"] = "dedup_merged"
                else:
                    issues.append(tid + ":KEY_COLLISION_VALUE_CONFLICT")
                    r["_status"] = out[prev]["_status"] = "invalid_quarantined"
            else:
                seen[key] = j - 1
        out.append(r)
    return out


def filtered_rows(rows, c):
    filters = obj(c.get("filter"))
    return [r for r in rows if all(r[k] == str(v) for k, v in filters.items())]


def time_value(v):
    if isinstance(v, str) and v.casefold() == "baseline":
        return 0.0
    try:
        return float(v)
    except ValueError:
        m = re.fullmatch(r"(?:day|week|T)[_ ]?(\d+)", v, re.I)
        if m:
            return float(m[1])
        date = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return (date if date.tzinfo else date.replace(tzinfo=dt.timezone.utc)).timestamp() / 86400


def time_coordinates(labels, *, unique=True):
    values = {k: time_value(k) for k in labels}
    # A separate day zero must follow the pre-study baseline.
    if any(v == 0 and k.casefold() != "baseline" for k, v in values.items()):
        for k in values:
            if k.casefold() == "baseline":
                values[k] = -1.0
    require(all(map(math.isfinite, values.values())), "nonfinite time")
    if unique:
        require(len(set(values.values())) == len(values), "ambiguous time labels")
    return values


def mapped_palette(c, count):
    colors = c["colors"]
    require(isinstance(colors, list) and colors, "palette")
    require(all(re.fullmatch("#[0-9a-fA-F]{6}", s) for s in colors), "palette")
    require(isinstance(c["redundant_encoding"], bool), "redundant_encoding")
    if count < 2:
        return {}
    # Repeated swatches count as zero distance, including palette wraparound.
    return palette_audit([colors[i % len(colors)] for i in range(count)], c["redundant_encoding"])


def chart_type_policy(c, t, maps, charts=None):
    typ = c["chart_type"]
    x, y = c["x"], c["y"]
    require(typ in STYLE["chart_type_policy"], STYLE["forbidden"].get(typ, "unsupported chart"))
    require(x in maps and y in maps and x != y, "axis columns")
    require(
        c.get("rejected_charts")
        and all(
            v.get("chart_type") != typ and string(v.get("reason")).strip()
            for v in c["rejected_charts"]
        ),
        "give rejected chart and reason",
    )
    e = c["error_bar_type"]
    require(e in ["SD", "SE", "IQR", "MAD", "CI95", "none"], "error_bar_type")
    if typ in (BAR, STACK):
        require(
            e == "none" and c.get("baseline", 0) == 0 and not c.get("truncate"),
            "zero baseline only",
        )
    if typ == BOX:
        require(e == "IQR", "box needs IQR")
    if typ == FIT:
        require(e == "CI95", "regression needs CI95")
    if typ == DOT:
        require(e in ("SD", "SE", "CI95"), "mean interval required")
    if typ != STACK:
        require(maps[y]["scale"] in ("continuous", "count"), "numeric outcome")
    require(maps[x]["scale"] != "time_series" or typ in (FIT, TREND), "time trend required")
    center = "median" if e in ("IQR", "MAD") else "mean"
    require(c.get("center", center) == center, "incompatible center")
    c["center"] = center
    c["y_scale"] = c.get("y_scale") or c.get("scale") or "linear"
    c["x_scale"] = c.get("x_scale") or "linear"
    if c.get("filter"):
        require(isinstance(c["filter"], dict) and set(c["filter"]) <= set(maps), "unknown filter")
    cleaned = classify_rows(t, t.get("dedup_keys", []), maps, charts or [c], [])
    rows = filtered_rows((r for r in cleaned if r["_status"] == "KEEP"), c)
    labels = {r[x] for r in rows}
    times = {}
    if typ in (TREND, FIT):
        scale_x = maps[x]["scale"]
        if typ == FIT:
            require(
                scale_x in ("continuous", "count", "ordinal", "time_series"), "numeric predictor"
            )
        times = time_coordinates(labels, unique=typ == TREND or scale_x == "ordinal")
        if scale_x == "ordinal":
            order = sorted(labels, key=levels(maps[x]).get)
            require(order == sorted(labels, key=times.get), "ordinal time order")
    for k, col in [("x", x), ("y", y)]:
        scale = c[k + "_scale"]
        if scale != "linear":
            require(
                scale in ("log10", "ln", "log2")
                and typ not in (BAR, STACK)
                and (k == "y" or typ in (TREND, FIT)),
                "illegal scale",
            )
            vals = times.values() if k == "x" else [r[col] for r in rows]
            require(all(float(v) > 0 for v in vals if v != ""), "nonpositive log domain")
    n = len(labels)
    if typ not in (TREND, FIT, FACET) and n > 12:
        require(typ == BAR and 1 <= c.get("top_k", 0) <= 11, "facet or aggregate")
    if typ == BAR:
        require(c.get("aggregate") in ("sum", "count"), "rank totals only")
    color_count = len({r[y] for r in rows}) if typ == STACK else 1
    require(color_count <= 8, "reduce stack categories")
    journal = c.get("journal") or "science_single_col"
    width = STYLE["journal"][journal]
    require(c.get("width_mm", width) == width, "column width")
    for k, v in dict(
        width_mm=width,
        height_mm=90 if typ == FIT else 70,
        dpi=300,
        min_font_pt=6,
        line_width_pt=0.6,
        formats=["svg"],
        palette=STYLE["default_palette"],
        redundant_encoding=False,
    ).items():
        c.setdefault(k, v)
    require(
        c["dpi"] >= 300
        and c["min_font_pt"] >= (5 if journal.startswith("nature") else 6)
        and c["line_width_pt"] >= 0.5
        and c["height_mm"] >= 56,
        "journal limits",
    )
    require(
        "svg" in c["formats"] and set(c["formats"]) <= {"svg", "pdf", "png", "mpl_svg"},
        "SVG required",
    )
    c["colors"] = c.get("colors") or STYLE["palettes"][c["palette"]]
    c["distances"] = mapped_palette(c, color_count)
    c["unit"] = maps[y].get("unit") or "1"
    c["x_unit"] = maps[x].get("unit") or "1"
    if typ == STACK:
        c["unit"] = "%"
    if typ == BAR and c["aggregate"] == "count":
        c["unit"] = "count"
    d = c.get("design_type") or ("regression" if typ == FIT else "descriptive_only")
    require((typ == FIT) == (d == "regression"), "require OLS and scatter")
    if typ in (BAR, TREND):
        require(d == "descriptive_only", "descriptive chart")
    if typ == STACK:
        require(
            d in ("contingency", "descriptive_only") and maps[y]["scale"] == "nominal",
            "nominal parts",
        )
    if typ in (BOX, DOT, FACET):
        require(
            d
            in ("descriptive_only", "two_independent", "k_independent", "paired_two", "k_repeated"),
            "comparison design",
        )
    if c.get("top_k") is not None:
        require(typ == BAR and 1 <= c["top_k"] <= 11, "invalid top_k")
    choices = RULE["methods"][d]
    method = c.get("method") or choices[0]
    require(
        method in choices and (d not in ("two_independent", "paired_two") or n == 2),
        "group count or method",
    )
    require(
        d == "descriptive_only"
        or c.get("auto_route_by_assumptions", True)
        and c.get("normality", True)
        and c.get("homogeneity", True),
        "assumption checks required",
    )
    pair = c.get("pairing_col")
    if d in ("paired_two", "k_repeated"):
        require(pair in maps, "pairing column required")
    elif d != "descriptive_only":
        for col, m in maps.items():
            if (
                col == pair
                or m["scale"] == "id"
                and re.search("subject|patient|sample|个体", col, re.I)
            ):
                ids = (
                    [v[0] for v in set((r[col], dump(r)) for r in t["rows"] if r[col])]
                    if col in t.get("dedup_keys", [])
                    else [r[col] for r in t["rows"] if r[col]]
                )
                require(len(ids) == len(set(ids)), "repeated subjects")
    c.update(design_type=d, method=method)


def validate(plan, inv, w):
    p = copy.deepcopy(plan)
    require(
        not re.search(
            r'"(?:impute\w*|fill\w*|nd_to_zero|missing_to_zero)"\s*:\s*(?!false|null)',
            dump(p),
            re.I,
        ),
        "imputation forbidden",
    )
    tables = {t["table_id"]: t for t in inv["tables"]}
    p["unit_rules"] = arr(p.get("unit_rules"))
    for r in p["unit_rules"]:
        factor(r["from"], r["to"])
    p["dedup_policy"] = obj(p.get("dedup_policy"))
    overrides = {(m["table_id"], m["column"]): m for m in arr(p.get("column_mappings"))}
    p["column_mappings"] = []
    mapping = {}
    for tid, t in tables.items():
        maps = mapping[tid] = {}
        keys = p["dedup_policy"].setdefault(tid, []) or []
        require(set(keys) <= set(t["columns"]), "dedup key")
        p["dedup_policy"][tid] = keys
        for k, v in t["variables"].items():
            m = overrides.pop((tid, k), {})
            m.update(table_id=tid, column=k, scale=m.get("scale") or v["scale"])
            if v["ordinal_levels"]:
                require(m["scale"] == "ordinal", "ordinal coercion")
                m.setdefault("ordinal_levels", v["ordinal_levels"])
                require(
                    [a for a in levels(m) if a in v["ordinal_levels"]] == v["ordinal_levels"],
                    "ordinal order",
                )
            require(
                m["scale"]
                in ("ordinal", "continuous", "count", "id", "time_series", "unit_col", "nominal"),
                "scale",
            )
            if m["scale"] == "ordinal":
                require(levels(m), "ordinal levels")
            if "Na" in arr(m.get("missing_codes")):
                evidence(w, m, {"data_dictionary"})
                require(not re.search(r"\bnot\b|不|禁止", m["quote"], re.I), "Na protected")
                require(
                    re.search(r"\bNa\b", m["quote"])
                    and re.search("missing|缺失", m["quote"], re.I),
                    "Na protected",
                )
            if m.get("unit_col"):
                require(m["unit_col"] in t["columns"], "unit column")
            if k.lower() == "ph":
                m.setdefault("bounds", [0, 14])
            if m["scale"] == "count" or re.search("concentration|浓度", k, re.I):
                m.setdefault("bounds", [0, 1e300])
            m["allowed_units"] = [
                unit(r["from"]) for r in p["unit_rules"] if unit(r["to"]) == unit(m.get("unit"))
            ]
            maps[k] = m
            p["column_mappings"].append(m)
    require(not overrides, "unknown column")
    seen = set()
    for c in p["charts"]:
        cid = c["chart_id"]
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,40}", cid) and cid not in seen, "chart id")
        seen.add(cid)
        tid = c["table_id"]
        chart_type_policy(
            c, dict(tables[tid], dedup_keys=p["dedup_policy"][tid]), mapping[tid], p["charts"]
        )
    require(seen, "charts required")
    require(
        not validate_against_contract(p, load(ROOT / "schemas/clean_and_viz_plan.schema.json")),
        "plan schema",
    )
    return p


def lock(p, w):
    return dict(
        plan_sha256=sig(p),
        rules_sha256=sig([RULE, STYLE]),
        inventory_sha256=sha(w / "data_inventory.json"),
        chunks_sha256=sha(w / "rule_chunks.jsonl"),
    )


def locked(w):
    p = load(w / "frozen_clean_and_viz_plan.json")
    require(load(w / "clean_and_viz_plan_lock.json") == lock(p, w), "plan lock drift")
    return p


def main(a):
    p = validate(load(a.plan), inventory(a.work), a.work)
    write(a.work / "frozen_clean_and_viz_plan.json", p)
    l = lock(p, a.work)
    write(a.work / "clean_and_viz_plan_lock.json", l)
    return l


if __name__ == "__main__":
    cli("viz_plan", parser(), main)
