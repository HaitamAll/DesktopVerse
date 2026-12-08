# DesktopVerse — Milestone 3: 3D Rendering Experiment

Status: **experiment complete, production integration deliberately deferred.**

This folder is isolated from the production application. `main.py`, `core/`,
`ui/` and all existing 2D character packs are unchanged. The production 2D
test suite still passes.

![Prototype window](prototype.png)

---

## 1. What was tested

Two rendering approaches were tested on Windows 11 with Python 3.14.6,
PySide6 6.12.1 and Panda3D 1.10.16:

| | A. Real-time 3D | B. Pre-rendered PNG sequence |
|---|---|---|
| Runtime | Panda3D renders each frame | Existing 2D sprite engine |
| Asset | GLB + `character.json` | PNG frames + `character.json` |
| Camera | Can rotate, zoom and reframe | Fixed at bake time |
| Scale / facing | Model scale, exact image mirror | Image scale, exact image mirror |
| Animation changes | Any mapped GLB clip at runtime | Only baked clips |
| Runtime dependency | Panda3D + GPU/OpenGL | No new dependency |
| First frame | ~0.6 s shader compile | Normal PNG load |
| Cost at 512² | ~5.8 ms CPU per character frame | ~0.03 ms per cached frame fetch |
| Memory (measured) | ~143 MB RSS | ~50 MB RSS, fresh process |
| Active GPU | ~2% of Intel UHD 630 | ~1% (Qt composition) |
| Distribution | Large native runtime | Small PNG pack |
| Dynamic effects | Possible later | Must be baked |

### Result

Both approaches work. The recommended first step is **A: real-time offscreen
Panda3D**, because it keeps the camera, scale, facing and animation set
data-driven and does not require a bake step for every change. It is fast
enough for one or two companions at 30 FPS on this machine. Four is borderline.

**B remains valuable** as a low-end or release fallback. The baker in this
folder produces a normal 2D pack that the existing engine accepts with zero
loader issues. Both paths fit the same renderer interface, so the choice can be
made per character or per machine later.

---

## 2. Architecture

### Chosen rendering path

```
PetEngine (behaviour, unchanged)
        │  frame_changed(QPixmap)
        ▼
CharacterRenderer protocol          experiments/render3d/renderer_interface.py
   ├── SpriteRenderer  ────────────► AssetManager (existing 2D cache)
   └── Panda3DRenderer ────────────► PandaScene
                                         │
                                         ├── Actor.pose(clip, frame)
                                         ├── one shared offscreen 512² buffer
                                         ├── framebuffer readback (BGRA)
                                         └── QImage (ARGB32, vertical flip)
```

`PetEngine` already separates behaviour from painting through
`frame_changed`. The protocol makes that seam explicit:

```python
load(character)
play(animation, restart=True)
set_time(seconds)
advance(seconds)
render(size, facing_left=False) -> QPixmap
set_scale(scale)
set_facing(facing_left)
release()
```

The 3D implementation does **not** use a native OpenGL child window. It renders
to a transparent offscreen Panda3D buffer and converts the result to a QImage.
That keeps the existing transparent `PetWindow`, QPixmap lifecycle and
`frame_changed` signal unchanged. Native window embedding was not needed and
would have added a much larger platform-specific risk.

### Shared engine details

- One process-wide `ShowBase` and one 512² offscreen buffer.
- Each character owns a scene root. Before one character renders, the other
  roots are hidden. This avoids one GL context per pet.
- Animation is sampled with `Actor.pose` from a caller-supplied time. There is
  no hidden Panda task loop, so a Qt timer, bake job or test can drive it.
- Framebuffer bytes are BGRA and bottom-up. `QImage.Format_ARGB32` plus a
  vertical flip is pixel-identical to Panda's PNG capture.
- The camera uses the pack's authoring scale for distance. User scale is applied
  after framing, so scaling really changes the visible size.
- `release()` removes the actor, its lights and its root.

### Important integration constraint

**Qt must be imported before Panda3D on this Windows build.** Importing
`PySide6.QtGui` after any Panda3D module segfaults at import time. The
production app already imports Qt first; the prototype and tests preserve that
order. Any future integration must do the same, or run 3D in a separate
process.

---

## 3. Prototype

Run from the project folder:

```bash
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
    experiments/render3d/prototype.py
```

The window shows a checkerboard so transparency is visible. Controls:

- animation: idle / walk / run
- play / pause
- speed (0.25×–2.0×)
- character scale (50%–200%)
- camera yaw (−180°–180°)
- camera distance (60%–250%)
- face left
- live FPS, frame time, clip time, canvas size, startup time

The smoke test runs without opening a visible window:

```bash
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
    experiments/render3d/prototype.py --smoke-test
```

It produced a 512×512 frame at 33.9 FPS with 4.56 ms render time and corner
alpha 0.

---

## 4. Measurements

Machine: Intel Core i7-class CPU, 8 logical processors, Intel UHD 630 (the
adapter Panda3D selected) and NVIDIA GTX 1650 (idle during these tests).
Panda3D reported OpenGL 4.6, Intel driver `27.20.100.9168`.

Method:

- 3D buffer: 512×512, transparent, one character rendered after another in one
  GL context.
- Each character advances at 30 FPS in the paced run, with sleep between ticks.
- CPU is process CPU time divided by wall time. **100% means one full CPU
  core**, not the whole machine.
- GPU is Windows `GPU Engine(*)\Utilization Percentage` filtered to the
  benchmark process and `engtype_3d`, sampled once per second. NVIDIA
  `nvidia-smi` stayed at 0% because Panda3D used the Intel adapter.
- Results: `results/benchmark.json`.

### Live 3D — maximum throughput

| Characters | Character FPS | CPU (one core = 100%) | p50 frame | p95 frame | Intel GPU | RSS |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 158.5 | 90.0% | 5.93 ms | 6.90 ms | 1.8% | 145 MB |
| 2 | 83.1 | 94.0% | 5.93 ms | 6.89 ms | 2.1% | 145 MB |
| 4 | 42.5 | 98.1% | 5.80 ms | 6.74 ms | 2.3% | 143 MB |

Maximum throughput saturates one core. Adding companions divides the available
frame rate: about 158, 83 and 42 character frames per second.

### Live 3D — paced to 30 FPS per companion

| Characters | Achieved FPS | CPU (one core = 100%) | p50 frame | p95 frame | Intel GPU |
|---:|---:|---:|---:|---:|---:|
| 1 | 30.0 | 21.4% | 5.81 ms | 7.12 ms | 1.8% |
| 2 | 30.0 | 39.6% | 5.72 ms | 6.75 ms | 1.6% |
| 4 | 28.9 | 69.5% | 5.82 ms | 6.99 ms | 1.6% |

One and two companions hold 30 FPS comfortably. Four companions are at the
edge: they average 28.9 FPS and use about 70% of one core. The GPU is not the
limit; CPU posing, rendering and readback are.

Startup cost: Panda3D engine creation ~0.33 s. The first rendered frame pays
about 0.6 s more for shader compilation; later frames are ~5.8 ms.

### Baked 2D — existing sprite engine

| Characters | CPU at max loop | Frame fetch p50 | Frame fetch p95 |
|---:|---:|---:|---:|
| 1 | ~100% of a saturated loop | 30.1 µs | 42.5 µs |
| 2 | ~100% of a saturated loop | 30.5 µs | 44.6 µs |
| 4 | ~100% of a saturated loop | 30.2 µs | 44.2 µs |

These are **cache-hit frame fetches**, not window paint. The loop is too fast to
represent real display rates; the meaningful result is that a 2D frame fetch is
about 30 µs, versus 5.8 ms for a live 3D frame. A fresh 2D process measured
49.9 MB RSS. At a real 6–12 FPS clip, 2D CPU cost is negligible.

### Bake results

`bake.py` rendered the Fox clips at 12 FPS and 256×256:

- idle: 41 frames
- walk: 9 frames
- run: 14 frames
- 64 frames total, 1.4 MB, about 2.0 s of bake time
- one common crop and scale for every frame, so clips do not jump in size
- the existing `CharacterLoader` accepts the pack with **0 issues**

---

## 5. Character pack format

The experimental format is `desktopverse-3d`, version 1. It is data-only and
maps abstract DesktopVerse animation names to whatever clips a GLB actually
contains. Rig names are never assumed.

```text
characters/fantasy/shadow_ninja/
    character.json
    model.glb
    preview.png
    LICENSE.txt
```

```json
{
  "format": "desktopverse-3d",
  "version": 1,
  "id": "experiment_fox",
  "name": "Fox",
  "universe": "Experiments",
  "character_version": "1.0.0",
  "model": "model.glb",
  "preview": "preview.png",
  "default_animation": "idle",
  "scale": 1.0,
  "camera": {"fov": 38, "distance": 2.0, "height": 0.18, "yaw": 35},
  "animations": {
    "idle": {"clip": "Survey", "fps": 24, "loop": true},
    "walk": {"clip": "Walk", "fps": 24, "loop": true},
    "run":  {"clip": "Run",  "fps": 24, "loop": true}
  },
  "effects": [],
  "license": {
    "type": "CC0-1.0 (model); CC-BY-4.0 (rigging, animation and conversion)",
    "file": "LICENSE.txt",
    "source": "https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/Fox",
    "attribution": "PixelMannen, tomkranis, AsoboStudio and scurest"
  }
}
```

Validation rejects:

- wrong format or version
- missing `id`, `name`, model, animations, default animation or license fields
- model, preview or license paths that escape the pack folder
- empty animation mappings, empty clip names, invalid FPS or loop values
- a `default_animation` that is not mapped

`effects` is parsed and stored but **not implemented**. Unknown pack fields are
ignored.

The working example is `packs/fox/`. Its GLB is included with full attribution
in `LICENSE.txt`.

---

## 6. Tests

### Production 2D suite

```bash
.venv/Scripts/python.exe -m unittest discover -s tests -t . -v
```

Result: **103 tests, all OK**. This is the original 95-test suite plus 8 new
pack-format tests. No existing 2D pack, animation, window, controller or
settings test changed.

### Isolated 3D suite

```bash
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
    -m unittest discover -s experiments/render3d/tests -t . -v
```

Result: **9 tests, all OK**, covering:

- pack animation-name mapping to real clips
- transparent frame output with non-empty character pixels
- animation switching changes pixels
- scale changes the silhouette
- facing mirrors the exact image
- release rejects further rendering
- a missing GLB clip fails with the available clip list
- `SpriteRenderer` wraps the existing 2D engine
- `Panda3DRenderer` loads, plays, renders and releases
- the baked pack loads with zero issues

---

## 7. Known limitations

1. **Qt import order.** Qt must load before Panda3D. Reversing it segfaults in
   this environment. This is documented and preserved, but it is fragile.
2. **One engine per process.** There is one `ShowBase` and one offscreen
   buffer. Multiple companions render one after another. Native multi-context
   rendering was not tested.
3. **CPU readback is the cost.** A 512² transparent frame costs about 5.8 ms.
   Four companions at 30 FPS are borderline (28.9 FPS). A 256² buffer, a lower
   update rate, or baking would be needed for larger groups or weaker CPUs.
4. **First-frame stall.** Shader compilation adds about 0.6 s to the first
   frame. The prototype pays it before showing the window.
5. **GLB skeletons are not universal.** RobotExpressive is included as a
   documented failure case. Its two skins share skeleton root node 2;
   `panda3d-gltf` 1.3.0 raises `KeyError: 0` because `characters[0]` is never
   populated. It was not patched or forked. Fox works because it has one skin.
6. **Transparency is verified offscreen.** Alpha is 0 at the corners and the
   prototype shows it over a checkerboard. Live Windows desktop composition
   through `PetWindow` has not been visually tested.
7. **No production integration.** `PetEngine` still calls `AssetManager`
   directly. The renderer protocol is a proposed seam, not a merged feature.
   There is no library UI, installer support, feature flag or settings entry
   for 3D packs.
8. **No effects, shadows, PBR, events or root motion.** The format reserves
   `effects`, but the renderer ignores it. Animation layers, per-frame events
   and palette variants are 2D-only.
9. **Baking freezes presentation.** A baked pack cannot change camera angle,
   lighting, outfit or clip set at runtime. It costs disk space and a rebake
   for every change. Its camera is fixed; only image scale and mirroring remain.
10. **GPU measurement is adapter-specific.** Panda3D chose the Intel UHD 630,
    so `nvidia-smi` showed 0%. Intel counters sampled once per second and can
    miss short bursts. The result means "the GPU is not the bottleneck here",
    not a general GPU benchmark.
11. **Windows only.** No macOS or Linux test was done. The offscreen path uses
    WGL.
12. **Pack format is experimental.** It has no marketplace, signature or
    migration policy yet. A 3D pack can still be malicious or broken; only the
    manifest paths and fields are validated.

---

## 8. Integration plan (not done in this milestone)

1. Add a `renderer` choice to the character model: `sprite` or `panda3d`.
2. Inject a `CharacterRenderer` into `PetEngine` behind a feature flag. Keep
   `AssetManager` as the default path.
3. Add a process-wide 3D scene manager. Cap the number of live 3D companions
   (2 comfortable, 4 borderline at 512²) or render them at 256².
4. Release scenes when a companion is removed or hidden, and on application
   exit. Test the release path with the real `PetManager` lifecycle.
5. Add a library badge, license display and 3D pack installer validation.
6. Add a desktop-composition test with a real transparent `PetWindow`, not only
   offscreen images.
7. If more companions are needed, use the existing baker for a 2D fallback and
   keep the same renderer protocol. The user should not see a different
   behaviour model.

Until those checks pass, the experimental renderer stays out of the production
application.

---

## 9. Files

| Path | Purpose |
|---|---|
| `pack3d.py` | Validated `desktopverse-3d` manifest loader |
| `panda_scene.py` | Shared offscreen Panda3D scene, clips, camera, capture, release |
| `renderer_interface.py` | Protocol plus 2D `SpriteRenderer` and 3D adapter |
| `prototype.py` | PySide6 prototype window and smoke test |
| `bake.py` | Offline GLB → 2D PNG pack baker |
| `benchmark.py` | CPU, RSS and GPU benchmark |
| `gpu_counter.ps1` | Active-Intel-GPU sampler for one process |
| `packs/fox/` | Working 3D Fox pack |
| `baked/fox/` | Working baked 2D Fox pack |
| `results/benchmark.json` | Raw measured data |
| `tests/test_render3d.py` | 9 isolated 3D/adapter tests |
| `../../tests/test_pack3d_format.py` | 8 pack-format tests in the production suite |
| `assets/Fox/`, `assets/RobotExpressive/` | Source models and licenses |
| `probe_*.py` | Feasibility probes kept for reproduction |

### Commands

```bash
# prototype
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe experiments/render3d/prototype.py

# bake a 3D pack to 2D
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe experiments/render3d/bake.py

# benchmark live 3D and baked 2D
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe experiments/render3d/benchmark.py --seconds 3

# all 2D + pack tests
.venv/Scripts/python.exe -m unittest discover -s tests -t . -v

# 3D tests
PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe -m unittest discover -s experiments/render3d/tests -t . -v
```

### Assets and licenses

- Fox: model by PixelMannen (CC0); rigging and animation by tomkranis
  (CC-BY-4.0); glTF conversion by @AsoboStudio and @scurest (CC-BY-4.0).
  Full text in `packs/fox/LICENSE.txt`.
- RobotExpressive: CC0, kept only as the documented multi-skin incompatibility
  case. It is not used by the renderer.
