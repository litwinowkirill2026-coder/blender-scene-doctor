"""Scene Doctor - a pre-flight check for renders and exports.

Run it before you send a render to the farm or a model to a developer. It
scores the file from 0 to 100, lists what is wrong in plain words, fixes the
safe things in one click and writes a shareable HTML report.
"""

import os

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, IntProperty,
                       PointerProperty, StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList

from . import checks, report

ICONS = {"ERROR": "CANCEL", "WARNING": "ERROR", "INFO": "INFO"}


class SDOC_PG_issue(PropertyGroup):
    check: StringProperty()
    severity: StringProperty()
    message: StringProperty()
    targets: StringProperty()  # names joined with \x1f
    fixable: BoolProperty()


class SDOC_PG_settings(PropertyGroup):
    profile: EnumProperty(
        name="Profile",
        items=[("RENDER", "Before Render", "Checks that matter for final frames"),
               ("EXPORT", "Before Export", "Checks for game engines, the web and handing files to developers"),
               ("ALL", "Everything", "Run every check")],
        default="ALL")
    heavy_tris: IntProperty(name="Heavy Mesh", description="Flag meshes above this many triangles",
                            default=1_000_000, min=1000)
    issues: CollectionProperty(type=SDOC_PG_issue)
    index: IntProperty()
    score: IntProperty(default=-1)


def _store(scene, issues):
    s = scene.scene_doctor
    s.issues.clear()
    for i in issues:
        item = s.issues.add()
        item.check, item.severity, item.message = i.check, i.severity, i.message
        item.targets = "\x1f".join(i.targets)
        item.fixable = i.fixable and checks.REGISTRY[i.check].fix is not None
    s.score = checks.score(issues)


def _rerun(scene):
    issues = checks.run_all(scene, scene.scene_doctor.profile)
    _store(scene, issues)
    return issues


class SDOC_OT_run(Operator):
    """Check the scene"""

    bl_idname = "scene_doctor.run"
    bl_label = "Check Scene"

    def execute(self, context):
        issues = _rerun(context.scene)
        self.report({"INFO"}, f"Score {context.scene.scene_doctor.score}/100, {len(issues)} issue(s)")
        return {"FINISHED"}


class SDOC_OT_fix(Operator):
    """Fix this issue automatically"""

    bl_idname = "scene_doctor.fix"
    bl_label = "Fix"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty()

    def execute(self, context):
        s = context.scene.scene_doctor
        if not 0 <= self.index < len(s.issues):
            return {"CANCELLED"}
        item = s.issues[self.index]
        n = checks.fix(context.scene, item.check, [t for t in item.targets.split("\x1f") if t])
        _rerun(context.scene)
        self.report({"INFO"}, f"Fixed {n} item(s)")
        return {"FINISHED"}


class SDOC_OT_fix_all(Operator):
    """Apply every safe automatic fix"""

    bl_idname = "scene_doctor.fix_all"
    bl_label = "Fix All"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        total = 0
        for item in list(scene.scene_doctor.issues):
            if item.fixable:
                total += checks.fix(scene, item.check, [t for t in item.targets.split("\x1f") if t])
        _rerun(scene)
        self.report({"INFO"}, f"Fixed {total} item(s), score now {scene.scene_doctor.score}/100")
        return {"FINISHED"}


class SDOC_OT_select(Operator):
    """Select the objects this issue is about"""

    bl_idname = "scene_doctor.select"
    bl_label = "Select"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty()

    def execute(self, context):
        item = context.scene.scene_doctor.issues[self.index]
        names = set(item.targets.split("\x1f"))
        objs = [o for o in context.view_layer.objects if o.name in names]
        if not objs:
            self.report({"INFO"}, "This issue is not about objects")
            return {"CANCELLED"}
        for o in context.view_layer.objects:
            o.select_set(o.name in names)
        context.view_layer.objects.active = objs[0]
        return {"FINISHED"}


class SDOC_OT_html(Operator):
    """Save an HTML report next to the .blend file"""

    bl_idname = "scene_doctor.html"
    bl_label = "HTML Report"

    filepath: StringProperty(subtype="FILE_PATH")
    open_after: BoolProperty(default=True)

    def execute(self, context):
        scene = context.scene
        issues = _rerun(scene)
        path = self.filepath
        if not path:
            base = bpy.path.abspath("//") if bpy.data.filepath else bpy.app.tempdir
            stem = bpy.path.display_name_from_filepath(bpy.data.filepath) or "scene"
            path = os.path.join(base, f"{stem}_scene_doctor.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(report.build(scene, issues, scene.scene_doctor.score, scene.scene_doctor.profile))
        if self.open_after and not bpy.app.background:
            bpy.ops.wm.url_open(url="file://" + path.replace("\\", "/"))
        self.report({"INFO"}, f"Report saved: {path}")
        return {"FINISHED"}


class SDOC_UL_issues(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=item.message, icon=ICONS.get(item.severity, "DOT"))
        if item.targets:
            op = row.operator("scene_doctor.select", text="", icon="RESTRICT_SELECT_OFF", emboss=False)
            op.index = index
        if item.fixable:
            op = row.operator("scene_doctor.fix", text="", icon="MODIFIER", emboss=False)
            op.index = index


class SDOC_PT_main(Panel):
    bl_label = "Scene Doctor"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Scene Doctor"

    def draw(self, context):
        layout = self.layout
        if context.scene is None:
            return
        s = context.scene.scene_doctor
        row = layout.row(align=True)
        row.prop(s, "profile", text="")
        row.operator("scene_doctor.run", icon="VIEWZOOM", text="Check")

        if s.score >= 0:
            box = layout.box()
            row = box.row()
            icon = "CHECKMARK" if s.score >= 85 else "ERROR" if s.score >= 60 else "CANCEL"
            row.label(text=f"Health {s.score} / 100", icon=icon)
            counts = {k: sum(1 for i in s.issues if i.severity == k) for k in ICONS}
            row.label(text=f"{counts['ERROR']} E · {counts['WARNING']} W · {counts['INFO']} i")
            layout.template_list("SDOC_UL_issues", "", s, "issues", s, "index", rows=6)
            if 0 <= s.index < len(s.issues):
                col = layout.column(align=True)
                for line in _wrap(s.issues[s.index].message, 48):
                    col.label(text=line)
            row = layout.row(align=True)
            row.operator("scene_doctor.fix_all", icon="MODIFIER")
            row.operator("scene_doctor.html", icon="FILE_TEXT")
        layout.prop(s, "heavy_tris")


def _wrap(text, width):
    words, line, out = text.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > width:
            out.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        out.append(line)
    return out


classes = (SDOC_PG_issue, SDOC_PG_settings, SDOC_OT_run, SDOC_OT_fix, SDOC_OT_fix_all, SDOC_OT_select,
           SDOC_OT_html, SDOC_UL_issues, SDOC_PT_main)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.scene_doctor = PointerProperty(type=SDOC_PG_settings)


def unregister():
    del bpy.types.Scene.scene_doctor
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
