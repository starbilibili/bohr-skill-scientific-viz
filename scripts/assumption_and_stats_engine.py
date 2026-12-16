from chart_spec_and_clean_planner import *
import stat_math as sm


class Cross:
    def __init__(self, skip):
        self.diffs = []
        self.notes = []
        self.s = None
        if not skip:
            try:
                import scipy.stats as s

                self.s = s
            except ImportError:
                pass

    def check(self, name, p, x, y=None, g=None, alt="two_sided", exact=False):
        s = self.s
        if s is None or p is None:
            return
        a = alt.replace("_", "-")
        funcs = {
            "shapiro": lambda: s.shapiro(x),
            "levene": lambda: s.levene(*g, center="median"),
            "one_sample_t": lambda: s.ttest_1samp(x, 0, alternative=a),
            "student_t": lambda: s.ttest_ind(x, y, alternative=a),
            "welch_t": lambda: s.ttest_ind(x, y, equal_var=False, alternative=a),
            "paired_t": lambda: s.ttest_rel(x, y, alternative=a),
            "mann_whitney_u": lambda: s.mannwhitneyu(
                x, y, alternative=a, method="exact" if exact else "asymptotic"
            ),
            "wilcoxon_signed_rank": lambda: s.wilcoxon(
                [v for v in x if v], alternative=a, method="exact" if exact else "approx"
            ),
            "one_way_anova": lambda: s.f_oneway(*g),
            "kruskal_wallis": lambda: s.kruskal(*g),
            "friedman": lambda: s.friedmanchisquare(*g),
            "chi_square": lambda: s.chi2_contingency(g, correction=False),
            "fisher_exact": lambda: s.fisher_exact(g, alternative=a),
            "pearson_r": lambda: s.pearsonr(x, y, alternative=a),
            "spearman_rho": lambda: s.spearmanr(x, y, alternative=a),
        }
        funcs["one_sample_wilcoxon"] = funcs["wilcoxon_signed_rank"]
        try:
            if name not in funcs:
                return
            p2 = float(funcs[name]()[1])
            require(math.isfinite(p2), "nonfinite")
            self.diffs.append(abs(p - p2))
        except Exception as e:
            self.notes.append(name + ":" + str(e)[:80])


def analyze(h, rows, m, seed, exclude, cross, mappings=None):
    d = design(h)
    y = h["outcome_col"]
    g = h.get("group_col")
    pair = h.get("pairing_col")
    pred = h.get("predictor_cols") or []
    mappings = mappings or {y: m}
    orders = {c: levels(v) for c, v in mappings.items() if v["scale"] == "ordinal"}

    def ordered(c, values):
        order = orders.get(c)
        if order:
            require(values <= order.keys(), "unknown ordinal level: " + c)
            return sorted(values, key=order.get)
        return sorted(values)

    def score(r, c):
        v = r[c]
        if orders.get(c):
            require(v in orders[c], "unknown ordinal level: " + c)
            v = orders[c][v]
        try:
            x = float(v)
        except ValueError:
            raise ValueError("numeric outcome or order_levels required: " + c) from None
        require(math.isfinite(x), "nonfinite score")
        return x

    method = h["planned_primary_method"]
    alt = h["direction"]
    paired = d in ("paired_two", "k_repeated")
    cat = d == "contingency"
    scatter = d in ("correlation", "regression")
    numeric = m["scale"] in ("continuous", "count", "ordinal") and not cat
    if d == "descriptive_only" and m["scale"] == "ordinal":
        numeric = False
    needed = [y] + pred + ([g] if g else []) + ([pair] if pair else [])
    rows = [r for r in rows if not h.get("subset_groups") or r[g] in h["subset_groups"]]
    dup = sum(r["_status"] == "DUPLICATE_REMOVED" for r in rows)
    valid = [r for r in rows if r["_status"] == "KEEP" and all(r[k] != "" for k in needed)]
    missing = len(rows) - dup - len(valid)

    def flagged(r):
        return any(r[k + "__flag"].startswith("OUTLIER") for k in [y] + pred)

    nflag = sum(map(flagged, valid))
    if exclude:
        valid = [r for r in valid if not flagged(r)]
    labels = h.get("group_order") or ordered(g, {r[g] for r in rows if r[g]}) if g else ["all"]
    groups = {l: [] for l in labels}
    xs = [[score(r, k) for r in valid] for k in pred]
    if paired or h.get("aggregation_policy") == "mean":
        pairs = defaultdict(lambda: defaultdict(list))
        for r in valid:
            pairs[r[pair]][r[g]].append(score(r, y))
        for bucket in pairs.values():
            if paired and len(bucket) != len(groups):
                missing += sum(map(len, bucket.values()))
                continue
            for l, v in bucket.items():
                groups[l].append(st.mean(v))
    else:
        for r in valid:
            groups[r[g] if g else "all"].append(score(r, y) if numeric else r[y])
    G = list(groups.values())
    sizes = {l: len(v) for l, v in groups.items()}
    notes = []
    post = []
    summary = {l: sm.describe(v) if numeric else dict(Counter(v)) for l, v in groups.items()}
    chart = (
        "paired"
        if paired
        else "continuous" if scatter else "categorical" if not numeric else "normal"
    )
    result = dict(
        hypothesis_id=h["hypothesis_id"],
        design_type=d,
        family_id=h["multiplicity_family"],
        scope_mode="with_outliers_excluded" if exclude else "with_outliers_retained",
        endpoint_tier=h.get("endpoint_tier"),
        n_raw=len(rows),
        n_aggregated=len(rows) - dup - missing - (nflag if exclude else 0) - sum(sizes.values()),
        n_valid=sum(sizes.values()),
        sample_sizes={"n_per_group": sizes},
        missing_excluded_count=missing,
        duplicate_removed_count=dup,
        outlier_flagged_count=nflag,
        unit=m.get("unit"),
        outcome_var=y,
        descriptive_summary=summary,
        normality={},
        homogeneity={},
        diagnostic_warnings=notes,
        posthoc=post,
        alpha=h.get("alpha", 0.05),
        sensitivity_method=None,
        chart_recommendation=ROUTE["charts"][chart],
        routing_rationale="design: " + d,
    )
    result.update(
        sm.test("NA", None, None, None, "NA", None, [None, None]),
        selected_primary_method="descriptive_only",
    )

    if missing and missing * 2 >= len(rows):
        notes.append("HIGH_MISSINGNESS")

    def finish():
        result["chart_recommendation"] = ROUTE["charts"][chart]
        return result, groups, xs

    if (
        not sizes
        or min(sizes.values()) < 2
        or (d in ("paired_two", "two_independent") and len(G) != 2)
        or (cat and len(G) < 2)
        or (d.startswith("k_") and len(G) < 3)
    ):
        notes.append("INSUFFICIENT_N")
        return finish()
    if d == "descriptive_only":
        return finish()

    def run(name, x=None, y2=None, gs=None):
        if name in ("welch_t", "student_t"):
            r = sm.ttest(x, y2, name == "student_t", alt)
        elif name in ("one_sample_t", "paired_t"):
            r = sm.ttest(x, alt=alt)
        elif name in ("mann_whitney_u", "wilcoxon_signed_rank", "one_sample_wilcoxon"):
            r = sm.ranktest(x, y2, seed, alt)
        elif name in ("one_way_anova", "welch_anova"):
            r = sm.anova(gs, name == "welch_anova", seed)
        elif name in ("kruskal_wallis", "friedman"):
            r = sm.kruskal(gs, seed, name == "friedman")
        elif name in ("pearson_r", "spearman_rho"):
            r = sm.correlation(x, y2, name == "spearman_rho", alt)
        elif name == "ols_regression":
            r = sm.ols(xs, G[0], alt, seed)
        else:
            raise ValueError(name)
        if (
            cross.s is not None
            and name in ("welch_anova", "ols_regression")
            and r["p_raw"] is not None
        ):
            value = r["statistic"]["value"]
            df = r["statistic"]["df"]
            if name == "welch_anova":
                ref = cross.s.f.sf(value, *df)
            else:
                ref = sm.sided(cross.s.t.cdf(value, df), cross.s.t.sf(value, df), alt)
            cross.diffs.append(float(abs(ref - r["p_raw"])))
        if name == "paired_t":
            cross.check(name, r["p_raw"], *G, alt=alt)
        else:
            cross.check(name, r["p_raw"], x, y2, gs, alt, bool(r.get("exact")))
        return r

    try:
        if cat:
            cats = ordered(y, set(sum(G, [])))
            tab = [[v.count(c) for c in cats] for v in G]
            if len(cats) < 2:
                notes.append("ZERO_VARIANCE_IN_GROUP")
                return finish()
            r = sm.categorical(tab, seed, method == "fisher_exact", alt)
            name = "fisher_exact" if r["statistic"]["name"] == "OR" else "chi_square"
            if name == "chi_square" and r["fraction_expected_lt5"] > 0.2:
                notes.append("SPARSE_EXPECTED_COUNTS")
            result.update(
                r,
                selected_primary_method=name,
                table=tab,
                levels=cats,
                routing_rationale="minimum expected count " + str(r["min_expected_count"]),
            )
            cross.check(name, r["p_raw"], None, g=tab, alt=alt)
            return finish()
        x = G[0]
        y2 = G[1] if len(G) == 2 else None
        targets = groups
        if d == "paired_two":
            x = [a - b for a, b in zip(*G)]
            y2 = None
            targets = {"difference": x}
        if d == "one_sample":
            x = [v - h.get("null_value", 0) for v in x]
        if scatter:
            x = xs[0]
            y2 = G[0]
            targets = dict(zip(pred + [y], xs + G))
        if d in ("k_independent", "k_repeated") and len(set(sum(G, []))) == 1:
            result.update(
                sm.kruskal(G, seed, paired),
                selected_primary_method="friedman" if paired else "kruskal_wallis",
                homogeneity=sm.levene(G),
            )
            notes.append("TIES_ZERO_VARIANCE")
            return finish()
        if any(max(v) == min(v) for v in list(targets.values()) + G):
            notes.append("ZERO_VARIANCE_IN_GROUP")
            return finish()
        if d == "regression":
            reg = run(method)
            targets = {"residuals": reg["residuals"]}
        for l, v in targets.items():
            test = sm.shapiro(v)
            result["normality"][l] = test
            if not test.get("skipped"):
                cross.check("shapiro", test["p"], v)
        homo = True
        if d.endswith("independent"):
            lev = sm.levene(G)
            result["homogeneity"] = lev
            homo = (lev["p"] or 0) >= 0.05
            cross.check("levene", lev["p"], None, g=G)
        normal = all((v.get("p") or 0) >= 0.05 for v in result["normality"].values())
        if not normal and chart == "normal":
            chart = "skew"
        if min(sizes.values()) < 3:
            notes.append("NORMALITY_SKIPPED_SMALL_N")
            if d not in ("two_independent", "one_sample", "paired_two"):
                return finish()
        choices = ROUTE["methods"][d]
        param = choices[0] if homo or len(choices) < 3 else choices[1]
        rank = choices[-1]
        name = rank if not normal or m["scale"] == "ordinal" or method == rank else param
        if method.startswith("welch") and name != rank:
            name = method
        if h["routing_policy"] == "fixed" and min(sizes.values()) >= 3:
            name = method
        if d == "regression":
            if not normal:
                notes.append("OLS_RESIDUAL_NON_NORMAL")
            r = reg
        else:
            r = run(name, x, y2, G)
        result.update(
            r,
            selected_primary_method=name,
            routing_rationale=f'normality={normal}, homogeneity={homo}, policy={h["routing_policy"]}',
        )
        other = param if name == rank else rank
        if other != name and m["scale"] != "ordinal":
            result.update(sensitivity_method=other, sensitivity=run(other, x, y2, G))
        if d.startswith("k_") and len(G) <= 12:
            for a, b in combinations(groups, 2):
                u, v = groups[a], groups[b]
                sub = (
                    "wilcoxon_signed_rank"
                    if paired
                    else "mann_whitney_u" if name == rank else "welch_t"
                )
                if paired:
                    u, v = [i - j for i, j in zip(u, v)], None
                post.append(dict(groups=[a, b], selected_primary_method=sub, **run(sub, u, v)))
    except (ValueError, ArithmeticError) as e:
        notes.append(str(e) or "UNDEFINED")
    return finish()


def restore_tables(w, inv):
    ts = []
    for a in inv["assets"]:
        if a.get("snapshot") and a["role"] in ("data_table", "control_meta"):
            require(hashfile(w / a["snapshot"]) == a["sha256"], "raw hash")
            ts.extend(parse(w / a["snapshot"], copy.deepcopy(a), True, False)[0])
    if not ts:
        for a in inv["assets"]:
            if (
                a.get("snapshot")
                and a["role"] == "control_meta"
                and a["snapshot"].endswith(".json")
            ):
                ts.extend(parse(w / a["snapshot"], copy.deepcopy(a), True, True)[0])
    for j, t in enumerate(ts, 1):
        t["table_id"] = f"T{j:02d}"
    for key in ("rows", "columns", "asset_id", "name", "table_id"):
        require(
            [t[key] for t in ts] == [t[key] for t in inv["tables"]], "snapshot reparse drift " + key
        )


def clean_table(t, p, art, issues):
    tid = t["table_id"]
    keys = p["dedup_policy"][tid]
    maps = {m["column"]: m for m in p["column_mappings"] if m["table_id"] == tid}
    out = classify_rows(t, keys, maps, p["charts"], issues)
    for k, m in maps.items():
        if m["scale"] not in ("continuous", "count"):
            continue
        vals = [float(r[k]) for r in out if r[k] and r["_status"] == "KEEP"]
        if len(vals) >= 5:
            lo, hi = sm.pct(vals, 0.25), sm.pct(vals, 0.75)
            d = 1.5 * (hi - lo)
            for r in out:
                if r[k] and r[k + "__flag"] == "VALID" and not lo - d <= float(r[k]) <= hi + d:
                    r[k + "__flag"] = "OUTLIER_IQR"
    art["cleaned_tables/" + tid + ".csv"] = csv_text(out, list(out[0]))
    art["row_changes.jsonl"] = art.get("row_changes.jsonl", "") + lines(
        [dict(table_id=tid, original=v, cleaned=r) for v, r in zip(t["rows"], out)]
    )
    cnt = Counter(r["_status"] for r in out)
    acc = dict(
        input_rows=len(out),
        kept=cnt["KEEP"],
        **{k: cnt[k] for k in ("missing_excluded", "invalid_quarantined", "dedup_merged")},
    )
    require(sum(acc.values()) == 2 * len(out), "row conservation")
    return [r for r in out if r["_status"] == "KEEP"], acc, maps


def interval(v, c):
    s = sm.describe(v)
    mid = s[c["center"]]
    e = c["error_bar_type"]
    if e == "none":
        return mid, None, None
    if e == "IQR":
        return mid, s["q25"], s["q75"]
    if e == "CI95":
        return (mid, *(s["mean_ci_95"] or [None, None]))
    margin = st.median(abs(a - mid) for a in v) if e == "MAD" else s[e.lower()]
    return (mid, mid - margin, mid + margin) if margin is not None else (mid, None, None)


def series(c, rows, maps, cross):
    typ, x, y, d = c["chart_type"], c["x"], c["y"], c["design_type"]
    rows = filtered_rows(rows, c)
    if typ == TREND or (typ == FIT and maps[x]["scale"] in ("ordinal", "time_series")):
        times = time_coordinates(
            {r[x] for r in rows}, unique=typ == TREND or maps[x]["scale"] == "ordinal"
        )
        if typ == FIT:
            rows = [{**r, x: times[r[x]]} for r in rows]
            maps = {**maps, x: dict(maps[x], scale="continuous")}
    g = None if d in ("one_sample", "regression", "correlation") else x
    h = dict(
        hypothesis_id=c["chart_id"],
        design_type=d,
        outcome_col=y,
        group_col=g,
        pairing_col=c.get("pairing_col"),
        predictor_cols=[x] if d in ("regression", "correlation") else [],
        direction="two_sided",
        routing_policy="auto",
        multiplicity_family=c.get("family") or "all",
        planned_primary_method=c["method"],
    )
    result, groups, xs = analyze(h, rows, maps[y], 17, False, cross, maps)
    if result["outlier_flagged_count"] and rows:
        result["without_outliers"] = analyze(h, rows, maps[y], 17, True, cross, maps)[0]
    result.update(chart_id=c["chart_id"], table_id=c["table_id"], chart_recommendation=typ)
    pts = result["points"] = []
    labels = result["labels"] = list(groups)
    if not result["n_valid"]:
        result["diagnostic_warnings"].append("empty_after_filter")
        return result

    def add(metric, series, xval, v, n, lo=None, hi=None, **extra):
        if c["y_scale"] != "linear" and metric != "residual":
            require(all(a > 0 for a in (v, lo, hi) if a is not None), "log interval outside domain")
        pts.append(
            dict(metric=metric, series=series, x=xval, value=v, n=n, low=lo, high=hi, **extra)
        )

    if typ == FIT:
        result["labels"] = []
        xx = xs[0]
        yy = groups["all"]
        for j, (u, v) in enumerate(zip(xx, yy)):
            add("observation", "all", u, v, 1, row=rows[j]["_row"])
            if "residuals" in result:
                add("residual", "all", u, result["residuals"][j], 1)
        if "coefficients" in result:
            b, m = [v["beta"] for v in result["coefficients"]]
            mean = st.mean(xx)
            ss = math.fsum((u - mean) ** 2 for u in xx)
            n = len(xx)
            width = sm.t_ppf(0.975, n - 2) * math.sqrt(
                math.fsum(v * v for v in result["residuals"]) / (n - 2)
            )
            for j in range(61):
                u = min(xx) + (max(xx) - min(xx)) * j / 60
                v = b + m * u
                w = width * math.sqrt(1 / n + (u - mean) ** 2 / ss)
                add("fit", "all", u, v, n, v - w, v + w)
    elif typ == BAR:

        def total(k):
            return len(groups[k]) if c["aggregate"] == "count" else math.fsum(groups[k])

        labels.sort(key=lambda k: -total(k))
        top = c.get("top_k") or len(labels)
        for j, k in enumerate(labels[:top]):
            add("bar", k, j, total(k), len(groups[k]))
        if top < len(labels):
            require("Other" not in labels, "reserved label")
            add(
                "bar",
                "Other",
                top,
                math.fsum(total(k) for k in labels[top:]),
                sum(len(groups[k]) for k in labels[top:]),
            )
            result["labels"] = labels[:top] + ["Other"]
    elif typ == STACK:
        cats = sorted(set(sum(groups.values(), [])))
        result["categories"] = cats
        for j, (k, v) in enumerate(groups.items()):
            base = 0
            for name in cats:
                part = v.count(name) * 100 / len(v)
                add("part", name, j, part, len(v), base=base)
                base += part
    else:
        if typ == TREND:
            labels.sort(key=times.get)
        for j, k in enumerate(labels):
            v = groups[k]
            if not v:
                continue
            u = times[k] if typ == TREND else j
            mid, lo, hi = interval(v, c)
            if lo is None and c["error_bar_type"] != "none":
                result["diagnostic_warnings"].append("interval_unavailable:" + k)
            add("summary", k, u, mid, len(v), lo, hi)
            if typ in (BOX, FACET):
                for i, a in enumerate(v):
                    add("observation", k, u, a, 1, index=i)
    if c["y_scale"] == "linear" and typ not in (BAR, STACK) and min(v["value"] for v in pts) > 0:
        result["diagnostic_warnings"].append("nonzero_baseline_possible")
    for k, m in maps.items():
        if re.search("batch|plate|批次", k, re.I) and g and len(groups) > 1:
            if len(set(r[k] for r in rows)) > 1 and all(
                len({r[g] for r in rows if r[k] == b}) == 1 for b in set(r[k] for r in rows)
            ):
                result["diagnostic_warnings"].append("batch_confounded:" + k)
    return result


def compute(inv, p, skip=True):
    art = {}
    issues = []
    cross = Cross(skip)
    families = defaultdict(list)
    tables = {t["table_id"]: clean_table(t, p, art, issues) for t in inv["tables"]}
    acc = {k: v[1] for k, v in tables.items()}
    stats = []
    assumptions = {}
    for c in p["charts"]:
        rows, _, maps = tables[c["table_id"]]
        r = series(c, rows, maps, cross)
        stats.append(r)
        assumptions[c["chart_id"]] = {
            k: r[k]
            for k in [
                "normality",
                "homogeneity",
                "sample_sizes",
                "design_type",
                "routing_rationale",
                "diagnostic_warnings",
            ]
        }
        require(
            sum(r["sample_sizes"]["n_per_group"].values()) == r["n_valid"], "sample conservation"
        )
        require(0 <= r.get("r_squared", 0) <= 1, "R squared")
        if any(k.startswith("interval_unavailable") for k in r["diagnostic_warnings"]):
            issues.append(c["chart_id"] + ":interval_unavailable")
        if not r["n_valid"]:
            issues.append(c["chart_id"] + ":empty_after_filter")
        if r["p_raw"] == None and c["design_type"] != "descriptive_only":
            issues.append(c["chart_id"] + ":inference_unavailable")
        families[r["family_id"]].extend([r] + r["posthoc"])
    for family in families.values():
        ps = [1 if r["p_raw"] == None else r["p_raw"] for r in family]
        require(all(0 <= v <= 1 for v in ps), "p range")
        for method in ("holm", "fdr_bh"):
            for r, v in zip(family, sm.adjust(ps, method)):
                r["p_adj_" + method] = None if r["p_raw"] == None else v
        for r in family:
            r["p_adj"] = r["p_adj_holm"]
    frozen = strip_private_raw_fields(
        dict(
            plan_sha256=sig(p),
            charts=stats,
            row_accounting=acc,
            blocking_issues=sorted(set(issues)),
        )
    )
    frozen["fingerprint"] = sig(frozen)
    art.update(
        {
            "row_accounting.json": acc,
            "assumptions.json": assumptions,
            "stats_frozen.json": frozen,
            "plot_spec.json": dict(charts=p["charts"], stats_sha256=sig(frozen)),
        }
    )
    art["verified_viz_snippet.md"] = "".join(
        f"{r['chart_id']} n={r['n_valid']} {r['selected_primary_method']} p_adj={r['p_adj']} (Holm)\n"
        for r in stats
    )
    return art, dict(
        scipy_checks=len(cross.diffs),
        scipy_crosscheck_max_diff=max(cross.diffs, default=None),
        notes=cross.notes,
    )


def main(a):
    w = a.work
    inv = inventory(w)
    p = locked(w)
    restore_tables(w, inv)
    art, cross = compute(inv, p, a.stdlib_only)
    for k, v in art.items():
        write(w / k, v)
    write(w / "crosscheck.json", cross)
    write(w / "freeze.json", {k: sha(w / k) for k in art})
    return dict(fingerprint=art["stats_frozen.json"]["fingerprint"], **cross)


if __name__ == "__main__":
    cli("viz_stats", parser(), main)
