from common import *
from viz_data_inventory import build_plan_skeleton


def main(a):
    inv = inventory(a.work)
    if a.plan_skeleton:
        skeleton = build_plan_skeleton(inv)
        write(a.plan_skeleton, skeleton)
        print(
            dump(
                dict(
                    plan_skeleton=str(a.plan_skeleton),
                    charts=len(skeleton["charts"]),
                    columns=len(skeleton["column_mappings"]),
                    tables=sorted(skeleton["dedup_policy"]),
                )
            )[:1500]
        )
        return
    ts = inv["tables"]
    if a.table:
        t = next(t for t in ts if t["table_id"] == a.table)
        data = [t["variables"]]
        if a.rows:
            start, end = map(int, a.rows.split(":"))
            cols = a.cols.split(",") if a.cols else t["columns"]
            data = [{k: r[k] for k in cols} for r in t["rows"][start:end]]
    elif a.faults:
        data = inv["blocking_issues"] + inv["advisory_issues"] + [t["faults"] for t in ts]
    elif a.dict or a.protocol or a.search:
        ids = {
            x["asset_id"]
            for x in inv["assets"]
            if not (a.dict or a.protocol)
            or x["role"] == ("data_dictionary" if a.dict else "viz_protocol_or_workorder")
        }
        data = [x for x in trace_rows(a.work / "rule_chunks.jsonl") if x["asset_id"] in ids]
    else:
        data = [{k: t[k] for k in ("table_id", "name", "asset_id", "columns")} for t in ts] + inv[
            "assets"
        ]
    if a.search:
        data = [
            x
            for x in data
            if re.search(a.search if a.regex else re.escape(a.search), dump(x), re.I)
        ]
    off = max(0, a.offset)
    print(
        "\n".join(map(dump, data[off : off + max(0, min(a.limit, 50))]))[
            : max(0, min(a.max_chars, 6000) - 1)
        ]
    )


if __name__ == "__main__":
    p = parser()
    for k in ["list", "dict", "faults", "protocol", "regex"]:
        p.add_argument("--" + k, action="store_true")
    for k in ["table", "rows", "cols", "search"]:
        p.add_argument("--" + k)
    for k, d in [("offset", 0), ("limit", 20), ("max-chars", 6000)]:
        p.add_argument("--" + k, type=int, default=d)
    p.add_argument("--plan-skeleton", type=absolute)
    cli("viz_materials_inspect", p, main)
