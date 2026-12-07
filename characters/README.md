# Character packs

A character pack is a folder of data. DesktopVerse discovers it at startup and
creates a companion from it. **You never edit Python to add a character.**

The bundled `original/mochi` pack is a complete working example. The
`animals/` folder also contains six CC0 cat packs imported with
`tools/import_sprite_sheet.py`. Packs can declare behavior rules, palette
variants, overlay layers, sheet clips and per-frame events; all of it is
validated data, and none of it requires a Python edit.

---

## Folder layout

```text
characters/
└── original/
    └── mochi/
        ├── character.json
        ├── preview.png
        ├── idle/
        │   ├── frame_001.png
        │   ├── frame_002.png
        │   └── ...
        ├── walk/
        ├── sleep/
        ├── react/
        └── special/
```

- `characters/<universe>/<character>/character.json` is the entry point.
- The loader scans recursively, so any nesting below `characters/` works.
- Universe folders such as `league/`, `anime/` and `animals/` are only
  organization; the JSON's `universe` field is what the app displays and filters.
- In a source checkout, bundled and user-installed packs share `characters/`.
  In a packaged build, installed packs live next to the executable.
- `manifest.json` is an optional human-readable catalog. The loader ignores it;
  the pack folders are the source of truth.

---

## Installing a pack

The preferred way is inside the app:

1. Open **Character Library**.
2. Choose **Install local pack...**.
3. Select the pack folder itself, the folder that contains `character.json`.

DesktopVerse validates the pack with the same loader the runtime uses, then
copies it into the library. Installation never moves or edits your original
folder. The destination is built from safe slugs:

```text
characters/<universe-slug>/<character-id-slug>/
```

The installed character appears immediately and can be added to the desktop
without restarting. If the library was empty, the first installed pack is
activated automatically.

You can also copy a pack folder into `characters/` manually and restart
DesktopVerse. It is discovered on the next start and can be activated from the
library.

---

## character.json

```json
{
  "id": "league_zed",
  "name": "Zed",
  "universe": "League of Legends",
  "description": "The Master of Shadows.",
  "author": "Your name",
  "version": "1.0.0",
  "default_animation": "idle",
  "base_scale": 1.0,
  "preview": "preview.png",
  "animations": {
    "idle": {
      "frames": "idle",
      "fps": 8,
      "loop": true,
      "priority": 0
    },
    "walk": {
      "frames": "walk",
      "fps": 12,
      "loop": true,
      "priority": 10
    },
    "sleep": {
      "frames": "sleep",
      "fps": 4,
      "loop": true,
      "priority": 5
    },
    "react": {
      "frames": "react",
      "fps": 10,
      "loop": false,
      "priority": 40
    },
    "special": {
      "frames": "special",
      "fps": 12,
      "loop": false,
      "priority": 60
    }
  },
  "interactions": {
    "on_click": "special",
    "on_double_click": "special",
    "on_hover": "react"
  }
}
```

### Top-level fields

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Unique, stable identifier (for example `league_zed`). Used as the database key and for duplicate detection. |
| `name` | yes | Display name in the library and companion menus. |
| `universe` | no | Defaults to `Original`. Shown in the library and used by the universe filter. |
| `description` | no | Short text shown on library cards. |
| `author` | no | Pack author, shown in the library. |
| `version` | no | Pack version string, shown in the library. |
| `default_animation` | no | Clip to settle into. Defaults to `idle`, then to the first valid clip. |
| `base_scale` | no | Per-character scale (0.25 - 4.0, default 1.0). Multiplied by the user's size setting. |
| `pixel_art` | no | `true` uses nearest-neighbor scaling so pixel art stays crisp. Defaults to `false` for smooth art. |
| `preview` | no | Preview image path. Defaults to `preview.png`; ignored if missing. The library then falls back to the first frame. |
| `shadow` | no | Draw a soft ground shadow under the companion. Defaults to `false`. |
| `offset_x` / `offset_y` | no | Character-wide offset in source pixels, added to every clip offset. Defaults to 0. |
| `behavior` | no | Data-only idle activities, walk variants, pre-sleep clip and cursor attention. |
| `variants` | no | Palette recolors exposed as additional library characters. |
| `layers` | no | Overlay clips (expressions, accessories) drawn over the base animation. |
| `animations` | yes | Object of animation name to animation definition. |
| `interactions` | no | Maps mouse events to animation names. |

### Animation fields

| Field | Default | Meaning |
| --- | --- | --- |
| `frames` | required unless `sheet` | Folder name relative to the pack, containing PNG frames. |
| `sheet` | required unless `frames` | One image plus cell geometry, read as a grid of frames. |
| `fps` | `8` | Playback rate, clamped to 1 - 60. Used when per-frame timing is absent. |
| `frame_durations_ms` | none | Optional list of hold times in milliseconds, one per frame. Overrides `fps` for that clip. |
| `frame_events` | none | Object mapping 1-based frame numbers to event names. |
| `offset_x` / `offset_y` | 0 | Per-clip offset in source pixels. |
| `mirror` | `true` | Whether the renderer may flip the clip when facing left. Defaults to `false` for `*_left`/`*_right` clips. |
| `loop` | `true` | `false` plays once, then returns to the default animation. |
| `priority` | by name | Interrupt priority. Defaults: idle 0, sleep 5, walk 10, react 40, special 60. |

Frames are sorted naturally, so `frame_2.png` comes before `frame_10.png`.
Zero-padded names (`frame_001.png`) remain the clearest convention.

The app's animation speed setting multiplies every clip's FPS and every
per-frame hold time. A clip can therefore mix fast motion frames with longer
contact poses:

```json
"walk": {
  "frames": "walk",
  "fps": 10,
  "loop": true,
  "priority": 10,
  "frame_durations_ms": [80, 80, 140, 80, 80, 140]
}
```

`frame_durations_ms` must contain exactly one positive value per frame. If the
count does not match, the pack still loads and uses `fps` for that clip, with a
warning in the library and log.

### Interaction keys

| Key | Trigger | Fallback |
| --- | --- | --- |
| `on_click` | Single left click | `special`, then `react` |
| `on_double_click` | Double left click | `special`, then `react` |
| `on_hover` | Mouse enters the companion, rate-limited to once every 6 seconds | `react` |

An interaction that points at a missing animation is ignored with a warning.

### Declarative behavior

The engine understands five abstract states, so a pack can declare how those
states are expressed without code:

```json
"behavior": {
  "notice_cursor": true,
  "idle_activity_chance": 0.22,
  "idle_activities": [
    {"animation": "sit", "weight": 3, "duration_ms": 6000, "cooldown_ms": 15000},
    {"animation": "groom", "weight": 2, "duration_ms": 4000, "cooldown_ms": 20000}
  ],
  "walk_variant": {"animation": "run", "chance": 0.3, "speed": 1.6},
  "pre_sleep": "lay"
}
```

- `idle_activities` are weighted clips the companion may play while idle.
  `duration_ms` ends loop clips; one-shot clips end themselves. `cooldown_ms`
  prevents the same activity repeating too soon. The chance is rolled each
  behavior tick (about every four seconds).
- `walk_variant` is chosen on some walks; `speed` multiplies the walk speed.
- `pre_sleep` plays once before the sleep loop (`lay` in the cat packs).
- `notice_cursor` turns the companion toward a nearby cursor and occasionally
  reacts. It never interrupts walking or sleeping.

All referenced clips must exist; missing ones are dropped with a warning and the
rest of the behavior stays active. A pack without `behavior` behaves exactly as
before.

### Directional clips and transitions

Provide `walk_left` and `walk_right` to use different art per direction. Either
can be omitted; the engine falls back to `walk` and mirroring. Directional clips
default to `mirror: false` because the art already faces the right way.

These ordinary one-shot clips are used automatically when present:

| Clip | Played |
| --- | --- |
| `walk_in` | Before a walk starts |
| `<activity>_in` | Before an idle activity (for example `sit_in`) |
| `wake` | When waking from sleep |
| `pre_sleep` | Before the sleep loop |

Entry clips should be `loop: false`. The engine chains them into the state they
introduce, so a companion never gets stuck in a transition pose.

### Sprite sheets at runtime

Instead of a folder of PNGs, a clip can cut frames from one sheet:

```json
"walk": {
  "sheet": {
    "image": "walk.png",
    "frame_width": 32,
    "frame_height": 18,
    "columns": 8,
    "rows": 1,
    "frame_count": 8,
    "row": 0
  },
  "fps": 10,
  "loop": true
}
```

`columns` and `rows` default to the sheet size divided by the cell size;
`frame_count` defaults to the full grid. Frames read left-to-right within each
row. The importer remains the recommended authoring path because it validates
alignment and writes a preview.

### Frame events

`frame_events` names moments inside a clip for sounds or effects:

```json
"walk": {
  "frames": "walk",
  "fps": 10,
  "frame_events": {"1": "step", "5": "step"}
}
```

`AnimationPlayer` emits `frame_event(name)` when that frame is shown. Events are
also listed in the pack inspector. Sound playback is a later milestone; the
format already marks the exact frame.

### Offsets, mirroring and anchors

Offsets are source pixels, scaled with the companion. Use a character-wide
`offset_x`/`offset_y` to lift a whole pack, and per-clip offsets for jumps,
lie-down poses or props. `mirror` defaults to `true`; set it to `false` for
front-facing or asymmetric clips that should never flip. Directional clips
default to no mirroring.

### Palette variants

A variant recolors exact colors and appears as its own library character:

```json
"variants": {
  "ghost": {
    "name": "Ghost Noir",
    "palette": {"#1d2020": "#26344d", "#b5aa30": "#8ce8ff"}
  }
}
```

The generated id is `<base-id>_<variant-key>`; `name`, `description` and
`base_scale` can be overridden. Colors must be `#rrggbb` and match the source
exactly (pixel art usually has a small flat palette). The library preview is
recolored to match, and the pack folder is not duplicated.

### Overlay layers

Layers draw expressions or accessories over the base animation:

```json
"layers": [
  {
    "name": "spark",
    "frames": "overlays/spark",
    "states": ["idle", "react"],
    "offset_x": 0,
    "offset_y": -40
  }
]
```

A layer has no timer of its own: frame N of the base clip shows frame
`N % layer_frames`, which keeps short effects in sync. Omit `states` to show the
layer in every state. Layers accept `frames` or `sheet` like any clip.

### Shadow

Set `"shadow": true` to draw a soft ellipse at the companion's feet. The shadow
stays on the ground when a clip uses a vertical offset.

### Inspecting a pack

Use **Character Library → Preview** on a pack to play every clip at real speed,
step through its timing and see frame events. The inspector marks clips that
nothing can reach. The loader reports the same problem as a warning:

```text
Animation(s) never referenced by a state, interaction, behavior rule,
transition or layer and will never play: run, sit
```

That lint is how a pack author discovers dead art before shipping it.

### Required vs optional animations

- `idle` (or another default) is the only truly required visual state.
- Without `walk`, the companion stays in place and never wanders.
- Without `sleep`, it never naps.
- Without `react` or `special`, the corresponding interactions do nothing.
- Missing animations requested elsewhere fall back to the default clip.

The engine never assumes a character has the same clips as another.

Active state, launch count and position are **not** part of `character.json`.
DesktopVerse owns those in its SQLite collection, so copying a pack never copies
someone else's active state or saved position.

---

## Artwork rules

- **PNG with transparency.** No background color; keep the character on a
  transparent canvas.
- **Consistent canvas size within a pack.** Different frame sizes are supported
  by bottom-centering on one canvas, but identical sizes look most stable.
- **Draw feet near the bottom of the canvas.** The window canvas is scaled from
  the largest frame and the sprite is bottom-centered, so the character's feet
  should touch the bottom edge (leave a little room only for shadows/effects).
- **Keep effects inside the frame.** The window is exactly the frame canvas;
  pixels outside it are clipped.
- **Use a square preview for the library.** A square transparent `preview.png`
  fits the cards best, though any aspect ratio is scaled to fit.
- Frame count and FPS determine clip length. A 6-frame walk at 12 FPS completes
  a cycle in half a second. Use `frame_durations_ms` when individual poses need
  different hold times.
- **Pixel art:** add `"pixel_art": true` to `character.json`. The renderer then
  uses nearest-neighbor sampling instead of smoothing, which keeps hard edges
  and palettes intact. The bundled cats use this with integer-upscaled frames.
- Sounds are reserved for a later milestone and are ignored for now.

The bundled placeholder proves the format with 256x256 frames. Its generator,
`tools/generate_placeholder_character.py`, also shows one way to produce
transparent frames programmatically.

---

## Importing a sprite sheet

The runtime reads PNG frames, but most asset packs ship as sprite sheets. Use
the importer to slice a horizontal or grid sheet, align every frame to one
shared canvas, upscale it, and write a complete pack:

```bash
python tools/import_sprite_sheet.py --help
```

Create a small JSON spec next to the sheets:

```json
{
  "animations": {
    "idle": {"sheet": "idle.png", "fps": 8, "loop": true},
    "walk": {
      "sheet": "walk.png",
      "fps": 10,
      "loop": true,
      "frame_durations_ms": [80, 80, 140, 80, 80, 140]
    },
    "sleep": {"sheet": "sleep.png", "fps": 2, "loop": true}
  },
  "interactions": {
    "on_click": "walk",
    "on_hover": "idle"
  }
}
```

Then import it:

```bash
python tools/import_sprite_sheet.py \
  --animations path/to/animations.json \
  --out characters/animals/my_cat \
  --id animals_my_cat --name "My Cat" --universe Animals \
  --author "Artist" --frame-width 50 --frame-height 50 \
  --scale 10 --pixel-art
```

- `columns`, `rows` and `frame_count` are optional per animation; when
  `--frame-width`/`--frame-height` are omitted, cell size is inferred from the
  grid. `--columns`/`--rows` provide defaults for every animation.
- Per-animation keys `frame_events`, `offset_x`, `offset_y` and `mirror` are
  copied into the generated clips; pack-level `behavior`, `variants`, `layers`,
  `shadow` and `offset_x`/`offset_y` are passed through from the spec.
- `frame_durations_ms` is optional per animation in the importer spec. It must
  have one positive value per sliced frame and is copied into the generated
  `character.json`.
- `--scale` is an integer nearest-neighbor upscale.
- `--margin` controls transparent padding around the shared crop.
- `--base-scale` sets the companion's display size relative to the app setting.
- `--dry-run` prints frames, crop, output size and duplicate frames without
  writing a pack. `--contact-sheet PATH` writes a labelled image of every frame.
- `--from-zip PATH` reads the spec and sheets from a zip archive. If `--animations`
  is relative, it is resolved inside the archive.
- `--force` replaces an existing output folder; without it the tool refuses.

Every animation is cropped with the same union bounds, so feet and body position
stay aligned across idle, walk and reactions. The generated `preview.png` is a
square transparent image built from the first frame of the preview animation.

## Adding a pack manually

1. Create `characters/<universe>/<character>/`.
2. Add `character.json` and your frame folders.
3. Add an optional square `preview.png`.
4. Copy the folder into place or use **Install local pack...** in the library.
5. Restart DesktopVerse if you copied it manually, then activate it from
   **Character Library**.

No code changes, no registration file and no manifest edit are required. The
library warning line, the Home page warning card and
`data/desktopverse.log` report validation problems.

### Validation behavior

The loader will:

- reject JSON that is malformed or missing `id`/`name`/`animations`
- reject a `frames` path that escapes the pack folder
- reject a `preview` path that escapes the pack folder
- skip individual unreadable frames and empty/invalid animations
- warn on inconsistent frame sizes, duplicate IDs, missing interaction targets
  and invalid per-frame timing, then fall back to `fps`
- load every remaining healthy pack instead of failing the whole app

A pack whose animations are all invalid is skipped with a readable reason.
The installer additionally rejects a character ID that is already installed, a
missing `character.json`, and a destination folder that already exists.

### Duplicate IDs

An ID is the identity of a character. Two installed packs with the same ID make
active state ambiguous, so:

- **manual folders:** the first healthy pack in scan order loads, and the other
  is skipped with a duplicate-ID warning;
- **installer:** the install is rejected before copying, and the existing pack is
  left untouched.

Use a stable, unique ID such as `<universe>_<character>`.

---

## Future format extensions

Not supported yet, but planned:

- sound effects per animation (frame events already mark the moments)
- richer personality parameters beyond idle activities and cursor attention
- a character creator in the app that writes this same format
- downloadable packs and a community catalog
