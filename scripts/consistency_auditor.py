from contract_compiler import *


def brief_tokens(text):
    # Offline estimate: split long Latin words, digit runs and punctuation.
    parts = re.findall(r"[a-zA-Z]{1,4}|[0-9]{1,3}|[^\s]|\n", text)
    return len(parts) + (sum("\u3400" <= p <= "\u9fff" for p in parts) + 1) // 2


def main(a):
    w = a.work
    o = a.output
    inv = inventory(w)
    case = load(a.case)
    schema, _ = contract(case)
    candidate = load(w / "candidate.json")
    result = candidate["result"]
    previous = load(w / "gate_report.json") if (w / "gate_report.json").is_file() else {}
    errors = []
    gates = {}

    def gate(n, check):
        try:
            check()
            gates[str(n)] = True
        except Exception as e:
            errors.append("Gate " + str(n) + " " + (str(e) or type(e).__name__)[:250])
            gates[str(n)] = False

    def files(keys):
        for k in keys:
            require(sha(safe_boundary(o, k)) == candidate["files"][k], "modified " + k)

    def one():
        require(
            hashes(w) == candidate["hashes"] and sha(a.case) == inv["case_sha256"], "stage drift"
        )
        require(rollback(w, inv) == load(w / "rollback_verification.json"), "rollback")
        require(
            sha(o / "result.json")
            in [
                candidate["partial_sha256"],
                previous.get("downgrade_sha256"),
                digest((dump(result) + "\n").encode()),
            ],
            "result drift",
        )

    def two():
        p = locked(w)
        require(validate(p, inv, w) == p, "plan drift")
        require(not candidate["issues"], str(candidate["issues"][:3]))

    def three():
        bad = validate_against_contract(result, schema)
        require(not bad, str(bad[:4]))
        require(
            inv["case_id"] == case.get("case_id") == result.get("case_id", inv["case_id"]),
            "case_id",
        )

    def four():
        m = load(w / "reconciled_viz_metrics.json")
        require(m == reconcile(w, m["payload"]), "reconciliation")
        expected, art, *_ = assemble(
            w, case, m, candidate["draft"], candidate["append"], candidate["projection"]
        )
        require(expected == result, "projection drift")
        files(set(art) - {"viz_report.md", "final_reply_brief.md"})

    def five():
        files(
            [
                "chart_selection_and_audit.csv",
                "statistical_summary_table.csv",
                "repro_viz.py",
                "env_requirements.json",
            ]
        )
        va = load(w / "viz_audit.json")
        require(
            readable(o / "repro_viz.py").read_text()
            == repro(w, locked(w), va["charts"], va["fingerprint"]),
            "script drift",
        )
        rerun(o / "repro_viz.py", va["fingerprint"])

    def six():
        files(["viz_report.md"])
        report = readable(o / "viz_report.md").read_text()
        for c in load(w / "reconciled_viz_metrics.json")["claims"]:
            require(
                any("[" + c["id"] + "]" in l and c["text"] in l for l in report.splitlines()),
                "missing claim",
            )

    def seven():
        exported = load(o / "tool_trace.json")
        logged = TraceLogger(w).rows()
        require(exported == logged[: len(exported)], "trace prefix")
        require(
            set(
                "viz_inventory viz_plan viz_stats viz_render viz_rollback_verify viz_reconcile viz_compile".split()
            )
            <= {r["tool"] for r in exported},
            "trace incomplete",
        )
        for row in logged:
            cmd = row["replay_cmd"]
            require(
                '"$S"' in cmd
                and '"$W"' in cmd
                and not any(str(root) in cmd for root in [ROOT, o, w, inv["input"]]),
                "trace exposure",
            )

    def eight():
        text = readable(o / "final_reply_brief.md").read_text().strip()
        require(
            candidate["uncertainty"] and text and len(text) <= 2500 and brief_tokens(text) <= 400,
            "brief or uncertainty",
        )
        files(["final_reply_brief.md"])

    for j, fn in enumerate([one, two, three, four, five, six, seven, eight], 1):
        gate(j, fn)
    write(o / "result.json", downgrade(result, schema, errors) if errors else result)
    report = dict(
        gates=gates,
        blocking_issues=errors,
        status="partial" if errors else "complete",
        downgrade_sha256=sha(o / "result.json") if errors else None,
    )
    write(w / "gate_report.json", report)
    write(o / "gate_report.json", report)
    return report


if __name__ == "__main__":
    cli("viz_gates", parser(), main)
