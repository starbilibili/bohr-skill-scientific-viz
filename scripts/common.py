"""Shared file boundaries, evidence matching and portable readers."""

import argparse, base64, csv, datetime, hashlib, io, json, math, os, re, shlex
import shutil, stat, subprocess, sys, tempfile, unicodedata, zipfile, zlib
import xml.etree.ElementTree as ET
from collections import defaultdict, Counter
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]


def as_dict(v):
    return v if isinstance(v, dict) else {}


def as_list(v):
    return v if isinstance(v, list) else []


def as_str(v):
    return v if isinstance(v, str) else ""


def dump(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(v):
    return hashlib.sha256(v if isinstance(v, bytes) else dump(v).encode()).hexdigest()


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# Each CLI process handles one batch. Keep the resolved roots for subsequent
# reads and writes, including paths reconstructed from the inventory.
_batch_roots = set()


def absolute(p):
    raw = Path(p).absolute()
    require(not raw.is_symlink(), "symlink boundary " + str(raw))
    require(".." not in raw.parts, "unsafe parent")
    if _batch_roots:
        for parent in raw.parents:
            if parent in _batch_roots:
                require(not parent.is_symlink(), "symlink boundary " + str(parent))
                break
            if parent.is_symlink():
                # Resolve only the prefix preceding this link. An ancestor
                # outside the batch (e.g. the system temp alias) is allowed.
                base = parent.parent.resolve()
                require(
                    not any(base.is_relative_to(root) for root in _batch_roots),
                    "symlink boundary " + str(parent),
                )
    return raw.resolve()


def safe(rel):
    require(
        isinstance(rel, str)
        and rel
        and not re.search(r"(^/|\\|^[A-Za-z]:|[\x00])", rel)
        and all(t not in (".", "..", "") for t in rel.split("/")),
        "unsafe path " + str(rel),
    )
    return rel


def readable(p):
    p = absolute(p)
    m = p.stat().st_mode
    require(stat.S_ISREG(m) and m & 0o444, "file_unreadable " + str(p))
    return p


def sha(p):
    h = hashlib.sha256()
    with readable(p).open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load(p):
    return json.loads(decode(readable(p).read_bytes())[0])


def trace_rows(p):
    return [json.loads(l) for l in readable(p).read_text().splitlines() if l]


def chmod(p, m):
    try:
        os.chmod(p, m)
    except OSError:
        pass


def mkdir(p):
    p = absolute(p)
    if not p.exists():
        mkdir(p.parent)
        p.mkdir(exist_ok=True)
        chmod(p, 0o755)
    return p


@contextmanager
def atomic(p):
    p = absolute(p)
    require(not p.is_relative_to("/input"), "read-only input")
    mkdir(p.parent)
    fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
    os.close(fd)
    try:
        yield Path(tmp)
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


def write(p, v):
    with atomic(p) as t:
        if isinstance(v, bytes):
            t.write_bytes(v)
        else:
            t.write_text(v if isinstance(v, str) else dump(v) + "\n", "utf8")


def write_lines(p, rows):
    write(p, "".join(dump(x) + "\n" for x in rows))


def replay_command(w):
    """Use the SKILL.md shell variables for the package and batch directories."""
    inv = load(w / "data_inventory.json")
    roots = [(Path(inv[k]), name) for k, name in (("input", "I"), ("work", "W"), ("output", "O"))]
    roots.append((ROOT, "S"))

    path_flags = {
        "--input",
        "--output",
        "--work",
        "--case",
        "--task",
        "--plan",
        "--payload",
        "--draft-report",
        "--projection",
        "--review-overlay",
    }

    def argument(previous, arg):
        flag, sep, value = arg.partition("=")
        if not sep or flag not in path_flags:
            flag, sep, value = "", "", arg
        if value.startswith("/") or (
            (flag or previous) in path_flags and not value.strip().startswith("{")
        ):
            path = Path(value).resolve()
            for root, name in roots:
                if path.is_relative_to(root):
                    rel = path.relative_to(root)
                    suffix = "/" + shlex.quote(str(rel)) if rel.parts else ""
                    return flag + sep + '"$' + name + '"' + suffix
            canonical = {
                "--draft-report": "draft.md",
                "--plan": "clean_and_viz_plan.json",
                "--payload": "viz_reconcile_payload.json",
                "--projection": "projection.json",
            }
            if (flag or previous) in canonical:
                return flag + sep + '"$W"/' + canonical[flag or previous]
            return shlex.quote("<external-path>")
        for root, name in roots:
            if str(root) in arg:
                return ('"$' + name + '"').join(shlex.quote(s) for s in arg.split(str(root)))
        return shlex.quote(arg)

    script = '"$S"/scripts/' + shlex.quote(Path(sys.argv[0]).name)
    args = [argument(prev, arg) for prev, arg in zip(sys.argv, sys.argv[1:])]
    return " ".join(["python3", "-B", script, *args])


def separate(*paths):
    for a in paths:
        for b in paths:
            if a is not b:
                require(not a.is_relative_to(b), "overlapping roots")
    require(len(set(paths)) == len(paths), "duplicate root")


def normalize(s, join=False):
    s = (
        unicodedata.normalize("NFKC", s)
        .translate(str.maketrans("–—−‐‑“”’‘", '-----""' + "''"))
        .replace("\xad", "")
    )
    s = re.sub(r"(?<=\w)-[ \t]*\r?\n\s*(?=\w)", "\ue000", s)
    return " ".join(s.replace("\ue000", "" if join else "-").split()).casefold()


def quote_in_text(quote, text):
    if not as_str(quote):
        return False
    for join in (True, False):
        bits = [b.strip() for b in re.split(r"\.{3,}|…", normalize(quote, join)) if b.strip()]
        pos = 0
        body = normalize(text, join)
        for b in bits:
            m = re.search(
                (r"(?<!\d)" if b[0].isdigit() else "")
                + re.escape(b)
                + (r"(?!\d)" if b[-1].isdigit() else ""),
                body[pos:],
            )
            i = m.start() + pos if m else -1
            if i < 0:
                break
            pos = i + len(b)
        else:
            if bits:
                return True
    return False


def compact(anchors, max_n=12):
    if isinstance(anchors, str):
        anchors = re.split(r"[,|;，、\s]+", anchors.strip(" ,|;，、"))
    a = [str(x).strip(" ,|[]–-") for x in (anchors or []) if str(x).strip(" ,|[]–-")]
    return ", ".join(a[:max_n]) + (f" …(+{len(a) - max_n})" if len(a) > max_n else "")


compact_anchors = compact


def decode(b):
    for e in (
        ["utf-8-sig"]
        + (["utf-16"] if b.startswith((b"\xff\xfe", b"\xfe\xff")) else [])
        + ["gb18030", "cp1252"]
    ):
        try:
            return b.decode(e), e
        except UnicodeError:
            pass
    return b.decode("cp1252", "replace"), "cp1252-lossy"


def pdfstr(b):
    if not isinstance(b, bytes):
        return str(b or "")
    if b.startswith((b"\xfe\xff", b"\xff\xfe")):
        return b.decode("utf-16", "replace")
    try:
        return b.decode()
    except UnicodeError:
        return b.decode("cp1252", "replace")


LEX = re.compile(rb"%[^\r\n]*|<<|>>|<[a-fA-F0-9\s]*>|\[|\]|\(|/?[^\s<>\[\]()%/]+")
REF = re.compile(rb"(\d+)\s+\d+\s+R\b")


def pdf_tokens(data):
    i = 0
    while True:
        m = LEX.search(data, i)
        if not m:
            return
        t, i = m[0], m.end()
        if t.startswith(b"%"):
            continue
        if t == b"(":
            depth, buf = 1, bytearray()
            while i < len(data) and depth:
                c = data[i : i + 1]
                i += 1
                if c == b"\\":
                    octal = re.match(rb"[0-7]{1,3}", data[i : i + 3])
                    if octal:
                        buf.append(int(octal[0], 8) % 256)
                        i += len(octal[0])
                        continue
                    c = data[i : i + 1]
                    i += 1
                    if c in (b"\r", b"\n"):
                        i += int(c == b"\r" and data[i : i + 1] == b"\n")
                        continue
                    c = {
                        b"n": b"\n",
                        b"r": b"\r",
                        b"t": b"\t",
                        b"b": b"\b",
                        b"f": b"\f",
                    }.get(c, c)
                else:
                    depth += (c == b"(") - (c == b")")
                if depth:
                    buf.extend(c)
            yield bytes(buf)
        elif t.startswith(b"<") and t != b"<<":
            h = b"".join(t[1:-1].split())
            yield bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
        elif re.fullmatch(rb"[+-]?(?:\d+\.?\d*|\.\d+)", t):
            ref = REF.match(data, m.start())
            if ref:
                yield (int(t),)
                i = ref.end()
            else:
                yield float(t) if b"." in t else int(t)
        else:
            yield t.decode("latin1")


def values(stream):
    for t in stream:
        if t in ("]", ">>"):
            return
        if t in ("[", "<<"):
            a = list(values(stream))
            yield a if t == "[" else dict(zip(a[::2], a[1::2]))
        else:
            yield t


def pdf_lines(stream, maps):
    x = y = ox = oy = leading = 0
    sx = sy = 1
    size, font, stack, spans = 12, "", [], []
    ctm = (1, 0, 0, 1, 0, 0)
    saved = []

    def point(x, y):
        a, b, c, d, e, f = ctm
        return a * x + c * y + e, b * x + d * y + f

    for op in values(pdf_tokens(stream)):
        if not isinstance(op, str) or op.startswith("/"):
            stack.append(op)
            continue
        args, stack = stack, []
        if op == "q":
            saved.append(ctm)
        elif op == "Q" and saved:
            ctm = saved.pop()
        elif op == "cm" and len(args) >= 6:
            a, b, c, d, e, f = args[-6:]
            A, B, C, D, _, _ = ctm
            ctm = (
                a * A + b * C,
                a * B + b * D,
                c * A + d * C,
                c * B + d * D,
                *point(e, f),
            )
        elif op == "BT":
            x = y = ox = oy = 0
            sx = sy = 1
        elif op == "Tf":
            font, size = args[-2:]
        elif op == "Tm":
            sx, sy = args[-6], args[-3]
            x, y = ox, oy = args[-2:]
        elif op in ("Td", "TD"):
            if op == "TD":
                leading = -args[-1]
            x = ox = ox + sx * args[-2]
            y = oy = oy + sy * args[-1]
        elif op == "TL":
            leading = args[-1]
        elif op in ("T*", "'", '"', "Tj", "TJ"):
            if op in ("T*", "'", '"'):
                x = ox
                y = oy = oy - sy * leading
            if op == "T*":
                continue
            cmap = maps.get(font, {})

            def decode(raw):
                if not cmap:
                    return pdfstr(raw)
                n = len(next(iter(cmap)))
                return "".join(cmap.get(raw[i : i + n], "�") for i in range(0, len(raw), n))

            s = "".join(
                decode(v) if isinstance(v, bytes) else (" " if v < -120 else "")
                for v in (args[-1] if op == "TJ" else [args[-1]])
            )
            width = sx * size * sum(1 if ord(c) > 255 else 0.5 for c in s)
            X, Y = point(x, y)
            if s.strip():
                spans.append((X, Y, s, abs(point(x + width, y)[0] - X), abs(sy * size * ctm[3])))
            x += width
    return spans


def ordered(spans, width):
    rows = sorted(spans, key=lambda s: (-round(s[1], 1), s[0]))
    left = [s for s in rows if s[0] < width * 0.45 and s[0] + s[3] <= width * 0.54]
    right = [s for s in rows if s[0] >= width * 0.48]
    if min(len(left), len(right)) >= 2 and max(
        min(s[1] for s in col) for col in (left, right)
    ) <= min(max(s[1] for s in col) for col in (left, right)):
        top = max(s[1] for s in right)
        return (
            [s for s in rows if s[1] > top]
            + [s for s in left if s[1] <= top]
            + [s for s in right]
            + [s for s in rows if s not in left + right and s[1] <= top]
        ), True
    return rows, False


def cmap_for(data):
    out = {}
    for kind, block in re.findall(rb"beginbf(char|range)(.*?)endbf\1", data, re.S):
        entries = values(pdf_tokens(block))
        for first in entries:
            last = first if kind == b"char" else next(entries)
            dest = next(entries)
            start = int.from_bytes(first, "big")
            count = min(65536, int.from_bytes(last, "big") - start + 1)
            for j in range(count):
                key = (start + j).to_bytes(len(first), "big")
                if isinstance(dest, list):
                    value = dest[j]
                else:
                    value = (int.from_bytes(dest, "big") + j).to_bytes(len(dest), "big")
                out[key] = value.decode("utf-16-be", "replace")
    return out


def parse_pdf(data, path, stdlib):
    if b"%PDF-" not in data[:1024] or b"%%EOF" not in data[-2048:]:
        raise ValueError("truncated_pdf")
    objects, streams, issues = {}, {}, []

    def resolve(obj):
        return objects.get(obj[0]) if isinstance(obj, tuple) else obj

    def dictionary(ref):
        obj = resolve(ref)
        return obj if isinstance(obj, dict) else {}

    def numbers(ref):
        seq = resolve(ref)
        if not isinstance(seq, list):
            return []
        try:
            vals = [float(resolve(v)) for v in seq]
            return (
                [int(v) if v.is_integer() else v for v in vals]
                if all(map(math.isfinite, vals))
                else []
            )
        except (TypeError, ValueError, OverflowError):
            return []

    # Pass one resolves length references even when objects follow streams.
    for number, length in re.findall(rb"(\d+)\s+\d+\s+obj\s+(\d+)\s+endobj", data):
        objects[int(number)] = int(length)
    key = None
    for m in re.finditer(rb"(?s)(\d+)\s+\d+\s+obj\b(.*?)endobj", data):
        num = int(m[1])
        parts = re.split(rb"\bstream\r?\n|\bstream\r", m[2], 1)
        obj = next(values(pdf_tokens(parts[0])), None)
        objects[num] = obj
        if len(parts) > 1:
            raw = parts[1].rsplit(b"endstream", 1)[0]
            length = resolve(dictionary(obj).get("/Length"))
            if isinstance(length, int) and length > 0:
                raw = parts[1][:length]
            else:
                raw = raw.rstrip(b"\r\n")
            filters = obj.get("/Filter") or [] if isinstance(obj, dict) else []
            if isinstance(filters, str):
                filters = [filters]
            if isinstance(obj, dict) and obj.get("/Subtype") == "/Image":
                continue
            try:
                for filt in filters:
                    if filt in ("/ASCII85Decode", "/A85"):
                        raw = raw.strip()
                        if raw.endswith(b"~>") and not raw.startswith(b"<~"):
                            raw = b"<~" + raw
                        raw = base64.a85decode(raw, adobe=True)
                    elif filt in ("/ASCIIHexDecode", "/AHx"):
                        h = b"".join(raw.strip().rstrip(b">").split())
                        raw = bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
                    elif filt in ("/FlateDecode", "/Fl"):
                        raw = zlib.decompress(raw)
                    else:
                        raise ValueError("unsupported PDF filter")
            except (ValueError, zlib.error):
                issues.append("stream_decode_error")
                continue
            streams[num] = raw
            if isinstance(obj, dict) and obj.get("/Type") == "/ObjStm":
                try:
                    first = int(obj["/First"])
                    idx = list(map(int, raw[:first].split()))
                    if not 0 < first < len(raw) or not idx or len(idx) % 2:
                        raise ValueError("invalid index")
                    for k, off in zip(idx[::2], idx[1::2]):
                        if not 0 <= off < len(raw) - first:
                            raise ValueError("invalid offset")
                        objects[k] = next(values(pdf_tokens(raw[first + off :])))
                except (
                    KeyError,
                    ValueError,
                    TypeError,
                    OverflowError,
                    StopIteration,
                    RecursionError,
                ):
                    issues.append("invalid_object_stream")
    meta, marks, pages, columns = {}, [], [], []
    tree, seen = [], set()

    def descend(node, inherited):
        d = resolve(node)
        if not isinstance(d, dict) or id(d) in seen:
            return
        seen.add(id(d))
        params = {
            **inherited,
            **{k: d[k] for k in ["/MediaBox", "/Resources", "/Rotate"] if k in d},
        }
        if d.get("/Type") == "/Page":
            tree.append({**params, **d})
        for child in resolve(d.get("/Kids")) or []:
            descend(child, params)

    for d in objects.values():
        if isinstance(d, dict) and d.get("/Type") == "/Catalog":
            descend(d.get("/Pages"), {})
    if not tree:
        tree = [d for d in objects.values() if isinstance(d, dict) and d.get("/Type") == "/Page"]
        issues.append("page_order_unverified")
    if not tree:
        raise ValueError("no_page_tree")
    has_content = False
    for p, d in enumerate(tree, 1):
        media = numbers(d.get("/MediaBox"))
        if len(media) != 4:
            media = [0, 0, 612, 792]
        contents = d.get("/Contents")
        refs = resolve(contents) if isinstance(resolve(contents), list) else [contents]
        spans, maps = [], {}
        resources = dictionary(d.get("/Resources"))
        for name, ref in dictionary(resources.get("/Font")).items():
            font = dictionary(ref)
            to = font.get("/ToUnicode")
            if isinstance(to, tuple):
                try:
                    maps[name] = cmap_for(streams[to[0]])
                except Exception:
                    issues.append("unsupported_cmap")
            elif font.get("/Subtype") == "/Type0":
                issues.append("missing_cmap")
        for ref in refs:
            if isinstance(ref, tuple):
                try:
                    has_content |= bool(streams[ref[0]].strip())
                    spans.extend(pdf_lines(streams[ref[0]], maps))
                except Exception:
                    issues.append("unsupported_page_stream")
        rows, two = ordered(spans, media[2] - media[0])
        if two:
            columns.append(p)
        pages.append("\n".join(s[2] for s in rows))
        for ref in resolve(d.get("/Annots")) or []:
            if dictionary(ref).get("/Subtype") in ("/Link", "/Popup", "/Widget") and not dictionary(
                ref
            ).get("/Contents"):
                continue
            rect = numbers(dictionary(ref).get("/Rect"))
            if len(rect) == 4:
                x, y, u, v = rect
                marks.append({"rect": [min(x, u), min(y, v), max(x, u), max(y, v)]})
    backend = "stdlib"
    return dict(
        text="\f".join(pages),
        annotations=marks,
        metadata=meta,
        issues=sorted(set(issues)),
        two_column_pages=columns,
        backend=backend,
        empty_pages=[i for i, s in enumerate(pages, 1) if not s.strip()],
    )


PDF_BACKENDS = {
    "fitz": """import fitz
doc=fitz.open(p)
if doc.needs_pass and not doc.authenticate(''): raise ValueError('locked')
pages=[x.get_text('text') for x in doc]""",
    "pdftotext": None,
    "pypdf": """from pypdf import PdfReader
doc=PdfReader(p)
if doc.is_encrypted and not doc.decrypt(''): raise ValueError('locked')
pages=[x.extract_text() or '' for x in doc.pages]""",
    "pdfminer": "from pdfminer.high_level import extract_text\npages=extract_text(p).split('\\f')",
    "pdfplumber": "import pdfplumber\npages=[x.extract_text() or '' for x in pdfplumber.open(p,password='').pages]",
}


BAD_GLYPH = re.compile(r"�|\(cid:\d+\)")
UNSAFE_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f]")
MIN_READABLE = 20


def clean(s):
    return any(c.isalnum() for c in s) and not (BAD_GLYPH.search(s) or UNSAFE_CONTROL.search(s))


def extract_pdf(path, stdlib_only=False):
    path = Path(path).resolve()
    raw = path.read_bytes()
    locked = bool(ENCRYPT_RE.search(pdf_trailer(raw)))
    images = len(re.findall(rb"/Subtype\s*/Image\b", raw))
    issues = []
    attempts = []
    text = ""
    engine = "none"
    base = {}
    best_fallback = None

    def consider(out, name):
        nonlocal text, engine, best_fallback
        if name == "stdlib" and best_fallback and "missing_cmap" in base["issues"]:
            return False
        if clean(out):
            text, engine = out, name
            return True
        readable, lost = BAD_GLYPH.subn("", out)
        count = sum(c.isalnum() for c in readable)
        if count >= MIN_READABLE and lost * 10 < count + lost:
            score = (count, -lost)
            if best_fallback is None or score > best_fallback[0]:
                best_fallback = score, name, UNSAFE_CONTROL.sub("", out)
        return False

    if b"%%EOF" not in raw[-2048:] or b"%PDF-" not in raw[:1024]:
        issues.append("truncated_pdf")
    else:
        if not stdlib_only:
            for name, script in PDF_BACKENDS.items():
                cmd = ["pdftotext", "-enc", "UTF-8", str(path), "-"]
                if script:
                    cmd = [
                        sys.executable,
                        "-B",
                        "-c",
                        "import sys\np=sys.argv[1]\n"
                        + script
                        + "\nsys.stdout.buffer.write('\\f'.join(pages).encode())",
                        str(path),
                    ]
                attempts.append(name)
                try:
                    out = subprocess.run(
                        cmd, capture_output=True, check=True, timeout=30
                    ).stdout.decode("utf8", errors="replace")
                    if consider(out, name):
                        break
                except (subprocess.SubprocessError, OSError):
                    pass
        try:
            if locked:
                raise ValueError("encrypted_external_only")
            base = parse_pdf(raw, path, True)
            if not text:
                issues.extend(base["issues"])
            if not text:
                attempts.append("stdlib")
                consider(base["text"], "stdlib")
        except Exception as exc:
            if not text and not best_fallback:
                issues.append("stdlib:" + str(exc)[:120])
    status = "ok"
    if not text and best_fallback:
        _, engine, text = best_fallback
        issues.append("partial_glyph_loss")
    elif not text and (locked or "truncated_pdf" in issues or not images):
        status = "corrupt_or_encrypted"
    elif images and sum(c.isalnum() for c in text) < min(MIN_READABLE, max(8, images * 3)):
        status = "unextractable_scan_layer"
    # Stream exporters terminate pages. Page-list backends only join them.
    if engine in ("pdftotext", "pdfminer"):
        text = text.rstrip("\r\n \t")
        n = text.count("\f") + 1
        real_blank = n in (base.get("empty_pages") or []) and n == base["text"].count("\f") + 1
        if not real_blank:
            text = text.removesuffix("\f")
    pages = (
        [(i, p.splitlines()) for i, p in enumerate(text.split("\f"), 1)] if status == "ok" else []
    )
    meta = base.get("metadata") or {}
    if status == "ok" and any(not any(s.strip() for s in ls) for _, ls in pages):
        issues.append("empty_pdf_page")
    return dict(
        pages=pages,
        metadata=meta,
        status=status,
        extractor=engine,
        issues=issues,
        encrypted=locked,
        attempts=attempts,
        two_column_pages=base.get("two_column_pages") or [],
        annotations=base.get("annotations") or [],
    )


WRAPS = (
    "schema",
    "json_schema",
    "output_schema",
    "result_schema",
    "result_json",
    "response_schema",
    "result_json_schema",
)
TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "integer": int,
    "number": (int, float),
    "null": type(None),
}
KEYS = set(
    "type properties required enum const nullable anyOf oneOf allOf items additionalProperties $schema $defs definitions $ref pattern minimum maximum minItems maxItems minLength maxLength title default description examples format".split()
)


def contract(case):
    v = case.get("output_contract")
    notes = []
    for _ in range(16):
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                break
        if isinstance(v, bool):
            if v:
                return {}, notes
            notes.append("text_spec: output_contract false forbids any result")
            return False, notes
        if not isinstance(v, dict) or not v:
            break
        inner = None
        for k in WRAPS:
            x = v.get(k)
            if isinstance(x, str) and x.lstrip().startswith("{"):
                try:
                    x = json.loads(x)
                except ValueError:
                    continue
            if isinstance(x, bool):
                inner = x
                break
            if isinstance(x, dict) and set(x) & (
                (KEYS - {"title", "description", "default", "examples", "format"}) | set(WRAPS)
            ):
                inner = x
                break
        if inner is not None:
            if isinstance(inner, bool):
                v = inner
                continue
            outer = v
            v = {**{k: v[k] for k in ("$defs", "definitions") if k in v}, **inner}
            for k in ("$defs", "definitions"):
                if k in inner:
                    v[k] = {**as_dict(outer.get(k)), **as_dict(inner[k])}
            continue
        if set(v) == {"result_json"} and v["result_json"] == "result.json":
            break
        if (
            "additionalProperties" in v
            or "required" in v
            or "properties" in v
            or "$ref" in v
            or v.get("type") == "object"
            or "anyOf" in v
            or "oneOf" in v
            or "allOf" in v
        ):
            if "text_spec" in v:
                notes.append("text_spec: review original instructions")
            return v, notes
        props = {k: {"type": t} for k, t in v.items() if isinstance(t, str) and t in TYPES}
        if props:
            return (
                dict(type="object", properties=props, required=as_list(v.get("required"))),
                notes,
            )
        break
    if v:
        notes.append("text_spec: review original instructions")
    return load(ROOT / "schemas/result_fallback.schema.json"), notes


def deref(s, root):
    seen = set()
    while isinstance(s, dict) and "$ref" in s:
        ref = s["$ref"]
        require(ref.startswith("#/") and ref not in seen, "unsupported reference")
        seen.add(ref)
        item = root
        for k in ref[2:].split("/"):
            token = k.replace("~1", "/").replace("~0", "~")
            item = item[int(token)] if isinstance(item, list) else item[token]
        siblings = {k: v for k, v in s.items() if k != "$ref"}
        # A reference and its sibling constraints apply independently.
        if siblings:
            siblings["allOf"] = [item, *siblings.get("allOf", [])]
            return siblings
        s = item
    return s


def validate_against_contract(value, schema, notes=None, *, root_schema=None):
    root = schema if root_schema is None else root_schema

    def validate(v, s, path):
        s = deref(s, root)
        if isinstance(s, bool):
            return [] if s else [path + " prohibited"]
        if notes is not None:
            for k in sorted(set(s) - KEYS):
                if "annotation " + k not in notes:
                    notes.append("annotation " + k)
        if v is None and s.get("nullable"):
            return []
        errors = []
        for key in ("anyOf", "oneOf", "allOf"):
            if key in s:
                xs = [not validate(v, b, path) for b in s[key]]
                if not dict(anyOf=any(xs), oneOf=sum(xs) == 1, allOf=all(xs))[key]:
                    errors.append(path + " " + key)
        if "enum" in s and v not in s["enum"] or "const" in s and v != s["const"]:
            errors.append(path + " enum/const")
        ty = s.get("type")
        if ty and not any(
            t in TYPES
            and isinstance(v, TYPES[t])
            and not (isinstance(v, bool) and t in ("number", "integer"))
            for t in (ty if isinstance(ty, list) else [ty])
        ):
            return errors + [path + " type"]
        if isinstance(v, dict):
            props = as_dict(s.get("properties"))
            errors.extend(
                path + "." + k + " required" for k in as_list(s.get("required")) if k not in v
            )
            for k, x in v.items():
                child = props[k] if k in props else s.get("additionalProperties", True)
                if child is not True:
                    errors += validate(x, child, path + "." + k)
        elif isinstance(v, list) and "items" in s:
            for i, x in enumerate(v):
                errors += validate(x, s["items"], path + f"[{i}]")
        if isinstance(v, str) and s.get("pattern") and not re.search(s["pattern"], v):
            errors.append(path + " pattern")
        if isinstance(v, (str, list, int, float)):
            n = len(v) if isinstance(v, (str, list)) else v
            low, high = (
                ("minLength", "maxLength")
                if isinstance(v, str)
                else (("minItems", "maxItems") if isinstance(v, list) else ("minimum", "maximum"))
            )
            if (isinstance(s.get(low), (int, float)) and n < s[low]) or (
                isinstance(s.get(high), (int, float)) and n > s[high]
            ):
                errors.append(path + " bounds")
        return errors

    return validate(value, schema, "$")


def schema_choices(spec, root):
    """Yield groups of simultaneous constraints at a single instance location."""
    node = deref(spec, root)
    if isinstance(node, bool):
        return [[node]]
    if not isinstance(node, dict):
        node = {}
    groups = [[node]]
    for sub in node.get("allOf", []):
        groups = [a + b for a in groups for b in schema_choices(sub, root)]
    for key in ("anyOf", "oneOf"):
        if key in node:
            groups = [a + b for a in groups for sub in node[key] for b in schema_choices(sub, root)]
    return groups


def prune_closed(value, subschema, root_schema):
    """Project a copy. A closed object restricts keys only at its own level."""
    if not isinstance(value, (dict, list)):
        return value

    def child(v, specs):
        if any(s is False for s in specs):
            return None
        specs = [s for s in specs if isinstance(s, dict) and s]
        if not specs:
            return v
        spec = specs[0] if len(specs) == 1 else {"allOf": specs}
        return prune_closed(v, spec, root_schema)

    def project_group(group):
        if isinstance(value, list):
            if any(s is False for s in group):
                return []
            items = [deref(s.get("items"), root_schema) for s in group if isinstance(s, dict)]
            return [child(x, items) for x in value if not any(s is False for s in items)]
        result = {}
        for key, x in value.items():
            if any(s is False for s in group):
                continue
            specs = [
                deref(s.get("properties", {}).get(key, s.get("additionalProperties", True)), root_schema)
                for s in group
                if isinstance(s, dict)
            ]
            if any(s is False for s in specs):
                continue
            if any(
                s.get("additionalProperties") is False and key not in s.get("properties", {})
                for s in group
                if isinstance(s, dict)
            ):
                continue
            result[key] = child(x, specs)
        return result

    def retained(x):
        if isinstance(x, dict):
            return len(x) + sum(map(retained, x.values()))
        if isinstance(x, list):
            return sum(map(retained, x))
        return 0

    groups = schema_choices(subschema, root_schema)
    if len(groups) <= 1:
        return project_group(groups[0]) if groups else value

    # Check the whole union (including oneOf exclusivity) before preferring
    # the projection that retains the most fields.
    def rank(candidate):
        errors = validate_against_contract(candidate, subschema, root_schema=root_schema)
        return -len(errors), retained(candidate)

    return max(map(project_group, groups), key=rank)


def property_specs(schema, name):
    for group in schema_choices(schema, schema):
        if any(s is False for s in group):
            continue
        if any(
            s.get("additionalProperties") is False and name not in s.get("properties", {})
            for s in group
            if isinstance(s, dict)
        ):
            continue
        subs = [
            deref(s["properties"][name], schema)
            for s in group
            if isinstance(s, dict) and name in s.get("properties", {})
        ]
        if any(s is False for s in subs):
            continue
        yield {"allOf": subs}


def status_of(schema, success):
    specs = list(property_specs(schema, "status"))
    if not specs:
        return None
    words = (
        (
            "complete",
            "completed",
            "ok",
            "success",
            "succeeded",
            "done",
            "passed",
            "完成",
            "已完成",
        )
        if success
        else (
            "partial",
            "incomplete",
            "partial_success",
            "in_progress",
            "degraded",
            "warning",
            "needs_review",
            "failed",
            "部分完成",
            "未完成",
        )
    )
    for spec in specs:
        for group in schema_choices(spec, schema):
            for s in group:
                if not isinstance(s, dict):
                    continue
                for x in [*as_list(s.get("enum")), s.get("const")]:
                    if str(x).lower() in words and not validate_against_contract(
                        x, spec, root_schema=schema
                    ):
                        return x
    return words[0]


def with_status(obj, schema, success):
    result = dict(obj)
    state = status_of(schema, success)
    if state is not None:
        result["status"] = state
    else:
        result.pop("status", None)
    return result


def downgrade(obj, schema, errors):
    result = with_status(obj, schema, False)
    for k in ("uncertainty", "change_records"):
        if isinstance(result.get(k), list):
            result[k] = result[k] + ["blocking_issues " + str(e)[:250] for e in errors[:20]]
    return prune_closed(result, schema, schema)


BODY_HEADING = re.compile(
    r"^(?:#{1,6}\s*)?(?:(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+)?(?:Materials and Methods|Tables|Figures|Methods?|Results?|Discussion|Conclusions?|Introduction|Appendix|Appendices|Supplement(?:ary)?|Acknowledgements?|Data availability|附录|补充材料|结果|方法|讨论|致谢)(?:\b|[一二三四A-Z]|$)",
    re.I,
)
ABSTRACT_LABEL = re.compile(r"^(?:Abstract\b|摘要)", re.I)


def leaves_references(title, line):
    return bool(
        BODY_HEADING.match(title)
        and len(line) <= 80
        and not re.search(
            r"[。.:：]$|https?://|doi\b|10\.\d{4,}/|(?:19|20)\d\d|press|publisher|et al|pp?\.|\d+[-–:]\d+|出版社|期刊",
            line,
            re.I,
        )
    )


def sections(text, aid, ext=""):
    if ext.lower() in (".json", ".yaml", ".yml"):
        yield dict(anchor=aid + ":p1:l1", text=text, in_references=False, asset_id=aid)
        return
    refs = abstract = False
    fence = ""
    buf = []
    start = 1
    for i, line in enumerate(text.splitlines() + [None], 1):
        t = (line or "").strip(" #*\t")
        ref = not fence and re.fullmatch(
            r"(?:\d+\.?\s+)?(?:References|Bibliography|Works Cited|参考文献)\s*[:：]?",
            t,
            re.I,
        )
        head = (
            "|" not in t
            and not fence
            and leaves_references(t, line or "")
            and not (abstract and re.match(r"\w+[:：]", t))
        )
        if line is None or ref or head or (len(buf) >= 50 and not fence and "|" not in t):
            if any(buf):
                yield dict(
                    anchor=f"{aid}:p1:l{start}",
                    text="\n".join(buf),
                    in_references=refs,
                    asset_id=aid,
                )
            buf = []
            start = i
        if ref:
            refs = True
            abstract = False
        if head:
            refs = abstract = False
        if ABSTRACT_LABEL.match(t):
            abstract = True
        if t.startswith(("~~~", chr(96) * 3)) and (not fence or fence == t[:3]):
            fence = "" if fence else t[:3]
        if line is not None:
            buf.append(line)


def decode_text(data):
    candidates = ["utf-8-sig"]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates.append("utf-16")
    for enc in candidates + ["gb18030", "cp1252"]:
        try:
            text = data.decode(enc)
        except UnicodeError:
            continue
        notes = [] if enc == "utf-8-sig" else ["decoded_as:" + enc]
        if "\0" in text:
            notes.append("nul_bytes")
        return text, enc, notes
    return data.decode("cp1252", "replace"), "cp1252", ["undecodable_bytes"]


def canon(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def sig(v):
    return digest(canon(v).encode())


def lines(rows):
    return "".join(canon(x) + "\n" for x in rows)


def readlines(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def csv_text(rows, keys):
    f = io.StringIO(newline="")
    c = csv.writer(f)
    c.writerow(keys)
    for r in rows:
        c.writerow([canon(r[k]) if isinstance(r.get(k), (dict, list)) else r.get(k) for k in keys])
    return f.getvalue()


def parser():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=lambda x: absolute(x), required=True)
    for k in ("output", "case", "input", "task", "plan", "payload", "draft-report"):
        p.add_argument("--" + k, type=lambda x: absolute(x))
    p.add_argument("--stdlib-only", action="store_true")
    return p


import copy, sqlite3, statistics as st, datetime as dt, time
from html.parser import HTMLParser
from decimal import Decimal as D, getcontext

getcontext().prec = 28
obj, arr, string = as_dict, as_list, as_str
RULE = load(ROOT / "config/cleaning_stats_and_audit_rules.yaml")
RULE["skip"] += ["resources", "meta"]
STYLE = load(ROOT / "config/chart_encoding_and_journal_specs.yaml")
ENCRYPT_RE = re.compile(rb"/Encrypt\s+(?:\d+\s+\d+\s+R\b|<<)")


def pdf_trailer(raw):
    if b"%%EOF" not in raw[-2048:]:
        return b""
    return re.sub(rb"(?s)\bstream[\r\n].*?endstream", b"", raw)


def chunks(text, aid, ext=""):
    refs = False
    for page, t in enumerate(text.split("\f"), 1):
        for block in sections(t, aid, ext):
            first = block["text"].strip().split("\n")[0].strip(" #*\t")
            if leaves_references(first, first):
                refs = False
            refs = refs or block["in_references"]
            block.update(anchor=block["anchor"].replace(":p1:", f":p{page}:"), in_references=refs)
            yield block
            if ext not in (".json", ".yaml", ".yml"):
                rows = block["text"].splitlines()
                for j, line in enumerate(rows):
                    if line.strip() and len(rows) > 1:
                        yield dict(block, anchor=block["anchor"] + f":r{j+1}", text=line)
                        if j + 1 < len(rows):
                            yield dict(
                                block,
                                anchor=block["anchor"] + f":b{j+1}",
                                text="\n".join(rows[j : j + 2]),
                            )


def hashfile(path):
    try:
        return sha(path)
    except (PermissionError, OSError):
        return None


def safe_boundary(root, rel):
    root = absolute(root)
    require(not Path(rel).is_absolute() and ".." not in Path(rel).parts, "unsafe path")
    cur = root
    for part in Path(rel).parts:
        cur /= part
        require(not cur.is_symlink(), "symlink inside root")
    require(cur.resolve().is_relative_to(root), "escape")
    return cur


def inventory(w):
    return load(w / "data_inventory.json")


def strip_private_raw_fields(x):
    if isinstance(x, list):
        return list(map(strip_private_raw_fields, x))
    if isinstance(x, dict):
        return {
            k: strip_private_raw_fields(v)
            for k, v in x.items()
            if k not in ("_private_raw", "_private_path")
        }
    return x


class TraceLogger:
    def __init__(self, w):
        self.w = w
        self.path = w / "tool_trace.jsonl"

    def rows(self):
        return trace_rows(self.path) if self.path.exists() else []

    def log(self, tool, result):
        write(
            self.path,
            lines(
                self.rows()
                + [
                    dict(
                        tool=tool,
                        replay_cmd=replay_command(self.w),
                        result_sha256=sig(result),
                        timestamp=now(),
                    )
                ]
            ),
        )


def cli(tool, p, fn):
    a = p.parse_args()
    try:
        w = a.work
        if a.input:
            i, o = a.input, a.output
        else:
            inv = inventory(w)
            i, o = absolute(inv["input"]), absolute(inv["output"])
            require(not a.output or a.output == o, "output root changed")
        separate(w, i, o, ROOT / "scripts")
        require(not any(x.is_relative_to(ROOT) for x in (w, o)), "package is read only")
        _batch_roots.update([w, i, o])
        # Revisit the original spellings before resolution can hide a link.
        for token in sys.argv[1:]:
            raw = Path(
                token.partition("=")[2] if token.startswith("--") and "=" in token else token
            )
            if raw.is_absolute() and any(raw.is_relative_to(r) for r in (w, i, o)):
                absolute(raw)
        for x in [
            a.case,
            a.task,
            a.plan,
            a.payload,
            a.draft_report,
            getattr(a, "review_overlay", None),
        ]:
            if x:
                readable(x)
        mkdir(w)
        mkdir(o)
        r = fn(a)
        TraceLogger(w).log(tool, r)
        if tool == "viz_compile" or (tool == "viz_gates" and r["gates"]["7"]):
            write(o / "tool_trace.json", TraceLogger(w).rows())
        if r != None:
            print(dump(r)[:1500])
        if obj(r).get("blocking_issues"):
            raise SystemExit(2)
    except Exception as e:
        err = dict(blocking_issues=[type(e).__name__ + ": " + str(e)[:400]])
        if a.work in _batch_roots:
            write(a.work / (tool + "_errors.json"), err)
            if (a.work / "data_inventory.json").exists():
                TraceLogger(a.work).log(tool, err)
        print(dump(err))
        raise SystemExit(2)


YET_NEGATION = (
    r"(?:not|cannot|never|can['’]t|couldn['’]t|don['’]t|doesn['’]t|didn['’]t|"
    r"isn['’]t|aren['’]t|wasn['’]t|weren['’]t|hasn['’]t|haven['’]t|hadn['’]t|"
    r"won['’]t|wouldn['’]t|shouldn['’]t)"
)


def clauses(text):
    """Split prose into clauses, protecting abbreviations and negation + yet."""
    # Keep temporal "yet" with its negation, including contracted forms.
    text = re.sub(r"\b" + YET_NEGATION + r"[ \t]+yet\b", "not", text, flags=re.I)
    boundary = (
        r"[\n。;；!?！？]|(?<!\bFig)(?<!\bvs)(?<!\bal)(?<!\be\.g)(?<!\bi\.e)"
        r"(?<!\bDr)(?<!\bFigs)(?<!\bEq)(?<!\bTab)(?<!\bNo)\.(?=\s+(?-i:[A-Z0-9\u4e00-\u9fff(\[])|$)"
        r"|\b(?:but|however|although|yet)\b|然而|但是|不过|尽管"
    )
    return [clause for clause in re.split(boundary, text, flags=re.I) if clause]


def overclaim_scan(text):
    errors = []
    if isinstance(text, str):
        for clause in clauses(text):
            # Compare start positions because 未证明 overlaps 证明因果.
            negation = re.search(RULE["negation"], clause, re.I)
            for m in re.finditer(RULE["overclaim"], clause, re.I):
                if not negation or negation.start() >= m.start():
                    errors.append(m[0])
    return errors


def authored(data):
    if isinstance(data, str):
        yield data
    if isinstance(data, list):
        for v in data:
            yield from authored(v)
    if isinstance(data, dict):
        for k, v in data.items():
            if k not in (
                "raw_task",
                "sources",
                "records",
                "quote",
                "anchor",
                "uncertainty",
                "text_spec",
                "advisory_issues",
                "contract_values",
                "original_topic",
                "unresolved_exceptions",
            ) and not k.endswith("_quote"):
                yield from authored(v)


def brief_tokens(text):
    # Offline estimate: split long Latin words, digit runs and punctuation.
    parts = re.findall(r"[a-zA-Z]{1,4}|[0-9]{1,3}|[^\s]|\n", text)
    return len(parts) + (sum("㐀" <= p <= "鿿" for p in parts) + 1) // 2


