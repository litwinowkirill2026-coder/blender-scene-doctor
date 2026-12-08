"""Scene Doctor checks.

Every check is a small function that inspects the file and returns issues;
checks that can be repaired safely also register a fixer. Adding a check is
one decorated function - the UI, the score and the HTML report pick it up.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Callable

import bmesh
import bpy

ERROR, WARNING, INFO = "ERROR", "WARNING", "INFO"
PENALTY = {ERROR: 15, WARNING: 5, INFO: 1}


@dataclass
class Issue:
    check: str
    severity: str
    message: str
    targets: list = field(default_factory=list)
    fixable: bool = False


@dataclass
class Check:
    id: str
    title: str
    profiles: set
    run: Callable
    fix: Callable | None = None


REGISTRY: dict[str, Check] = {}


def check(id, title, profiles=("RENDER", "EXPORT")):
    def deco(fn):
        REGISTRY[id] = Check(id, title, set(profiles), fn)
        return fn
    return deco


def fixer(id):
    def deco(fn):
        REGISTRY[id].fix = fn
        return fn
    return deco


def _meshes(scene):
    return [o for o in scene.objects if o.type == "MESH" and o.data is not None]


def _names(items, limit=6):
    items = list(items)
    s = ", ".join(items[:limit])
    return s + (f" and {len(items) - limit} more" if len(items) > limit else "")


# --------------------------------------------------------------- files

@check("missing_files", "Missing texture files")
def _missing_files(scene):
    bad = [img.name for img in bpy.data.images
           if img.source in {"FILE", "SEQUENCE", "TILED"} and img.packed_file is None and img.filepath
           and not os.path.exists(bpy.path.abspath(img.filepath))]
    if bad:
        return [Issue("missing_files", ERROR, f"{len(bad)} image(s) point to files that do not exist: {_names(bad)}",
                      bad)]
    return []


@check("absolute_paths", "Absolute file paths")
def _absolute_paths(scene):
    bad = [img.name for img in bpy.data.images
           if img.packed_file is None and img.filepath and not img.filepath.startswith("//")
           and img.source == "FILE"]
    if bad:
        return [Issue("absolute_paths", INFO,
                      f"{len(bad)} image(s) use absolute paths and break when the project moves: {_names(bad)}",
                      bad, fixable=bool(bpy.data.filepath))]
    return []


@fixer("absolute_paths")
def _fix_absolute_paths(scene, targets):
    if not bpy.data.filepath:
        return 0
    n = 0
    for name in targets:
        img = bpy.data.images.get(name)
        if img is None:
            continue
        try:
            img.filepath = bpy.path.relpath(img.filepath)
            n += 1
        except ValueError:  # different drive on Windows
            pass
    return n


# --------------------------------------------------------------- transforms

@check("scale", "Unapplied or negative scale")
def _scale(scene):
    neg, unapplied = [], []
    for o in _meshes(scene):
        s = o.scale
        if min(s) < 0:
            neg.append(o.name)
        elif any(abs(c - 1.0) > 1e-4 for c in s):
            unapplied.append(o.name)
    out = []
    if neg:
        out.append(Issue("scale", ERROR,
                         f"{len(neg)} object(s) have negative scale (inverted normals in engines and on the web): "
                         f"{_names(neg)}", neg, fixable=True))
    if unapplied:
        out.append(Issue("scale", WARNING,
                         f"{len(unapplied)} object(s) have unapplied scale (bevels, physics and UVs behave oddly): "
                         f"{_names(unapplied)}", unapplied, fixable=True))
    return out


@fixer("scale")
def _fix_scale(scene, targets):
    objs = [bpy.data.objects[n] for n in targets if n in bpy.data.objects]
    objs = [o for o in objs if o.data.users == 1]  # never bake into shared meshes
    if not objs:
        return 0
    with bpy.context.temp_override(selected_objects=objs, selected_editable_objects=objs, active_object=objs[0]):
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return len(objs)


# --------------------------------------------------------------- geometry

@check("ngons", "N-gons", profiles=("EXPORT",))
def _ngons(scene):
    hits = []
    for o in _meshes(scene):
        n = sum(1 for p in o.data.polygons if p.loop_total > 4)
        if n:
            hits.append((o.name, n))
    if hits:
        total = sum(n for _, n in hits)
        return [Issue("ngons", WARNING,
                      f"{total} n-gon(s) in {len(hits)} object(s); engines triangulate them unpredictably: "
                      f"{_names(f'{a} ({b})' for a, b in hits)}", [a for a, _ in hits])]
    return []


@check("loose", "Loose vertices and edges")
def _loose(scene):
    hits = []
    for o in _meshes(scene):
        me = o.data
        used = set()
        for e in me.edges:
            used.update(e.vertices)
        loose_v = len(me.vertices) - len(used)
        face_edges = {ek for p in me.polygons for ek in p.edge_keys}
        loose_e = sum(1 for e in me.edges if e.key not in face_edges)
        if loose_v or loose_e:
            hits.append(o.name)
    if hits:
        return [Issue("loose", WARNING, f"Loose vertices or edges in {len(hits)} object(s): {_names(hits)}",
                      hits, fixable=True)]
    return []


@fixer("loose")
def _fix_loose(scene, targets):
    n = 0
    for name in targets:
        o = bpy.data.objects.get(name)
        if o is None or o.type != "MESH":
            continue
        bm = bmesh.new()
        bm.from_mesh(o.data)
        edges = [e for e in bm.edges if not e.link_faces]
        bmesh.ops.delete(bm, geom=edges, context="EDGES")
        verts = [v for v in bm.verts if not v.link_edges]
        bmesh.ops.delete(bm, geom=verts, context="VERTS")
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()
        n += 1
    return n


@check("duplicates", "Stacked duplicate objects")
def _duplicates(scene):
    seen, dups = {}, []
    for o in _meshes(scene):
        key = (o.data.name, tuple(round(v, 4) for row in o.matrix_world for v in row))
        if key in seen:
            dups.append(o.name)
        else:
            seen[key] = o.name
    if dups:
        return [Issue("duplicates", WARNING,
                      f"{len(dups)} object(s) sit exactly on top of an identical copy (z-fighting, double cost): "
                      f"{_names(dups)}", dups)]
    return []


@check("heavy", "Heavy meshes")
def _heavy(scene):
    limit = scene.scene_doctor.heavy_tris
    hits = []
    for o in _meshes(scene):
        tris = sum(p.loop_total - 2 for p in o.data.polygons)
        if tris > limit:
            hits.append(f"{o.name} ({tris:,})")
    if hits:
        return [Issue("heavy", INFO, f"Over {limit:,} triangles: {_names(hits)}",
                      [h.split(" (")[0] for h in hits])]
    return []


# --------------------------------------------------------------- materials

NON_COLOR_INPUTS = {"Roughness", "Metallic", "Normal", "Specular IOR Level", "Alpha", "Coat Roughness",
                    "Transmission Weight", "Subsurface Weight", "Anisotropic", "IOR"}


def _image_links(tree, out):
    for link in tree.links:
        node = link.from_node
        if node.type != "TEX_IMAGE" or node.image is None or link.from_socket.name != "Color":
            continue
        to = link.to_node
        if to.type in {"NORMAL_MAP", "BUMP", "DISPLACEMENT"} or link.to_socket.name in NON_COLOR_INPUTS:
            out.setdefault(node.image.name, set()).add("data")
        elif link.to_socket.name in {"Base Color", "Emission Color", "Color"}:
            out.setdefault(node.image.name, set()).add("color")
    for node in tree.nodes:
        if node.type == "GROUP" and node.node_tree is not None:
            _image_links(node.node_tree, out)


def _image_roles():
    roles = {}
    for mat in bpy.data.materials:
        if mat.use_nodes and mat.node_tree is not None:
            _image_links(mat.node_tree, roles)
    return roles


@check("color_space", "Texture colour spaces")
def _color_space(scene):
    wrong_data, wrong_color = [], []
    for name, roles in _image_roles().items():
        cs = bpy.data.images[name].colorspace_settings.name
        if roles == {"data"} and cs != "Non-Color":
            wrong_data.append(name)
        elif roles == {"color"} and cs == "Non-Color":
            wrong_color.append(name)
    out = []
    if wrong_data:
        out.append(Issue("color_space", WARNING,
                         f"Roughness/normal/metal maps read as sRGB (wrong shading): {_names(wrong_data)}",
                         wrong_data, fixable=True))
    if wrong_color:
        out.append(Issue("color_space", WARNING,
                         f"Colour textures set to Non-Color (washed-out albedo): {_names(wrong_color)}",
                         wrong_color, fixable=True))
    return out


@fixer("color_space")
def _fix_color_space(scene, targets):
    roles = _image_roles()
    n = 0
    for name in targets:
        img = bpy.data.images.get(name)
        if img is None:
            continue
        img.colorspace_settings.name = "Non-Color" if roles.get(name) == {"data"} else "sRGB"
        n += 1
    return n


@check("material_slots", "Empty material slots")
def _material_slots(scene):
    empty, none = [], []
    for o in _meshes(scene):
        if not o.material_slots:
            none.append(o.name)
        elif any(s.material is None for s in o.material_slots):
            empty.append(o.name)
    out = []
    if empty:
        out.append(Issue("material_slots", WARNING, f"Empty material slots (render pink or grey): {_names(empty)}",
                         empty, fixable=True))
    if none:
        out.append(Issue("material_slots", INFO, f"{len(none)} mesh(es) without any material: {_names(none)}", none))
    return out


@fixer("material_slots")
def _fix_material_slots(scene, targets):
    """Remove empty slots that no face uses, remapping face material indices."""
    import numpy as np
    n = 0
    for name in targets:
        o = bpy.data.objects.get(name)
        if o is None or o.type != "MESH" or o.data.users > 1:
            continue
        me = o.data
        idx = np.zeros(len(me.polygons), dtype=np.int32)
        me.polygons.foreach_get("material_index", idx)
        used = set(np.unique(idx).tolist())
        for i in reversed(range(len(o.material_slots))):
            if o.material_slots[i].material is not None or i in used:
                continue
            idx[idx > i] -= 1
            me.materials.pop(index=i)
            used = {u - 1 if u > i else u for u in used}
            n += 1
        me.polygons.foreach_set("material_index", idx)
        me.update()
    return n


# --------------------------------------------------------------- scene / render

@check("visibility", "Viewport vs render visibility")
def _visibility(scene):
    hidden_but_render = [o.name for o in scene.objects if o.hide_get() and not o.hide_render]
    shown_not_render = [o.name for o in scene.objects
                        if o.type == "MESH" and not o.hide_get() and o.hide_render]
    out = []
    if hidden_but_render:
        out.append(Issue("visibility", WARNING,
                         f"Hidden in the viewport but WILL render: {_names(hidden_but_render)}", hidden_but_render))
    if shown_not_render:
        out.append(Issue("visibility", INFO, f"Visible in the viewport but disabled in render: "
                                             f"{_names(shown_not_render)}", shown_not_render))
    return out


@check("modifiers", "Modifier viewport/render mismatch")
def _modifiers(scene):
    hits = [f"{o.name}/{m.name}" for o in scene.objects for m in getattr(o, "modifiers", [])
            if m.show_viewport != m.show_render]
    if hits:
        return [Issue("modifiers", INFO, f"Modifiers that differ between viewport and render: {_names(hits)}",
                      [h.split("/")[0] for h in hits])]
    return []


@check("camera", "Active camera", profiles=("RENDER",))
def _camera(scene):
    if scene.camera is None:
        has = any(o.type == "CAMERA" for o in scene.objects)
        return [Issue("camera", ERROR, "The scene has no active camera", [], fixable=has)]
    return []


@fixer("camera")
def _fix_camera(scene, targets):
    cams = [o for o in scene.objects if o.type == "CAMERA"]
    if cams:
        scene.camera = cams[0]
        return 1
    return 0


@check("output", "Render output settings", profiles=("RENDER",))
def _output(scene):
    out = []
    r = scene.render
    if r.resolution_percentage != 100:
        out.append(Issue("output", WARNING, f"Resolution is at {r.resolution_percentage}%: the final frames "
                                            "will be smaller than set", [], fixable=True))
    if r.filepath in ("", "/tmp/", "/tmp\\", "//"):
        out.append(Issue("output", WARNING, f"Output path is the default '{r.filepath}': animation frames "
                                            "may be lost", []))
    return out


@fixer("output")
def _fix_output(scene, targets):
    scene.render.resolution_percentage = 100
    return 1


# --------------------------------------------------------------- housekeeping

@check("orphans", "Unused data")
def _orphans(scene):
    n = sum(1 for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.node_groups)
            for d in coll if d.users == 0)
    if n:
        return [Issue("orphans", INFO, f"{n} unused data-block(s) bloat the file", [], fixable=True)]
    return []


@fixer("orphans")
def _fix_orphans(scene, targets):
    return bpy.data.orphans_purge(do_local_ids=True, do_linked_ids=False, do_recursive=True) or 0


DEFAULT_NAME = re.compile(r"^(Cube|Sphere|Cylinder|Plane|Cone|Torus|Circle|Icosphere|Suzanne|Material|Empty|Mesh"
                          r"|BezierCurve|NurbsPath|Text)(\.\d{3})?$")


@check("names", "Default names", profiles=("EXPORT",))
def _names_check(scene):
    hits = [o.name for o in scene.objects if DEFAULT_NAME.match(o.name)]
    hits += [m.name for m in bpy.data.materials if DEFAULT_NAME.match(m.name) and m.users]
    if hits:
        return [Issue("names", INFO, f"Default names make the hierarchy unreadable downstream: {_names(hits)}",
                      hits)]
    return []


# --------------------------------------------------------------- run

def run_all(scene, profile: str) -> list:
    issues = []
    for c in REGISTRY.values():
        if profile != "ALL" and profile not in c.profiles:
            continue
        issues.extend(c.run(scene))
    order = {ERROR: 0, WARNING: 1, INFO: 2}
    issues.sort(key=lambda i: order[i.severity])
    return issues


def score(issues) -> int:
    return max(0, 100 - sum(PENALTY[i.severity] for i in issues))


def fix(scene, issue_check: str, targets) -> int:
    c = REGISTRY.get(issue_check)
    if c is None or c.fix is None:
        return 0
    return c.fix(scene, list(targets))
