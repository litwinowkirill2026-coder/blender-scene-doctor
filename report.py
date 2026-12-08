"""Self-contained HTML report for Scene Doctor."""

import datetime
import html

import bpy

COLORS = {"ERROR": "#e5484d", "WARNING": "#f5a524", "INFO": "#3e9bff"}


def build(scene, issues, score: int, profile: str) -> str:
    name = bpy.path.basename(bpy.data.filepath) or "unsaved file"
    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = {k: sum(1 for i in issues if i.severity == k) for k in COLORS}
    grade = "#30a46c" if score >= 85 else "#f5a524" if score >= 60 else "#e5484d"
    rows = "\n".join(
        f"<tr><td><span class='sev' style='background:{COLORS[i.severity]}'>{i.severity}</span></td>"
        f"<td>{html.escape(i.message)}</td><td>{'yes' if i.fixable else ''}</td></tr>"
        for i in issues) or "<tr><td colspan='3'>No issues found.</td></tr>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Scene Doctor - {html.escape(name)}</title>
<style>
body{{font:15px/1.5 system-ui,sans-serif;background:#111214;color:#e8e8ea;margin:0;padding:40px}}
.wrap{{max-width:980px;margin:auto}}
h1{{font-size:28px;margin:0 0 4px}} .muted{{color:#8b8d98}}
.top{{display:flex;gap:24px;align-items:center;margin:28px 0}}
.score{{font-size:64px;font-weight:700;color:{grade};line-height:1}}
.pill{{padding:6px 12px;border-radius:999px;background:#1c1d21}}
table{{width:100%;border-collapse:collapse;background:#18191c;border-radius:12px;overflow:hidden}}
td,th{{padding:12px 14px;border-bottom:1px solid #26272b;text-align:left;vertical-align:top}}
th{{color:#8b8d98;font-weight:500;font-size:13px;text-transform:uppercase;letter-spacing:.04em}}
.sev{{font-size:11px;font-weight:700;padding:3px 8px;border-radius:6px;color:#111}}
</style></head><body><div class="wrap">
<h1>Scene Doctor</h1><div class="muted">{html.escape(name)} · scene “{html.escape(scene.name)}” ·
profile {profile} · {when} · Blender {bpy.app.version_string}</div>
<div class="top"><div class="score">{score}</div><div>
<span class="pill">{counts['ERROR']} errors</span> <span class="pill">{counts['WARNING']} warnings</span>
<span class="pill">{counts['INFO']} notes</span></div></div>
<table><tr><th>Severity</th><th>Issue</th><th>Auto-fix</th></tr>
{rows}
</table></div></body></html>"""
