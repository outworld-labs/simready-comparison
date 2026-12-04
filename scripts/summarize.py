#!/usr/bin/env python3
"""Turn the per-object inventory rows into the README table.
usage: summarize.py <nvidia.jsonl> <ours.jsonl> [ours_kinds.tsv]  -> writes results/summary.json and prints the table"""
import sys, json, os, collections


def load(p):
    rows, err = [], 0
    for l in open(p):
        d = json.loads(l)
        if "error" in d: err += 1
        else: rows.append(d)
    return rows, err


def resists(j):
    return (j.get("drive_damping") or 0) > 0 or (j.get("drive_stiffness") or 0) > 0 or (j.get("friction_authored") or 0) > 0


def moving(d):
    return [j for j in d.get("joints", []) if j.get("type") != "PhysicsFixedJoint" and j.get("enabled", True)]


def stats(rows):
    s = collections.OrderedDict()
    J = [d for d in rows if d.get("n_revolute_prismatic", 0) > 0]
    s["objects"] = len(rows)
    s["jointed"] = len(J)
    s["jointed_with_root"] = sum(1 for d in J if d.get("articulation_roots", 0) > 0)
    s["jointed_every_joint_resists"] = sum(1 for d in J if moving(d) and all(resists(j) for j in moving(d)))
    L = [d for d in J if any(j.get("limited") for j in moving(d))]
    s["jointed_with_limited_joint"] = len(L)
    s["limited_every_limited_joint_resists"] = sum(1 for d in L if all(resists(j) for j in moving(d) if j.get("limited")))
    s["jointed_no_gap"] = sum(1 for d in J if d.get("articulation_roots", 0) > 0 and moving(d) and all(resists(j) for j in moving(d)))
    mj = [j for d in rows for j in moving(d)]
    s["moving_joints"] = len(mj)
    s["moving_joints_with_drive"] = sum(1 for j in mj if j.get("drive_api"))
    s["moving_joints_that_resist"] = sum(1 for j in mj if resists(j))
    s["bodies"] = sum(d.get("n_bodies", 0) for d in rows)
    s["bodies_with_mass"] = sum(d.get("bodies_with_mass", 0) for d in rows)
    s["bodies_without_collider"] = sum(d.get("bodies_without_collider", 0) for d in rows)
    s["objects_with_deformable_schema"] = sum(1 for d in rows if d.get("deformable_prims", 0) > 0)
    return s


def frac(a, b):
    return "%s of %s (%.1f%%)" % (format(a, ","), format(b, ","), 100.0 * a / b) if b else "0 of 0"


def main():
    nv, nv_err = load(sys.argv[1]); ours, ours_err = load(sys.argv[2])
    a, b = stats(ours), stats(nv)
    kinds = collections.Counter()
    if len(sys.argv) > 3:
        ok = {d["id"] for d in ours}
        for l in open(sys.argv[3]):
            i, k = l.rstrip("\n").split("\t")
            if i in ok: kinds[k] += 1
    out = {"ours": a, "nvidia": b, "ours_read_errors": ours_err, "nvidia_read_errors": nv_err, "ours_kinds": dict(kinds)}
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.makedirs(os.path.join(here, "results"), exist_ok=True)
    json.dump(out, open(os.path.join(here, "results", "summary.json"), "w"), indent=1)
    T = [
        ("Objects read", format(a["objects"], ","), format(b["objects"], ",")),
        ("Objects with a moving joint", frac(a["jointed"], a["objects"]), frac(b["jointed"], b["objects"])),
        ("Jointed objects that declare an articulation root", frac(a["jointed_with_root"], a["jointed"]), frac(b["jointed_with_root"], b["jointed"])),
        ("Jointed objects where every moving joint has damping, friction or stiffness", frac(a["jointed_every_joint_resists"], a["jointed"]), frac(b["jointed_every_joint_resists"], b["jointed"])),
        ("The same, counting only joints that have limits (doors, drawers, lids; not wheels)", frac(a["limited_every_limited_joint_resists"], a["jointed_with_limited_joint"]), frac(b["limited_every_limited_joint_resists"], b["jointed_with_limited_joint"])),
        ("**Jointed objects with both: a root, and resistance on every moving joint**", "**" + frac(a["jointed_no_gap"], a["jointed"]) + "**", "**" + frac(b["jointed_no_gap"], b["jointed"]) + "**"),
        ("Moving joints with a drive", frac(a["moving_joints_with_drive"], a["moving_joints"]), frac(b["moving_joints_with_drive"], b["moving_joints"])),
        ("Rigid bodies with an explicit mass", frac(a["bodies_with_mass"], a["bodies"]), frac(b["bodies_with_mass"], b["bodies"])),
        ("Rigid bodies with no collider", frac(a["bodies_without_collider"], a["bodies"]), frac(b["bodies_without_collider"], b["bodies"])),
        ("Objects with a deformable-body schema (cloth, soft bodies)", frac(a["objects_with_deformable_schema"], a["objects"]), frac(b["objects_with_deformable_schema"], b["objects"])),
    ]
    print("| Measure | Outworld Open Assets | NVIDIA SimReady Assets |\n|---|---|---|")
    for r in T: print("| %s | %s | %s |" % r)
    print("\nread errors: ours %d, nvidia %d; ours kinds %s" % (ours_err, nv_err, dict(kinds)))


if __name__ == "__main__":
    main()
