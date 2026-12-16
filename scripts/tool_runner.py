"""Read-only probes. No shell, interpreter or arbitrary program dispatch."""

from common import *


def main(a):
    cmd = a.command
    require(
        cmd and cmd[0] in ("wc", "head", "sha256sum", "pdfinfo", "pdftotext") and len(cmd) == 2,
        "use program and one snapshot path",
    )
    w = a.work
    f = safe_boundary(w / "snapshots/raw", cmd[1])
    readable(f)
    args = [cmd[0], str(f)] + (["-"] if cmd[0] == "pdftotext" else [])
    for retry in range(1 + max(0, min(a.retries, 2))):
        try:
            r = subprocess.run(args, capture_output=True, timeout=max(1, min(60, a.timeout)))
            if not r.returncode:
                break
        except subprocess.TimeoutExpired as e:
            r = subprocess.CompletedProcess(args, 124, e.stdout or b"", e.stderr or b"timeout")
    out = dict(returncode=r.returncode, retry=retry)
    for key in ["stdout", "stderr"]:
        b = getattr(r, key)
        out[key] = digest(b)
        write(w / "logs" / (sig(args[0:1] + [cmd[1]])[:12] + "." + key), b[:65536])
    require(not r.returncode, dump(out))
    return out


if __name__ == "__main__":
    p = parser()
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--retries", type=int, default=1)
    p.add_argument("command", nargs="+")
    cli("viz_tool_runner", p, main)
