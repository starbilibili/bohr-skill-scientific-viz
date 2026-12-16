from viz_reconciler import *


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
    for cid in re.findall(r"\[(C\d+)\]", draft):
        require(cid in known, "unknown claim")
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
    report = ["# Scientific visualization audit", "## 1. Sources"] + [
        t["asset_id"] + " " + t["relpath"] + " " + str(t["sha256"]) for t in sources
    ]
    report += [
        "## 2. Cleaning",
        dump(f["row_accounting"]),
        "See row_changes.jsonl for original fields and exclusion flags.",
        "## 3. Assumptions",
        dump(load(w / "assumptions.json")),
        readable(w / "verified_viz_snippet.md").read_text(),
        "## 4. Figures",
    ]
    for c in cards:
        report += [
            "![" + c["chart_id"] + "](" + c["path"] + ")",
            c["caption"],
            c["interpretation"],
            c["rationale"] + ". Rejected " + dump(c["rejected_charts"]),
            f"Source {c['table_id']}, maximum geometry error {c['max_element_err']:.3g}.",
        ]
    report += [
        "## 5. Interpretation",
        draft,
        "## 6. Limits and replay",
        dump(uncertainty),
        "Run python3 -B repro_viz.py new_directory in a private environment. Core "
        + m["fingerprint"],
    ]
    art["viz_report.md"] = "\n\n".join(report) + "\n"
    brief = f"已核对 {len(cards)} 张图，清洗保留 {summary['kept']} 行。详见 viz_report.md、charts/ 和 statistical_summary_table.csv。用 python3 -B repro_viz.py new_directory 复算。签发状态见 result.json，限制见报告第六节。"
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
