"""Offline package, format, numerical and end-to-end checks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from run_minimal_demo import *
from viz_reconciler import *
import py_compile


def github(root, strict):
    path = root / "GITHUB_URL.txt"
    if strict or path.exists():
        require(
            path.is_file()
            and re.fullmatch(
                r"https://github\.com/[A-Za-z0-9-]+/[\w.-]+(?:/tree/[\w./-]+)?/?",
                readable(path).read_text().splitlines()[0],
            ),
            "missing or malformed GitHub URL",
        )


def compliance(root, strict=False):
    items = list(root.rglob("*"))
    files = [x for x in items if x.is_file()]
    require(len(files) == 35 + int((root / "GITHUB_URL.txt").is_file()), "file count")
    github(root, strict)
    size = 0
    for p in items + [root]:
        require(
            not p.is_symlink() and p.name not in (".git", ".DS_Store", "__pycache__"),
            "unsafe entry",
        )
        require(
            stat.S_IMODE(p.stat().st_mode) == (0o755 if p.is_dir() else 0o644), "mode " + p.name
        )
        if p.is_dir():
            continue
        require(
            p.name in ("LICENSE", "GITHUB_URL.txt")
            or p.suffix in {".md", ".py", ".json", ".yaml", ".yml", ".csv", ".bib", ".txt", ".tex"},
            "extension",
        )
        b = p.read_bytes()
        s = b.decode("utf8")
        size += len(b)
        require(0 < len(b) <= 500000 and not b"\0" in b, "binary or size")
        require(
            not re.search(
                r"/(?:Users|home|personal)/|[A-Za-z]:\\(?:Users|Windows)\\|(?:ghp_|sk-)[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY",
                s,
            ),
            "sensitive string " + p.name,
        )
        if p.suffix in (".json", ".yaml"):
            json.loads(s)
        if p.suffix == ".py":
            with tempfile.TemporaryDirectory() as d:
                py_compile.compile(str(p), cfile=str(Path(d) / "compiled"), doraise=True)
    require(size <= 2000000, "total size")
    skill = (root / "SKILL.md").read_text()
    sub = (root / "SUBMISSION.md").read_text()
    # Conservative fallback calibrated against the bundled multilingual text.
    estimated_tokens = (
        len(re.findall(r"[\u3400-\u9fff]|[A-Za-z0-9]+|[^\s]", skill))
        + len(re.findall(r"[\u3400-\u9fff]", skill)) // 2
        + skill.count("\n")
    )
    require(estimated_tokens < 3000, "estimated token budget")
    require(
        175 <= len(skill.splitlines()) <= 195
        and skill.startswith("---\nname: research-data-visualization-audit\ndescription:")
        and len(skill.encode()) < 7800,
        "skill budget",
    )
    require(
        50 <= len(sub.splitlines()) <= 70
        and re.findall("(?m)^## (.*)", sub) == ["好任务", "好作品", "好效果"]
        and "本地合成验证，不代表官方测试集得分" in sub
        and "local_tests" not in sub
        and not re.search(r"(?m)^[0-9a-f]{64}[ \t]*$", sub),
        "submission",
    )
    return dict(files=len(files), bytes=size)


def formats(d):
    x = d / "test.xlsx"
    with zipfile.ZipFile(x, "w") as z:
        z.writestr(
            "xl/styles.xml",
            '<s><numFmt numFmtId="171" formatCode="[Red]-#,##0.00"/><cellXfs><xf numFmtId="171"/><xf numFmtId="14"/></cellXfs></s>',
        )
        z.writestr("xl/workbook.xml", '<r><workbookPr date1904="true"/></r>')
        z.writestr(
            "xl/worksheets/sheet1.xml",
            '<s><row><c><v>-45.2</v></c><c s="1" t="str"><v>40000</v></c><c s="1" t="e"><v>#N/A</v></c><c s="1"><v>2024</v></c><c s="1"><v>1</v></c><c t="s"><v/></c></row></s>',
        )
    require(next(xlsx(x))[1][0] == ["-45.2", "40000", "#N/A", "2024", "1904-01-02", ""], "xlsx")
    db = d / "a.sqlite"
    con = sqlite3.connect(db)
    con.executescript(
        "create table a(id integer primary key autoincrement,y text);insert into a(y) values('5'),('q');"
    )
    con.close()
    tables, _ = parse(db, dict(role="data_table", asset_id="A", issues=[]))
    require(len(tables) == 1 and "sqlite_text_numeric_mix:y" in tables[0]["faults"], "sqlite")
    stream = (
        base64.a85encode(b"BT /F1 12 Tf 12 20 Td (Readable measurements across all groups) Tj ET")
        + b"~>"
    )
    pdf = d / "large_scale_cohort.pdf"
    write(
        pdf,
        b"%PDF-1.4\n1 0 obj << /Type /Page /Contents 2 0 R >> endobj\n2 0 obj << /Filter /ASCII85Decode /Length 3 0 R >> stream\n"
        + stream
        + b"\nendstream\nendobj\n3 0 obj "
        + str(len(stream)).encode()
        + b" endobj\n%%EOF\n"
        + b" " * 1000,
    )
    require("Readable" in dump(extract_pdf(pdf, True)["pages"]), "pdf")
    write(d / "unreadable", "a")
    os.chmod(d / "unreadable", 0)
    require((d / "unreadable", "unreadable") in list(walk(d, [])), "permissions")
    os.chmod(d / "unreadable", 0o644)
    return pdf


def probes():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        pdf = formats(d)
        from unittest.mock import patch

        encrypted = d / "policy.pdf"
        write(encrypted, b"%PDF-1.6\ntrailer << /Encrypt 9 0 R >>\n%%EOF")
        with patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 0, b"realistic readable paragraph with isolated (cid:12) glyph"
            ),
        ):
            fallback = extract_pdf(encrypted)
        require(
            len(fallback["attempts"]) == 5 and "partial_glyph_loss" in fallback["issues"],
            "fallback",
        )
        require(role(pdf, []) == "viz_protocol_or_workorder", "document role")
        inv = dict(
            tables=[
                profile(
                    "A",
                    "test",
                    [["stage", "v", "element"], ["Stage III", "-3", "Na"], ["Stage I", "2", "Na"]],
                    {},
                )
            ]
        )
        t = inv["tables"][0]
        t["table_id"] = "T01"
        require(
            t["variables"]["element"]["protected_from_na_missing"]
            and t["variables"]["stage"]["ordinal_levels"] == ["Stage I", "Stage III"],
            "Na/ordinal",
        )
        c = load(ROOT / "examples/minimal_case_replay.json")["plan"]["charts"][0]
        c.update(y="v", scale="log10")
        try:
            validate(dict(charts=[c]), inv, d)
        except ValueError as exc:
            require("log" in str(exc), "wrong log guard")
        else:
            raise ValueError("log")
        c.update(scale="linear", filter={"stage": "unknown"})
        plan = validate(dict(charts=[c]), inv, d)
        result = compute(inv, plan)[0]["stats_frozen.json"]["charts"][0]
        require("empty_after_filter" in result["diagnostic_warnings"], "empty")
        path = d / "a.svg"
        write(path, render(plan["charts"][0], result)[0].replace("empty_after_filter", "fake"))
        try:
            audit(path, plan["charts"][0], result)
        except ValueError:
            pass
        else:
            raise ValueError("tamper")
        require(sm.kruskal([[1] * 3] * 3)["p_raw"] == 1, "ties")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--strict-github", action="store_true")
    p.add_argument("--stdlib-only", action="store_true")
    a = p.parse_args()
    result = compliance(ROOT, a.strict_github)
    probes()
    r = run(a.stdlib_only)
    if not a.stdlib_only:
        require(r["fingerprint"] == run(True)["fingerprint"], "dual mode drift")
    print(dump(dict(**result, **r)))


if __name__ == "__main__":
    main()
