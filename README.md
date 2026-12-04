# SimReady assets compared: Outworld Open Assets and NVIDIA SimReady Assets

One script reads every object of both libraries and counts what each USD file declares about its physics.
All 5,050 Outworld objects and all 2,677 NVIDIA objects were read. No object was sampled or skipped, and no file
failed to open.

| Measure | Outworld Open Assets | NVIDIA SimReady Assets |
|---|---|---|
| Objects read | 5,050 | 2,677 |
| Objects with a moving joint | 2,814 of 5,050 (55.7%) | 681 of 2,677 (25.4%) |
| Jointed objects that declare an articulation root | 2,814 of 2,814 (100.0%) | 115 of 681 (16.9%) |
| Jointed objects where every moving joint has damping, friction or stiffness | 2,814 of 2,814 (100.0%) | 172 of 681 (25.3%) |
| The same, counting only joints that have limits (doors, drawers, lids; not wheels) | 2,711 of 2,711 (100.0%) | 203 of 559 (36.3%) |
| **Jointed objects with both: a root, and resistance on every moving joint** | **2,814 of 2,814 (100.0%)** | **41 of 681 (6.0%)** |
| Moving joints with a drive | 22,704 of 22,704 (100.0%) | 2,159 of 6,958 (31.0%) |
| Rigid bodies with an explicit mass | 28,331 of 28,331 (100.0%) | 10,977 of 10,982 (100.0%) |
| Rigid bodies with no collider | 0 of 28,331 (0.0%) | 3 of 10,982 (0.0%) |
| Objects with a deformable-body schema (cloth, soft bodies) | 196 of 5,050 (3.9%) | 0 of 2,677 (0.0%) |

## Why these rows

- **Articulation root.** Isaac Lab's articulation class and Newton's USD loader need one, and PhysX applies joint
  friction only inside an articulation. A jointed object without a root either does not load as a mechanism or
  loads without its friction.
- **Joint resistance.** A door, drawer or lid whose joint has no damping, friction or stiffness swings at a touch
  and does not stay where it is left. A policy trained on it learns forces and timing that a real hinge does not
  match.
- **Deformable schema.** A towel, sponge or cushion authored as a rigid body keeps its shape when it is gripped or
  pushed.
- **Mass and colliders.** Included because they are basic. The two libraries are level on both.

## What this is and is not

- It is a read of the files: what each object declares. It is not a simulation of either library, and it does not
  measure how a trained policy transfers to a real robot.
- Some joints with no resistance are wheels and rollers, where that can be the right authoring. The row that counts
  only limited joints leaves those out.
- Outworld's 326 cables, ropes and hoses are chains of capsules on six-axis joints. They flex, but they carry no
  deformable schema and no revolute or prismatic joint, so they are in neither the deformable row nor the jointed
  rows. NVIDIA's hoses and cables are rigid bodies.
- Where NVIDIA is level or ahead: mass is authored on nearly every body in both libraries; 77% of NVIDIA's collision
  shapes are signed-distance meshes of the object's own surface, which follow the shape more closely than fitted
  primitives; in an earlier sampled grasp-and-lift test the two were level (51 of 55 against 54 of 59).
- This comparison was made by Outworld. NVIDIA took no part in it and does not endorse it.

## Simulator tests on samples (13 November 2026)

These were run in Isaac Sim 5.1.0 (PhysX, CPU) on seeded random samples, with the Outworld set of that date
(1,544 objects), not on every object. They are here because they show behaviour, not declarations. A run on every
object of both libraries has not been done.

| Test | Outworld (13 Nov set) | NVIDIA |
|---|---|---|
| Limited joints that moved on their own after a 5 cm drop (more than 5 degrees or 5 mm) | 8 of 312 joints, in 4 of 60 objects | 29 of 141 joints, in 16 of 42 objects |
| Objects at rest 3 s after a 5 cm drop | 100 of 100 | 89 of 100 (some are round objects that keep rolling) |
| Objects with error lines while loading or stepping | 0 of 100 | 9 of 100 (a triangle-mesh collider replaced by a convex hull) |

## Data and method

- NVIDIA: the public dataset `nvidia/simready-assets` on Hugging Face (CC BY 4.0), revision
  `7879e0e50423290300ac20ecd6e727325f680b60`, read on 13 November 2026 with usd-core 26.11. Its files are not
  redistributed here. One result row per object is in `results/nvidia_per_object.jsonl`.
- Outworld: the 5,050 packages counted for release on 28 November 2026, read on 3 December 2026 with
  usd-core 26.8. The library is not public yet, so only the totals are here (`results/summary.json`); per-object
  rows will follow with the release.
- `scripts/inventory.py` reads one object: it opens the root USD with default variant selections and payloads
  loaded, walks every prim including instance proxies, and prints one JSON line. The same file was used for both
  libraries.
- `scripts/drive.py` runs it over a list. `scripts/summarize.py` turns the rows into the table above.

To reproduce the NVIDIA column:

    pip install usd-core numpy huggingface_hub
    # download the dataset's USD files at the revision above, then for each object:
    python -I scripts/inventory.py nv <id> <path to its root .usd>  >> nvidia.jsonl

A joint counts as resisting when its drive damping, its drive stiffness, or an authored joint friction
(`physxJoint:jointFriction`, `mjc:frictionloss`, `newton:friction`) is above zero. A joint counts as moving when it
is not a fixed joint and is enabled.
