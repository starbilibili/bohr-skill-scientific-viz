from viz_reconciler import *


CHEM_CONTEXT = re.compile(
    r"NMR|carbon|site|atom|position|label|isotope|ring|alkyl|bond|shift"
    r"|碳|位点|标记|核磁|同位素|\[C\d+\]\s*[-–—]\s*\[C\d+\]",
    re.I,
)


def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(x) for x in row) + " |")
    return "\n".join(out)


def project(base, schema, extra):
    for k, v in extra.items():
        if k not in base:
            base[k] = v
    for spec in property_specs(schema, "summary"):
        if validate_against_contract(
            base["summary"], spec, root_schema=schema
        ) and not validate_against_contract(dump(base["summary"]), spec, root_schema=schema):
            base["summary"] = dump(base["summary"])
            break
    return prune_closed(with_status(base, schema, True), schema, schema)


def assemble(w, case, m, draft, append, projection):
    inv = inventory(w)
    f = load(w / "stats_frozen.json")
    a = load(w / "viz_audit.json")
    payload = m["payload"]
    cards = m["cards"]
    claims = m["claims"]
    audit_prose(draft, f)
    known = {x["id"]: x for x in claims}
    for line in draft.splitlines():
        for cid in re.findall(r"\[(C\d+)\]", line):
            if cid not in known:
                require(CHEM_CONTEXT.search(line), "unknown claim")
    for x in claims:
        anchor = "[" + x["id"] + "]"
        if anchor not in draft and append:
            draft += "\n" + anchor + " " + x["text"] + " (" + x["chart_id"] + ")"
        require(
            any(anchor in l and x["text"] in l for l in draft.splitlines()),
            "claim missing " + anchor,
        )
    require(all(len(re.findall(r"\[C\d+\]", l)) <= 12 for l in draft.splitlines()), "split claims")
    issues = inv["blocking_issues"] + f["blocking_issues"] + a["blocking_issues"]
    schema, notes = contract(case)
    uncertainty = (
        list(arr(payload.get("uncertainty")))
        + notes
        + inv["advisory_issues"]
        + arr(payload.get("unresolved_exceptions"))
        + issues
    )
    uncertainty += [r["chart_id"] + ":" + x for r in f["charts"] for x in r["diagnostic_warnings"]]
    uncertainty.append(
        "Associations cannot establish causation. Check sampling independence and source units."
    )
    summary = dict(
        charts=len(cards),
        kept=sum(x["kept"] for x in f["row_accounting"].values()),
        fingerprint=m["fingerprint"],
    )
    sources = [
        {k: t.get(k) for k in ("asset_id", "relpath", "sha256", "role")} for t in inv["assets"]
    ]
    stats = [{k: v for k, v in r.items() if k not in ("points", "residuals")} for r in f["charts"]]
    art = {
        "chart_selection_and_audit.csv": csv_text(cards, list(cards[0])),
        "statistical_summary_table.csv": csv_text(
            stats, sorted(set().union(*(s.keys() for s in stats)))
        ),
    }
    for k in (
        "snapshot_manifest.json",
        "row_accounting.json",
        "assumptions.json",
        "stats_frozen.json",
        "plot_spec.json",
        "viz_audit.json",
        "frozen_clean_and_viz_plan.json",
        "crosscheck.json",
        "rollback_verification.json",
        "row_changes.jsonl",
        "reviewed.json",
    ):
        art[k] = readable(w / k).read_bytes()
    for t in inv["tables"]:
        k = "cleaned_tables/" + t["table_id"] + ".csv"
        art[k] = readable(w / k).read_bytes()
    gate_note = "partial（存在阻断项）" if issues else "候选就绪（待 8 项门禁终审，以 result.json 为准）"
    acc = f["row_accounting"]
    quick = md_table(
        ["项目", "值"],
        [
            ["图件数", len(cards)],
            ["保留行数", summary["kept"]],
            ["门禁状态", gate_note],
            ["最大几何误差", f"{a['max_element_err']:.3g}"],
            ["复算命令", "python3 -B repro_viz.py new_directory"],
        ],
    )
    sources_table = md_table(
        ["asset_id", "relpath", "role", "sha256"],
        [[t["asset_id"], t["relpath"], t.get("role"), t["sha256"]] for t in sources],
    )
    cleaning_table = md_table(
        ["table_id", "input_rows", "kept", "missing_excluded", "invalid_quarantined", "dedup_merged"],
        [
            [
                tid,
                v["input_rows"],
                v["kept"],
                v.get("missing_excluded", 0),
                v.get("invalid_quarantined", 0),
                v.get("dedup_merged", 0),
            ]
            for tid, v in acc.items()
        ],
    )
    methods_table = md_table(
        ["chart_id", "design_type", "method", "n_valid", "p_raw", "p_adj"],
        [
            [
                r["chart_id"],
                r["design_type"],
                r["selected_primary_method"],
                r["n_valid"],
                f"{r['p_raw']:.7g}" if r["p_raw"] is not None else "—",
                f"{r['p_adj']:.7g}" if r["p_adj"] is not None else "—",
            ]
            for r in f["charts"]
        ],
    )
    snippet = readable(w / "verified_viz_snippet.md").read_text().strip()
    snippet_bullets = "\n".join("- " + l for l in snippet.splitlines() if l.strip())
    report = [
        "# Scientific visualization audit",
        "## 交付物快览",
        quick,
        "## 1. Sources",
        sources_table,
        "## 2. Cleaning",
        cleaning_table,
        "See row_changes.jsonl for original fields and exclusion flags.",
        "## 3. Assumptions and methods",
        methods_table,
        snippet_bullets,
        "## 4. Figures",
    ]
    for c in cards:
        rejected = "; ".join(f"{x['chart_type']} ({x['reason']})" for x in c["rejected_charts"])
        report += [
            "![" + c["chart_id"] + "](" + c["path"] + ")",
            c["caption"],
            c["interpretation"],
            c["rationale"] + ". Rejected: " + rejected + ".",
            f"Source {c['table_id']}, maximum geometry error {c['max_element_err']:.3g}.",
        ]
    report += [
        "## 5. Interpretation",
        draft,
        "## 6. Limits and replay",
        "\n".join("- " + str(u) for u in uncertainty),
        "Run python3 -B repro_viz.py new_directory in a private environment. Core "
        + m["fingerprint"],
    ]
    report_text = "\n\n".join(report) + "\n"
    require(not verify_viz_numbers(report_text, f), "report number drift")
    require(not overclaim_scan(report_text), "report overclaim")
    art["viz_report.md"] = report_text
    by_chart = {r["chart_id"]: r for r in f["charts"]}
    spec_by_chart = {c["chart_id"]: c for c in a["charts"]}
    raw_total = sum(v["input_rows"] for v in acc.values())
    err_sem = {"IQR": "IQR", "SE": "SE", "SD": "SD", "CI95": "CI95", "MAD": "MAD", "none": "无"}
    fig_parts = [
        f"{c['chart_id']} n={by_chart[c['chart_id']]['n_valid']} "
        f"误差{err_sem.get(spec_by_chart[c['chart_id']]['error_bar_type'], spec_by_chart[c['chart_id']]['error_bar_type'])}"
        for c in cards
    ]
    inf_charts = [r for r in f["charts"] if r.get("p_adj") is not None]
    stat_txt = (
        "；".join(
            f"{r['chart_id']} {r['selected_primary_method']} Holm p_adj={r['p_adj']:.7g}"
            for r in inf_charts[:2]
        )
        if inf_charts
        else "描述性统计，无推断"
    )
    has_na = any(
        v.get("protected_from_na_missing")
        for t in inv["tables"]
        for v in t["variables"].values()
    )
    na_note = '，"Na" 按钠元素保护、未补零' if has_na else "，缺失按口径隔离、未补零"
    status_note = "partial（存在阻断项，见 result.json）" if issues else "候选就绪（最终门禁状态以 result.json 为准）"
    chart_paths = "、".join(c["path"] for c in cards[:4]) + (" 等" if len(cards) > 4 else "")
    brief_lines = [
        f"签发状态：{status_note}。清洗保留 {summary['kept']} 行（输入 {raw_total} 行）{na_note}。",
        "图件：" + "；".join(fig_parts) + "。",
        f"统计：{stat_txt}。最大几何误差 {a['max_element_err']:.3g}。",
        f"产物：viz_report.md、{chart_paths}、statistical_summary_table.csv、repro_viz.py。",
        "局限：观察性比较，关联不代表因果；样本量与缺失见报告第六节。",
    ]
    while len(brief_lines) > 1 and (
        len("\n".join(brief_lines)) > 2500 or brief_tokens("\n".join(brief_lines)) > 400
    ):
        brief_lines.pop()
    brief = "\n".join(brief_lines)
    require(not verify_viz_numbers(brief, f), "brief number drift")
    require(not overclaim_scan(brief), "brief overclaim")
    art["final_reply_brief.md"] = brief
    names = (
        list(art)
        + ["tool_trace.json", "env_requirements.json", "repro_viz.py"]
        + [c["path"] for c in cards]
    )
    base = dict(
        case_id=case.get("case_id"),
        summary=summary,
        sources=sources,
        charts=cards,
        statistics=stats,
        row_accounting=f["row_accounting"],
        artifacts=names,
        uncertainty=uncertainty,
        change_records=[f["row_accounting"]] + a["resolved_conflicts"],
        claims=claims,
    )
    extra = {**obj(payload.get("contract_values")), **obj(projection)}
    for k, v in extra.items():
        if k in ("conclusions", "interpretation", "findings", "captions", "analysis", "claims"):
            for text in authored(v):
                audit_prose(text, f)
    result = project(base, schema, extra)
    return result, art, schema, issues, uncertainty


def hashes(w):
    return {
        k: sha(w / k)
        for k in [
            "snapshot_manifest.json",
            "data_inventory.json",
            "rule_chunks.jsonl",
            "frozen_clean_and_viz_plan.json",
            "clean_and_viz_plan_lock.json",
            "freeze.json",
            "reviewed.json",
            "viz_audit.json",
            "rollback_verification.json",
            "reconciled_viz_metrics.json",
            "crosscheck.json",
        ]
    }


def main(a):
    w = a.work
    o = a.output
    m = load(w / "reconciled_viz_metrics.json")
    case = load(a.case)
    draft = readable(a.draft_report).read_text() if a.draft_report else ""
    projection = load(a.projection) if a.projection else {}
    result, art, schema, issues, u = assemble(
        w, case, m, draft, a.append_missing_claims, projection
    )
    for k, v in art.items():
        write(o / k, v)
    pending = downgrade(result, schema, ["pending audit"])
    write(o / "result.json", pending)
    candidate = dict(
        result=result,
        partial_sha256=sha(o / "result.json"),
        files={k: sha(o / k) for k in list(art) + ["env_requirements.json", "repro_viz.py"]},
        hashes=hashes(w),
        issues=issues,
        uncertainty=u,
        draft=draft,
        append=a.append_missing_claims,
        projection=projection,
    )
    write(w / "candidate.json", candidate)
    return dict(
        candidate_sha256=sha(w / "candidate.json"),
        schema_errors=validate_against_contract(result, schema)[:5],
    )


if __name__ == "__main__":
    p = parser()
    p.add_argument("--append-missing-claims", action="store_true")
    p.add_argument("--projection", type=absolute)
    cli("viz_compile", p, main)
