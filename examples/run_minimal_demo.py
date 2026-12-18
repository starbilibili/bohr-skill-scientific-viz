"""Synthetic data. All generated files stay in a temporary directory."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import *


def call(w, name, *args, code=0):
    cmd = [sys.executable, "-B", ROOT / "scripts" / (name + ".py"), "--work", w, *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if result.returncode != code:
        raise ValueError(name + " " + result.stdout[-850:] + result.stderr[-500:])
    return result.stdout


def demo(root, skip=False, stop=False):
    w = root / "work"
    o = root / "out"
    i = root / "input"
    shutil.copytree(ROOT / "examples/minimal_case", i)
    mode = ["--stdlib-only"] if skip else []
    case = ["--case", i / "case.json", "--output", o]
    call(w, "viz_data_inventory", "--input", i, *case, *mode)
    call(w, "inspect_viz_materials", "--list")
    batch = load(ROOT / "examples/minimal_case_replay.json")
    plan = w / "clean_and_viz_plan.json"
    write(plan, batch["plan"])
    call(w, "chart_spec_and_clean_planner", "--plan", plan)
    call(w, "assumption_and_stats_engine", *mode)
    overlay = batch["review_overlay"]
    for ref in overlay["updates"]:
        ref["anchor"] = next(
            x["anchor"]
            for x in trace_rows(w / "rule_chunks.jsonl")
            if ref["quote"] in x["text"] and not x["in_references"]
        )
    write(w / "review_overlay.json", overlay)
    call(
        w,
        "viz_code_and_integrity_auditor",
        "--output",
        o,
        "--review-overlay",
        w / "review_overlay.json",
        *mode,
    )
    call(w, "viz_code_and_integrity_auditor", "--rollback-verify")
    if stop:
        return w, o, i
    write(w / "viz_reconcile_payload.json", batch["reconcile_payload"])
    call(w, "viz_reconciler", "--payload", w / "viz_reconcile_payload.json")
    write(w / "draft.md", batch["draft"])
    call(w, "contract_compiler", *case, "--draft-report", w / "draft.md", "--append-missing-claims")
    call(w, "consistency_auditor", *case)
    return w, o, i


def run(skip):
    with tempfile.TemporaryDirectory() as tmp:
        w, o, i = demo(Path(tmp), skip)
        a = load(w / "viz_audit.json")
        r = load(o / "result.json")
        require(
            r["status"] == "complete" and load(w / "rollback_verification.json")["verified"],
            "incomplete",
        )
        return dict(
            fingerprint=a["fingerprint"],
            max_element_err=a["max_element_err"],
            elements=sum(x["elements"] for x in a["checks"]),
            summary=r["summary"],
            gates=sum(load(w / "gate_report.json")["gates"].values()),
            replay_mismatch=a["replay_mismatch"],
            crosscheck=load(w / "crosscheck.json"),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stdlib-only", action="store_true")
    p.add_argument("--keep-out")
    args = p.parse_args()
    if args.keep_out:
        dest = absolute(args.keep_out)
        with tempfile.TemporaryDirectory() as tmp:
            w, o, i = demo(Path(tmp), args.stdlib_only)
            r = load(o / "result.json")
            require(
                r["status"] == "complete"
                and load(w / "rollback_verification.json")["verified"],
                "incomplete",
            )
            mkdir(dest.parent)
            shutil.copytree(o, dest, dirs_exist_ok=True)
            gates = sum(load(w / "gate_report.json")["gates"].values())
            err = load(w / "viz_audit.json")["max_element_err"]
            print(
                f"status={r['status']} charts={r['summary']['charts']} "
                f"kept={r['summary']['kept']} gates={gates}/8 max_err={err:.3g}"
            )
            for name in [
                "charts/F1.svg",
                "charts/F2.svg",
                "charts/F3.svg",
                "viz_report.md",
                "statistical_summary_table.csv",
                "result.json",
                "repro_viz.py",
            ]:
                print(str(dest / name))
    else:
        print(dump(run(args.stdlib_only)))
