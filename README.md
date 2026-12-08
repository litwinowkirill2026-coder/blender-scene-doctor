# Scene Doctor

[![CI](https://github.com/litwinowkirill2026-coder/blender-scene-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/litwinowkirill2026-coder/blender-scene-doctor/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/litwinowkirill2026-coder/blender-scene-doctor)](https://github.com/litwinowkirill2026-coder/blender-scene-doctor/releases/latest) ![Blender 4.4+](https://img.shields.io/badge/Blender-4.4%2B-orange)

**A pre-flight check for renders and exports: a 0–100 health score, plain-language issues, one-click fixes and a shareable HTML report.**

| Before | After *Fix All* |
|---|---|
| ![Report before fixes](docs/report_before.png) | ![Report after fixes](docs/report_after.png) |

Most broken renders and rejected exports come from the same dozen mistakes: a missing texture, a negative scale, a roughness map read as sRGB, an object hidden in the viewport that still renders. Scene Doctor finds them before the farm or the developer does.

## Checks

| Check | Severity | Auto-fix |
|---|---|---|
| Missing texture files | error | — |
| Negative scale (inverted normals in engines) | error | apply scale |
| Unapplied scale | warning | apply scale (skips shared meshes) |
| Roughness / normal / metal maps read as sRGB, albedo as Non-Color | warning | set the right colour space |
| Empty material slots | warning | remove unused empty slots, remap faces |
| Loose vertices and edges | warning | delete |
| Stacked duplicate objects (z-fighting, double cost) | warning | — |
| Hidden in viewport but renders, and the reverse | warning / info | — |
| Modifiers that differ between viewport and render | info | — |
| No active camera | error | pick the scene camera |
| Resolution below 100 %, default output path | warning | resolution to 100 % |
| N-gons (export profile) | warning | — |
| Heavy meshes over a threshold | info | — |
| Absolute file paths | info | make relative |
| Unused data-blocks | info | purge |
| Default names like `Cube.001` (export profile) | info | — |

Colour-space detection follows the node graph: it looks at which socket each image feeds, including inside node groups, not at the file name.

## Profiles

- **Before Render**: what matters for final frames.
- **Before Export**: engines, the web and handing files to developers.
- **Everything**: every check.

## Install

Blender 4.4 or newer (tested on 5.3). Download the ZIP from [Releases](../../releases/latest), then *Edit → Preferences → Get Extensions → ⌄ → Install from Disk…*

## Usage

*N-panel → Scene Doctor → Check*. Click the select icon to select the affected objects, the wrench to fix one issue, or **Fix All** to apply every safe fix in one undo step. **HTML Report** saves a self-contained page next to the .blend ([example](docs/example_report.html)).

## Extending

A check is one decorated function. The UI, score and report pick it up automatically:

```python
@check("my_check", "Lights without shadows", profiles=("RENDER",))
def _no_shadow(scene):
    bad = [o.name for o in scene.objects if o.type == "LIGHT" and not o.data.use_shadow]
    return [Issue("my_check", WARNING, f"Lights without shadows: {', '.join(bad)}", bad, fixable=True)] if bad else []

@fixer("my_check")
def _fix(scene, targets):
    for n in targets:
        bpy.data.objects[n].data.use_shadow = True
    return len(targets)
```

## Tests

```bash
pip install bpy==5.3.0
python tests/test_scene_doctor.py
```

The test builds a deliberately broken scene, checks that every expected issue is found, runs *Fix All* and verifies the fixes, including that face material assignments survive slot removal.

## По-русски

Проверка сцены перед рендером или передачей модели. Аддон ставит оценку от 0 до 100 и простыми словами пишет, что не так: потерянные текстуры, отрицательный масштаб, карты шероховатости в sRGB, скрытые объекты, которые попадут в рендер. Безопасные вещи исправляет в один клик и сохраняет HTML-отчёт.

## License

GPL-3.0-or-later © 2026 Kirill Litvinov
