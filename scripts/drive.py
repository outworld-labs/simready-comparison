#!/usr/bin/env python3
"""Run scripts/inventory.py on one shard of a list. usage: drive.py <list.tsv> <k> <n> <procs> <out.jsonl>
list.tsv: lib <tab> id <tab> source. source is a root USD file, or a package zip (unpacked without textures to a temp dir)."""
import sys, os, json, subprocess, tempfile, zipfile, glob
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
INV = os.path.join(HERE, "scripts", "inventory.py")
SKIP = (".png", ".jpg", ".jpeg", ".exr", ".hdr", ".mp4", ".obj", ".stl", ".glb", ".zip")


def root_usd(d):
    for pat in ("*/simready_usd/sm_*.usd", "simready_usd/sm_*.usd", "*/simready_usd/*.usd*", "simready_usd/*.usd*", "*/*.usd*", "*.usd*", "*/*/*.usd*"):
        g = sorted(glob.glob(os.path.join(d, pat)))
        if g:
            return g[0]
    return None


def one(row):
    lib, oid, src = row
    try:
        with tempfile.TemporaryDirectory(prefix="nvcmp_") as td:
            usd = src
            if src.endswith(".zip"):
                with zipfile.ZipFile(src) as z:
                    z.extractall(td, [m for m in z.namelist() if not m.lower().endswith(SKIP)])
                usd = root_usd(td)
                if not usd:
                    return {"lib": lib, "id": oid, "error": "no root usd in zip"}
            r = subprocess.run([sys.executable, "-I", INV, lib, oid, usd], capture_output=True, text=True, timeout=300)
            lines = [l for l in r.stdout.splitlines() if l.startswith("{")]
            if r.returncode != 0 or not lines:
                return {"lib": lib, "id": oid, "error": (r.stderr or "no output")[-300:]}
            d = json.loads(lines[-1]); d["lib"] = lib; d["id"] = oid
            return d
    except Exception as e:
        return {"lib": lib, "id": oid, "error": repr(e)[:300]}


def main():
    lst, k, n, procs, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    rows = [l.rstrip("\n").split("\t") for l in open(lst) if l.strip()]
    rows = [r for i, r in enumerate(rows) if i % n == k]
    with ThreadPoolExecutor(procs) as ex, open(out, "w") as f:
        for d in ex.map(one, rows):
            f.write(json.dumps(d) + "\n"); f.flush()
    open(out + ".done", "w").write(str(len(rows)))


if __name__ == "__main__":
    main()
