"""Run with the `bpy` module from PyPI:  python tests/test_scene_doctor.py"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.basename(ROOT).replace("-", "_")


def load():
    import importlib.util
    spec = importlib.util.spec_from_file_location(PKG, os.path.join(ROOT, "__init__.py"),
                                                  submodule_search_locations=[ROOT])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[PKG] = mod
    spec.loader.exec_module(mod)
    return mod


def build_broken_scene(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.mesh.primitive_cube_add()
    cube = bpy.context.active_object
    cube.scale = (2, -1, 1)
    bpy.ops.mesh.primitive_cylinder_add(location=(4, 0, 0))
    cyl = bpy.context.active_object                    # n-gon caps
    cyl.scale = (1, 1, 3)
    me = cyl.data
    me.vertices.add(1)                                  # loose vertex
    bpy.ops.mesh.primitive_plane_add(location=(8, 0, 0))
    dup = bpy.context.active_object
    twin = dup.copy()                                   # stacked duplicate
    scene.collection.objects.link(twin)
    dup.hide_set(True)                                  # hidden but renders

    mat = bpy.data.materials.new("Material")
    mat.use_nodes = True
    nt = mat.node_tree
    rough = nt.nodes.new("ShaderNodeTexImage")
    rough.image = bpy.data.images.new("rough", 16, 16)  # sRGB by default
    nt.links.new(rough.outputs["Color"], nt.nodes["Principled BSDF"].inputs["Roughness"])
    cube.data.materials.append(mat)
    cube.data.materials.append(None)                    # empty slot

    missing = bpy.data.images.new("gone", 4, 4)
    missing.source = "FILE"
    missing.filepath = "/nowhere/gone.png"
    missing.use_fake_user = True
    bpy.data.meshes.new("orphan")
    scene.render.resolution_percentage = 50
    return scene


def test_checks():
    import bpy
    mod = load()
    mod.register()
    scene = build_broken_scene(bpy)
    assert bpy.ops.scene_doctor.run() == {"FINISHED"}
    s = scene.scene_doctor
    found = {i.check for i in s.issues}
    expected = {"scale", "ngons", "loose", "duplicates", "visibility", "color_space", "material_slots",
                "missing_files", "orphans", "camera", "output", "names"}
    assert expected <= found, expected - found
    before = s.score
    print("score before", before, "issues", len(s.issues))

    assert bpy.ops.scene_doctor.fix_all() == {"FINISHED"}
    after = s.score
    print("score after", after)
    for i in s.issues:
        print(" ", i.severity, i.message)
    assert after > before
    assert bpy.data.images["rough"].colorspace_settings.name == "Non-Color"
    assert scene.render.resolution_percentage == 100
    assert min(bpy.data.objects["Cube"].scale) > 0
    left = {i.check for i in s.issues if i.fixable}
    assert not left, left

    out = os.path.join(tempfile.mkdtemp(), "r.html")
    assert bpy.ops.scene_doctor.html(filepath=out, open_after=False) == {"FINISHED"}
    assert "Scene Doctor" in open(out, encoding="utf-8").read()
    mod.unregister()
    print("ALL PASSED")


if __name__ == "__main__":
    test_checks()
