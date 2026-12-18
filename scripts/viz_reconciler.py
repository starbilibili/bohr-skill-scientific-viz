from viz_code_and_integrity_auditor import *


COUNT = re.compile(
    r"(?P<kind>总计|共纳入|纳入|合计|保留|total(?: kept)?|总样本量|原始行数|输入(?:行数)?|input_rows|raw_rows|input(?:\s+rows?)?|kept)"
    r"\s*[:=：]?\s*(?P<number>\d+)(?![\d.])(?:\s*(?:条|行|个|例|篇|records?|samples?|rows?)|(?=\s*$|[，,。;；)）]))"
    r"|(?:^|[，,。;；(（])\s*(?P<bare>\d+)\s*(?:条|行|例|篇|records?|samples?|rows?)"
    r"|共\s*(?P<aggn>\d+)\s*(?:条|行|例|篇|个(?:样本|观测|记录|病例|数据)|records?|samples?|rows?)",
    re.I,
)
GROUP = re.compile(
    r"组|阶段|分类|分面|\b(?:subgroups?|groups?|facets?|categories|category|stage\s+[ivx0-9]+|day_\d+|Iris-[a-z]+)\b",
    re.I,
)
PER_GROUP = re.compile(r"每组|各组|\b(?:per\s+group|each\s+(?:group|stage|category)|subgroups?)\b", re.I)
GROUP_RANGE = re.compile(
    r"(?<![A-Za-z0-9_-])(stage|grade)\s+[ivx0-9]+\s*[-–—]\s*(?:\1\s+)?[ivx0-9]+(?![A-Za-z0-9_-])",
    re.I,
)
AGGREGATE = re.compile(
    r"共|合计|总计|总量|汇总|间|分布|比较|对比|total|comparison|distribution|across"
    rf"|{GROUP_RANGE.pattern}",
    re.I,
)
P_KEYS = ("p", "p_raw", "p_adj", "p_adj_holm", "p_adj_fdr_bh")


def mentioned(label, text):
    return re.search(r"(?<![A-Za-z0-9_-])" + re.escape(label) + r"(?![A-Za-z0-9_-])", text, re.I)


def scope(prefix, charts, totals):
    # The nearest explicit owner wins when a sentence lists several panels.
    owners = {r["chart_id"] for r in charts} | set(totals)
    refs = [(m.start(), k) for k in owners if (m := mentioned(k, prefix))]
    refs.extend(
        (m.start(), m[0].upper())
        for m in re.finditer(r"(?<![A-Za-z0-9_-])[TF]\d+(?![A-Za-z0-9_-])", prefix, re.I)
    )
    owner = max(refs)[1] if refs else None
    if owner in totals:
        return owner, [r for r in charts if r.get("table_id") == owner]
    if owner:
        return owner, [r for r in charts if r["chart_id"] == owner]
    return None, charts


def group_counts(context, candidates):
    # Only range separators may break the identifier boundary in mentioned().
    context = GROUP_RANGE.sub(lambda m: m[0].replace("-", "–"), context)
    groups = [(k, n) for r in candidates for k, n in r["sample_sizes"]["n_per_group"].items()]
    named = [n for k, n in groups if k != "all" and mentioned(str(k), context)]
    return named, [n for k, n in groups if k != "all"]


def verify_viz_numbers(text, f, chart_id=None):
    errors = []
    totals = f["row_accounting"]
    charts = f["charts"]
    bound = [r for r in charts if r["chart_id"] == chart_id] if chart_id else charts
    kept = sum(t["kept"] for t in totals.values())
    raw = sum(t["input_rows"] for t in totals.values())

    def redact(m):
        # Table IDs bind local counts. A year followed by a row unit is a count.
        if re.fullmatch(r"T\d+", m[0], re.I):
            return m[0]
        if re.fullmatch(r"(?:19|20)\d\d", m[0]) and (
            re.search(
                r"(?:纳入|合计|保留|总计|总样本量|原始行数|total|kept|input_rows|n(?:_valid)?)\s*[:=：]?\s*$",
                m.string[: m.start()],
                re.I,
            )
            or re.match(r"\s*(?:条|行|例|篇|records?|samples?|rows?)", m.string[m.end() :], re.I)
        ):
            return m[0]
        return " "

    for pat in RULE["whitelist"]:
        text = re.sub(pat, redact, text, flags=re.I)
    for line in clauses(text):
        multiple_n = len(re.findall(r"(?<![A-Za-z_])n\s*[=:：]", line, re.I)) > 1
        for m in COUNT.finditer(line):
            kind = (m["kind"] or ("共" if m["aggn"] else "")).lower()
            number = int(m["number"] or m["bare"] or m["aggn"])
            prefix = re.split(r"[。;；!?！？]", line[: m.start()])[-1]
            owner, candidates = scope(prefix, charts, totals)
            if not owner:
                candidates = bound
            local = re.split("[，,]", prefix)[-1]
            # COUNT consumes aggregate words such as 共纳入 and total kept.
            aggregate = AGGREGATE.search(local) or AGGREGATE.search(kind)
            named, sizes = group_counts(local, candidates)
            if kind in ("原始行数", "input_rows", "raw_rows", "输入", "输入行数", "input", "input row", "input rows"):
                vals = (
                    [totals[owner]["input_rows"]]
                    if owner in totals
                    else ([r["n_raw"] for r in candidates] if owner else [raw])
                )
            elif not aggregate and (len(named) == 1 or PER_GROUP.search(local)):
                vals = named or sizes
            elif re.search(r"局部|子集|小计|subset", local, re.I):
                vals = sizes + [r["n_valid"] for r in candidates]
            elif owner in totals:
                vals = [totals[owner]["kept"]]
            elif owner or (chart_id and (GROUP.search(local) or AGGREGATE.search(local))):
                vals = [r["n_valid"] for r in candidates]
            elif named:
                # Without an ID, stage labels still identify the relevant chart totals.
                vals = [r["n_valid"] for r in candidates if group_counts(local, [r])[0]]
            elif kind == "kept" and not re.search(r"全局|总计|overall|global|in total", line, re.I):
                # English captions also use bare "kept K records" for a single source.
                vals = [kept] + [r["n_valid"] for r in candidates]
                vals.extend(
                    t["kept"]
                    for tid, t in totals.items()
                    if not chart_id or any(r.get("table_id") == tid for r in candidates)
                )
            else:
                vals = [kept]
                if chart_id:
                    vals += [r["n_valid"] for r in candidates]
            if number not in vals:
                errors.append(m[0])

        def metrics(data, keys):
            if isinstance(data, list):
                for v in data:
                    yield from metrics(v, keys)
            if isinstance(data, dict):
                for k, v in data.items():
                    if k in keys and isinstance(v, (float, int)):
                        yield v
                    elif k not in ("points", "without_outliers"):
                        yield from metrics(v, keys)

        for m in re.finditer(
            r"(?<![A-Za-z_])(n_valid|n|p_adj(?:_holm|_fdr_bh)?|p_raw|p|mean|median|sd|se|r_squared|R²|均值|中位数|标准差)\s*[=:：]\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?)",
            line,
            re.I,
        ):
            name = m[1].lower()
            name = {
                "r²": "r_squared",
                "均值": "mean",
                "中位数": "median",
                "标准差": "sd",
            }.get(name, name)
            prefix = re.split(r"[。;；!?！？]", line[: m.start()])[-1]
            owner, candidates = scope(prefix, charts, totals)
            if not owner:
                owner, candidates = scope(line, charts, totals)
            if not owner:
                candidates = bound
            if name in ("n", "n_valid"):
                vals = [r["n_valid"] for r in candidates]
                named, sizes = group_counts(prefix, candidates)
                if name == "n" and (named or GROUP.search(line) or multiple_n):
                    vals.extend(sizes)
                if float(m[2]) not in vals:
                    errors.append(m[0])
                continue
            keys = P_KEYS if name == "p" else (name,)
            vals = [v for r in candidates for v in metrics(r, keys)]
            if not any(math.isclose(float(m[2]), v, abs_tol=1e-9, rel_tol=1e-5) for v in vals):
                errors.append(m[0])
    return errors


def audit_prose(text, f, chart_id=None):
    require(not overclaim_scan(text), "overclaim " + str(overclaim_scan(text)))
    errors = verify_viz_numbers(text, f, chart_id)
    require(not errors, "number drift " + str(errors[:3]))


def conservation(w, o):
    inv = inventory(w)
    p, f = read_frozen(w)
    restore_tables(w, inv)
    art, _ = compute(inv, p)
    for k, v in art.items():
        expected = v if isinstance(v, str) else dump(v) + "\n"
        require(
            readable(safe_boundary(w, k)).read_bytes() == expected.encode(), "recompute drift " + k
        )
    a = load(w / "viz_audit.json")
    charts, resolved = reviewed(w, p, load(w / "reviewed.json"))
    require(a["charts"] == charts and a["resolved_conflicts"] == resolved, "review drift")
    checks = []
    for c, r in zip(charts, f["charts"]):
        path = o / "charts" / (c["chart_id"] + ".svg")
        require(sha(path) == sha(w / "charts" / path.name), "chart drift")
        checks.append(audit(path, c, r))
        for ext in set(c["formats"]) - {"svg"}:
            cid = c["chart_id"]
            name = export_name(cid, ext)
            exports = a.get("exports", {}).get(cid, {})
            if name not in exports:
                status = a.get("export_status", {}).get(cid, {}).get(ext)
                reported = any(
                    issue.startswith(f"{cid}:export:{name}:")
                    or issue in (cid + ":font_glyph_missing", cid + ":optional export disabled")
                    for issue in a.get("blocking_issues", [])
                )
                if status is not None:
                    require(
                        status.get("state") in ("disabled", "font_glyph_missing", "failed")
                        and reported,
                        "unreported export failure " + name,
                    )
                else:
                    require(reported, "unreported export failure " + name)
                continue
            require(sha(o / "charts" / name) == exports[name], "export drift")
    require(checks == a["checks"] and fingerprint(f, checks) == a["fingerprint"], "audit drift")
    require(not verify_viz_numbers(art["verified_viz_snippet.md"], f), "snippet drift")
    return f, a


def reconcile(w, payload):
    inv = inventory(w)
    o = absolute(inv["output"])
    f, a = conservation(w, o)
    require(
        not validate_against_contract(
            {k: v for k, v in payload.items() if v != None},
            load(ROOT / "schemas/viz_reconcile_payload.schema.json"),
        ),
        "payload schema",
    )
    scoped = {"figure_interpretations", "caption_blocks", "claims"}
    for text in authored({k: v for k, v in payload.items() if k not in scoped}):
        audit_prose(text, f)
    for key in scoped:
        for item in arr(payload.get(key)):
            for text in authored(item):
                audit_prose(text, f, item.get("chart_id"))
    ids = {r["chart_id"] for r in f["charts"]}
    for key in ["figure_interpretations", "caption_blocks"]:
        require(
            {x["chart_id"] for x in arr(payload.get(key)) if string(x.get("text")).strip()} == ids,
            key + " coverage",
        )
    claims = arr(payload.get("claims"))
    seen = set()
    for x in claims:
        require(
            re.fullmatch("C[0-9]+", x["id"])
            and x["id"] not in seen
            and x["chart_id"] in ids
            and x["text"].strip()
            and "\n" not in x["text"],
            "claim binding",
        )
        if x.get("quote") or x.get("anchor"):
            evidence(w, x)
        seen.add(x["id"])
    cards = []
    for c, r, check in zip(a["charts"], f["charts"], a["checks"]):
        cid = c["chart_id"]

        def take(k):
            return next(x["text"] for x in payload[k] if x["chart_id"] == cid)

        legend = {
            BOX: "individual dots, median, quartiles",
            TREND: "connected estimates and interval band",
            BAR: "length from zero, " + c.get("aggregate", "sum"),
            STACK: "shares by segment number",
            DOT: "point and interval",
            FIT: "observations, fitted mean and residuals",
            FACET: "separate groups, common scale",
        }[c["chart_type"]]
        method = r["selected_primary_method"]
        test_label = method + (
            f", Holm p_adj={r['p_adj']:.7g}" if r["p_adj"] != None else ", no inference"
        )
        if not r["n_valid"]:
            legend = "empty_after_filter, no estimates"
        groups_txt = "; ".join(f"{k}: n={v}" for k, v in r["sample_sizes"]["n_per_group"].items())
        err_desc = (
            f"{c['center']} / {c['error_bar_type']}"
            if c["chart_type"] not in (STACK, BAR)
            else f"error_bar={c['error_bar_type']}"
        )
        caption = f"{cid} · {c.get('title') or STYLE['chart_type_policy'][c['chart_type']]} — {c['y']} ({c['unit']}) by {c['x']} ({c['x_unit']}). {legend}. Scales {c['x_scale']}/{c['y_scale']}. {err_desc}. n={r['n_valid']}; {groups_txt}. {test_label}. {take('caption_blocks')} Association only. {c['width_mm']} mm, {c['dpi']} dpi target."
        if not r["n_valid"]:
            caption = f"{cid} · empty_after_filter. No valid records, no inference."
        cards.append(
            dict(
                chart_id=cid,
                path="charts/" + cid + ".svg",
                chart_type=c["chart_type"],
                caption=caption,
                interpretation=(
                    take("figure_interpretations") if r["n_valid"] else "No valid records."
                ),
                rationale=STYLE["chart_type_policy"][c["chart_type"]],
                rejected_charts=c["rejected_charts"],
                table_id=c["table_id"],
                warnings=r["diagnostic_warnings"],
                **check,
            )
        )
    return dict(
        cards=cards,
        claims=claims,
        fingerprint=a["fingerprint"],
        payload=payload,
        conservation=["rows", "columns_units_missing", "statistics", "geometry"],
    )


def main(a):
    metrics = reconcile(a.work, load(a.payload))
    write(a.work / "reconciled_viz_metrics.json", metrics)
    return dict(conservation=metrics["conservation"], fingerprint=metrics["fingerprint"])


if __name__ == "__main__":
    cli("viz_reconcile", parser(), main)
