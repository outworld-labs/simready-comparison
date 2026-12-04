# Benchmarking simulation-ready assets

We read every object in our asset library (Outworld Open Assets, 5,050 objects) and every object in NVIDIA's public
SimReady dataset (2,677 objects) with the same script, and counted what each USD file says about its physics.

| | Outworld Open Assets | NVIDIA SimReady Assets |
|---|---|---|
| Objects read | 5,050 | 2,677 |
| Objects with a moving joint | 2,814 (55.7%) | 681 (25.4%) |
| Jointed objects with an articulation root | 2,814 of 2,814 | 115 of 681 (16.9%) |
| Jointed objects where every moving joint has damping, friction or stiffness | 2,814 of 2,814 | 172 of 681 (25.3%) |
| Same, but only looking at joints with limits (doors, drawers, lids) | 2,711 of 2,711 | 203 of 559 (36.3%) |
| **Jointed objects with a root AND resistance on every joint** | **2,814 of 2,814** | **41 of 681 (6.0%)** |
| Moving joints with a drive | 22,704 of 22,704 | 2,159 of 6,958 (31.0%) |
| Rigid bodies with a mass set | 28,331 of 28,331 | 10,977 of 10,982 |
| Rigid bodies with no collider | 0 | 3 |
| Objects with a deformable schema (cloth, soft bodies) | 196 | 0 |

Nothing was sampled here. Every file in both libraries opened and was counted.

## Why we care about these

Most of the gap is in the jointed objects, so that is where most of the rows are.

If a jointed object has no articulation root, Isaac Lab's `Articulation` class and Newton's USD loader won't treat it
as a mechanism. PhysX also only applies joint friction inside an articulation, so even when the object loads, the
friction somebody authored on it does nothing.

If a hinge has no damping, friction or stiffness, the door swings when you breathe on it and never stays where you
left it. A policy that learns to open that door is learning the wrong forces. Wheels and rollers are a fair
exception (you want those to spin freely), which is why there is a second row that only looks at joints with limits.

The deformable row is simpler. A towel or a sponge that is authored as a rigid body keeps its shape when you grab it.
None of NVIDIA's objects carry a deformable schema, so their towels, sponges, hoses and cables are all rigid.

Mass and colliders are in the table because they are the basics. Both libraries are fine on those.

## Things to keep in mind

This is a read of the files, not a simulation. It tells you what each object declares, and it does not measure
sim-to-real transfer directly.

NVIDIA is level or ahead in a few places and it would be unfair to leave that out. About 77% of their collision
shapes are SDF meshes of the object's actual surface, which follow the shape more closely than the fitted primitives
a lot of our objects use. Mass is authored on nearly everything in both libraries. In an older grasp-and-lift test on
samples the two came out about even (51 of 55 for theirs, 54 of 59 for ours).

Our 326 cables, ropes and hoses are capsule chains on six-axis joints. They bend, but they have no deformable schema
and no revolute or prismatic joints, so they don't show up in the deformable row or the jointed rows.

We made this comparison ourselves. NVIDIA was not involved and does not endorse it.

## Simulator tests (samples only, for now)

We also have some drop tests from 13 November 2026, run in Isaac Sim 5.1.0 (PhysX on CPU) on seeded random samples.
These used our library as it was that day (1,544 objects), not all 5,050. We have not run them on every object of
either library yet.

| | Outworld (13 Nov) | NVIDIA |
|---|---|---|
| Limited joints that moved on their own after a 5 cm drop (over 5 degrees or 5 mm) | 8 of 312 joints, 4 of 60 objects | 29 of 141 joints, 16 of 42 objects |
| Objects at rest 3 s after the drop | 100 of 100 | 89 of 100 |
| Objects with error lines while loading or stepping | 0 of 100 | 9 of 100 |

Some of the NVIDIA objects that did not come to rest are round and just keep rolling. Each of their error lines was a
triangle-mesh collider that Isaac Sim replaced with a convex hull.

## How it was run

NVIDIA's side is the Hugging Face dataset `nvidia/simready-assets` (CC BY 4.0) at revision
`7879e0e50423290300ac20ecd6e727325f680b60`, read on 13 November 2026 with usd-core 26.11. We don't redistribute
their files. The per-object rows are in `results/nvidia_per_object.jsonl`.

Our side is the 5,050 packages we counted for release on 28 November 2026, read on 3 December 2026 with usd-core
26.8. The library is not public yet, so for now only the totals are here (`results/summary.json`). Per-object rows
will be added when it is released.

The scripts:

- `scripts/inventory.py` opens one object's root USD (default variants, payloads loaded), walks every prim including
  instance proxies, and prints one JSON line. Same file for both libraries.
- `scripts/drive.py` runs it over a list of objects.
- `scripts/summarize.py` turns the rows into the table at the top.

To redo the NVIDIA column yourself:

```bash
pip install usd-core numpy huggingface_hub
# download the dataset's USD files at the revision above, then for each object:
python -I scripts/inventory.py nv <id> <path to its root .usd> >> nvidia.jsonl
```

A joint counts as "moving" if it is enabled and not a fixed joint. It counts as having resistance if its drive
damping, drive stiffness, or an authored joint friction (`physxJoint:jointFriction`, `mjc:frictionloss`,
`newton:friction`) is above zero.
