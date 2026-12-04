#!/usr/bin/env python3
"""Static inventory of ONE asset, identical code for both libraries. Run with python -I.
usage: inventory.py <lib> <id> <root_usd>      -> prints one JSON line on stdout

The stage is composed as a user gets it: default variant selections, payloads loaded.
Prims are walked WITH instance proxies, so geometry and colliders under instanceable prims are counted.
Nothing is written. Textures are measured only if the files are present next to the USD.

What is counted, exactly:
- render_meshes: UsdGeom.Mesh prims that are active, visible and whose computed purpose is not "guide".
- colliders: prims with PhysicsCollisionAPI whose physics:collisionEnabled is not False.
- joints: prims that are UsdPhysics.Joint. "moving" = every type except PhysicsFixedJoint.
- unlimited: a moving revolute or prismatic joint whose lower or upper limit is not authored or is not finite.
- articulation_roots: prims with PhysicsArticulationRootAPI anywhere on the composed stage.
- explicit mass / centre of mass / inertia: authored physics:mass (> 0), physics:centerOfMass, physics:diagonalInertia
  on the rigid body prim OR on a collider below it (both are valid UsdPhysics placements).
"""
import sys, os, json, time, math, collections
import numpy as np
from pxr import Usd, UsdGeom, UsdShade, UsdPhysics, Sdf, Gf

try:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
except Exception:
    Image = None


def applied(p):
    a = [str(x) for x in p.GetAppliedSchemas()]
    lo = p.GetMetadata("apiSchemas")
    if lo is not None:
        try:
            items = list(lo.GetAppliedItems())
        except Exception:
            items = list(lo.explicitItems) + list(lo.prependedItems) + list(lo.appendedItems)
        for x in items:
            if str(x) not in a:
                a.append(str(x))
    return a


def finite(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def main():
    lib, aid, root = sys.argv[1:4]
    import hashlib
    r = dict(lib=lib, id=aid, root_bytes=os.path.getsize(root), root_sha256=hashlib.sha256(open(root, "rb").read()).hexdigest())
    t0 = time.perf_counter()
    st = Usd.Stage.Open(root)
    r["open_s"] = round(time.perf_counter() - t0, 4)
    rl = st.GetRootLayer()
    dp = st.GetDefaultPrim()
    r["default_prim"] = str(dp.GetPath()) if dp else None
    r["meters_per_unit"] = UsdGeom.GetStageMetersPerUnit(st)
    r["up_axis"] = str(UsdGeom.GetStageUpAxis(st))
    used = [l for l in st.GetUsedLayers() if l.realPath]
    r["n_layers"] = len(used)
    r["usd_bytes_all_layers"] = sum(os.path.getsize(l.realPath) for l in used if os.path.isfile(l.realPath))
    # validation stamp: any used layer
    stamp = None
    for l in used:
        v = ((l.customLayerData or {}).get("SimReady_Metadata") or {}).get("validation") or {}
        if v:
            stamp = [str(v.get("profile")), str(v.get("profile_version"))]
            if l == rl:
                break
    r["validation_stamp"] = stamp
    # composition
    arcs = collections.Counter()
    inst = 0
    vsets = {}
    for p in st.TraverseAll():
        if p.IsInstance():
            inst += 1
        for spec in p.GetPrimStack():
            if spec.hasPayloads:
                arcs["payload"] += 1
            if spec.hasReferences:
                arcs["reference"] += 1
    if dp and dp.HasVariantSets():
        for vn in dp.GetVariantSets().GetNames():
            vs = dp.GetVariantSet(vn)
            vsets[vn] = dict(names=list(vs.GetVariantNames()), selection=vs.GetVariantSelection())
    r.update(payload_arcs=arcs["payload"], reference_arcs=arcs["reference"], instance_prims=inst,
             prototypes=len(st.GetPrototypes()), default_prim_variant_sets=vsets)
    labels = {}
    if dp:
        for a in applied(dp):
            if a.startswith("SemanticsLabelsAPI:"):
                at = dp.GetAttribute("semantics:labels:" + a.split(":", 1)[1])
                labels[a.split(":", 1)[1]] = [str(x) for x in (at.Get() or [])] if at else None
    r["default_prim_labels"] = labels

    xc = UsdGeom.XformCache()
    n_prims = 0
    render_meshes = render_tris = all_meshes = 0
    bound = set()
    bodies = {}          # path -> dict
    colliders = []
    joints = []
    artroots = []
    deform = 0
    deform_apis = collections.Counter()
    physmats = []
    nonvisual_attrs = 0
    mat_out = collections.Counter()
    shader_ids = collections.Counter()
    texrefs = {}
    api_counts = collections.Counter()
    for p in st.Traverse(Usd.TraverseInstanceProxies(Usd.PrimAllPrimsPredicate)):
        if not p.IsActive():
            continue
        n_prims += 1
        tn = str(p.GetTypeName())
        ap = applied(p)
        for a in ap:
            api_counts[a.split(":")[0]] += 1
        if p.IsA(UsdGeom.Gprim):
            img = UsdGeom.Imageable(p)
            purpose = img.ComputePurpose()
            vis = img.ComputeVisibility() != "invisible"
            if p.IsA(UsdGeom.Mesh):
                all_meshes += 1
                c = UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get()
                t = int(np.maximum(np.asarray(c) - 2, 0).sum()) if c is not None and len(c) else 0
                if purpose != "guide" and vis:
                    render_meshes += 1
                    render_tris += t
            if purpose != "guide" and vis:
                b = UsdShade.MaterialBindingAPI(p).ComputeBoundMaterial()[0]
                if b:
                    bound.add(str(b.GetPath()))
        if tn == "Material":
            for a in p.GetAuthoredPropertyNames():
                if a.startswith("outputs:"):
                    mat_out[a] += 1
                if a.startswith("omni:simready:nonvisual"):
                    nonvisual_attrs += 1
        if tn == "Shader":
            sh = UsdShade.Shader(p)
            iid = sh.GetIdAttr().Get()
            if iid:
                shader_ids[str(iid)] += 1
            if p.GetAttribute("info:implementationSource").Get() == "sourceAsset":
                shader_ids["MDL(sourceAsset)"] += 1
            for inp in sh.GetInputs():
                v = inp.Get()
                if isinstance(v, Sdf.AssetPath) and v.path and os.path.splitext(v.path)[1].lower() not in (".mdl",):
                    texrefs[v.path] = v.resolvedPath
        if "PhysicsRigidBodyAPI" in ap:
            bodies[str(p.GetPath())] = dict(mass=False, com=False, inertia=False, density=False, n_col=0)
        if "PhysicsArticulationRootAPI" in ap:
            artroots.append(str(p.GetPath()))
        if any(("Deformable" in a) or ("Cloth" in a) or ("ParticleSet" in a) for a in ap):
            deform += 1
            for a in ap:
                if ("Deformable" in a) or ("Cloth" in a) or ("ParticleSet" in a):
                    deform_apis[a.split(":")[0]] += 1
        if "PhysicsMaterialAPI" in ap:
            m = UsdPhysics.MaterialAPI(p)
            g = lambda at: (float(at.Get()) if at and at.HasAuthoredValue() and at.Get() is not None else None)
            physmats.append(dict(static=g(m.GetStaticFrictionAttr()), dynamic=g(m.GetDynamicFrictionAttr()),
                                 restitution=g(m.GetRestitutionAttr()), density=g(m.GetDensityAttr())))
        # mass properties: on a body or on a collider below a body
        ma = UsdPhysics.MassAPI(p)
        mv = ma.GetMassAttr().Get() if ma.GetMassAttr().HasAuthoredValue() else None
        has_mass = mv is not None and mv > 0
        has_com = ma.GetCenterOfMassAttr().HasAuthoredValue()
        has_in = ma.GetDiagonalInertiaAttr().HasAuthoredValue() and tuple(ma.GetDiagonalInertiaAttr().Get() or (0, 0, 0)) != (0, 0, 0)
        dv = ma.GetDensityAttr().Get() if ma.GetDensityAttr().HasAuthoredValue() else None
        if has_mass or has_com or has_in or (dv is not None and dv > 0):
            q = p
            while q and not q.IsPseudoRoot():
                if str(q.GetPath()) in bodies:
                    b = bodies[str(q.GetPath())]
                    b["mass"] |= bool(has_mass)
                    b["com"] |= bool(has_com)
                    b["inertia"] |= bool(has_in)
                    b["density"] |= bool(dv is not None and dv > 0)
                    break
                q = q.GetParent()
        if "PhysicsCollisionAPI" in ap and p.GetAttribute("physics:collisionEnabled").Get() is not False:
            q = p
            body = None
            while q and not q.IsPseudoRoot():
                if str(q.GetPath()) in bodies:
                    body = str(q.GetPath())
                    break
                q = q.GetParent()
            if body:
                bodies[body]["n_col"] += 1
            kind = tn
            tris = 0
            if p.IsA(UsdGeom.Mesh):
                approx = UsdPhysics.MeshCollisionAPI(p).GetApproximationAttr().Get() if "PhysicsMeshCollisionAPI" in ap else None
                if "PhysxSDFMeshCollisionAPI" in ap or approx == "sdf":
                    kind = "mesh:sdf"
                elif "PhysxConvexDecompositionCollisionAPI" in ap or approx == "convexDecomposition":
                    kind = "mesh:convexDecomposition"
                else:
                    kind = "mesh:" + str(approx or "none")
                c = UsdGeom.Mesh(p).GetFaceVertexCountsAttr().Get()
                tris = int(np.maximum(np.asarray(c) - 2, 0).sum()) if c is not None and len(c) else 0
            colliders.append((kind, tris, body is not None, any(a.startswith("Mjc") for a in ap), any(a.startswith("Newton") for a in ap)))
        if p.IsA(UsdPhysics.Joint):
            j = dict(type=tn, name=p.GetName())
            names = set(p.GetAuthoredPropertyNames())
            lo = p.GetAttribute("physics:lowerLimit").Get() if "physics:lowerLimit" in names else None
            hi = p.GetAttribute("physics:upperLimit").Get() if "physics:upperLimit" in names else None
            j["lower"] = lo if finite(lo) else None
            j["upper"] = hi if finite(hi) else None
            j["limited"] = finite(lo) and finite(hi)
            drive = [a for a in ap if a.startswith("PhysicsDriveAPI")]
            j["drive_api"] = bool(drive)
            gv = lambda n: (p.GetAttribute(n).Get() if n in names else None)
            damp = stiff = 0.0
            for a in names:
                if a.startswith("drive:") and a.endswith(":physics:damping"):
                    damp = max(damp, float(gv(a) or 0))
                if a.startswith("drive:") and a.endswith(":physics:stiffness"):
                    stiff = max(stiff, float(gv(a) or 0))
            j["drive_damping"] = damp
            j["drive_stiffness"] = stiff
            fr = 0.0
            for a in names:
                if a in ("physxJoint:jointFriction",) or a.endswith(":jointFriction") or a == "mjc:frictionloss" or a == "newton:friction":
                    try:
                        fr = max(fr, float(gv(a) or 0))
                    except Exception:
                        pass
            j["friction_authored"] = fr
            j["ns"] = sorted(set(a.split(":")[0] for a in names if ":" in a))
            j["excluded_from_articulation"] = bool(gv("physics:excludeFromArticulation"))
            j["enabled"] = gv("physics:jointEnabled") is not False
            joints.append(j)
    moving = [j for j in joints if j["type"] != "PhysicsFixedJoint"]
    revpri = [j for j in moving if j["type"] in ("PhysicsRevoluteJoint", "PhysicsPrismaticJoint")]
    bl = list(bodies.values())
    ck = collections.Counter(k for k, *_ in colliders)
    r.update(
        prims=n_prims, mesh_prims=all_meshes, render_meshes=render_meshes, render_tris=render_tris,
        bound_materials=len(bound), material_outputs=dict(mat_out), shader_ids=dict(shader_ids),
        has_mdl=bool(mat_out.get("outputs:mdl:surface")) or bool(shader_ids.get("MDL(sourceAsset)")),
        has_preview_surface=bool(shader_ids.get("UsdPreviewSurface")),
        nonvisual_material_attrs=nonvisual_attrs,
        n_bodies=len(bl), bodies_with_mass=sum(b["mass"] for b in bl), bodies_with_com=sum(b["com"] for b in bl),
        bodies_with_inertia=sum(b["inertia"] for b in bl), bodies_with_density_attr=sum(b["density"] for b in bl),
        bodies_without_collider=sum(1 for b in bl if b["n_col"] == 0), max_colliders_on_body=max([b["n_col"] for b in bl] or [0]),
        n_colliders=len(colliders), collider_kinds=dict(ck), collider_mesh_tris=sum(t for _, t, *_ in colliders),
        colliders_with_mjc_schema=sum(1 for c in colliders if c[3]), colliders_with_newton_schema=sum(1 for c in colliders if c[4]),
        n_joints=len(joints), joint_types=dict(collections.Counter(j["type"] for j in joints)),
        n_moving_joints=len(moving), n_revolute_prismatic=len(revpri),
        unlimited_revolute=sum(1 for j in revpri if j["type"] == "PhysicsRevoluteJoint" and not j["limited"]),
        unlimited_prismatic=sum(1 for j in revpri if j["type"] == "PhysicsPrismaticJoint" and not j["limited"]),
        zero_range=sum(1 for j in revpri if j["limited"] and j["upper"] - j["lower"] == 0),
        revolute_range_ge_360=sum(1 for j in revpri if j["type"] == "PhysicsRevoluteJoint" and j["limited"] and j["upper"] - j["lower"] >= 360.0),
        joints_with_drive_api=sum(1 for j in moving if j["drive_api"]),
        joints_with_damping=sum(1 for j in moving if j["drive_damping"] > 0),
        joints_with_stiffness=sum(1 for j in moving if j["drive_stiffness"] > 0),
        joints_with_friction=sum(1 for j in moving if j["friction_authored"] > 0),
        joints_with_damping_or_friction=sum(1 for j in moving if j["drive_damping"] > 0 or j["friction_authored"] > 0 or j["drive_stiffness"] > 0),
        joints_with_mjc_attrs=sum(1 for j in moving if "mjc" in j["ns"]), joints_with_newton_attrs=sum(1 for j in moving if "newton" in j["ns"]),
        joints=moving[:400],
        articulation_roots=len(artroots), articulation_root_paths=artroots[:5],
        deformable_prims=deform, deformable_apis=dict(deform_apis),
        n_physics_materials=len(physmats),
        physmat_with_density=sum(1 for m in physmats if m["density"]),
        physmat_restitution=sorted(set(m["restitution"] for m in physmats if m["restitution"] is not None))[:20],
        physmat_static=sorted(set(m["static"] for m in physmats if m["static"] is not None))[:20],
        physmat_static_eq_dynamic=sum(1 for m in physmats if m["static"] is not None and m["static"] == m["dynamic"]),
        api_counts=dict(api_counts),
    )
    # textures (only where present on disk)
    tex = []
    seen = set()
    missing = 0
    for path, rp in texrefs.items():
        if not rp or not os.path.isfile(rp):
            missing += 1
            continue
        if rp in seen:
            continue
        seen.add(rp)
        d = dict(bytes=os.path.getsize(rp))
        if Image:
            try:
                with Image.open(rp) as im:
                    d["w"], d["h"] = im.size
            except Exception:
                pass
        tex.append(d)
    r.update(tex_refs=len(texrefs), tex_missing_on_disk=missing, tex_files=len(tex), tex_file_bytes=sum(t["bytes"] for t in tex),
             tex_mem_bytes=sum(t.get("w", 0) * t.get("h", 0) * 4 for t in tex), tex_max_dim=max([max(t.get("w", 0), t.get("h", 0)) for t in tex] or [0]))
    try:
        bc = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        bb = bc.ComputeWorldBound(dp if dp else st.GetPseudoRoot()).ComputeAlignedRange()
        r["bbox_size"] = [round(float(x), 5) for x in bb.GetSize()]
    except Exception as e:
        r["bbox_err"] = str(e)[:100]
    print(json.dumps(r, default=str))


main()
