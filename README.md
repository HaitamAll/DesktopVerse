# DesktopVerse

DesktopVerse is an expandable desktop companion ecosystem for Windows. Small
animated characters live directly on the desktop: they breathe, wander, nap,
react to the mouse, and follow the settings you choose.

**Milestone 2 is complete.** The app now has a dark control panel, a character
library with local pack installation, multiple simultaneous companions, a
SQLite-backed collection and a system tray. This is a working application, not a
mock-up: every screen and behavior described here is implemented and tested.

The bundled companions include **Mochi**, an original placeholder drawn by
`tools/generate_placeholder_character.py`, plus six CC0 cat packs by LuizMelo.
The cats were sliced from their source sheets with the new
`tools/import_sprite_sheet.py` pipeline and use crisp nearest-neighbor scaling.

---

## Status

### Milestone 1 - foundation

- [x] Transparent, frameless, always-on-top desktop window
- [x] Data-driven character packs (`character.json` + PNG frames)
- [x] Idle, walk, sleep, react and special animations with priorities
- [x] Random wandering, screen-edge bouncing and direction flipping
- [x] Dragging with screen clamping
- [x] Hover, click and double-click interactions
- [x] Right-click companion menu
- [x] Dark settings dialog with live application
- [x] Graceful pack failures, logging and JSON preferences

### Milestone 2 - control panel and collection

- [x] Dark control panel: Home, My Companions, Character Library, Settings, About
- [x] Multiple simultaneous companions, each with its own window and position
- [x] Character Library with search, universe filter, previews and status
- [x] Local pack installation with the same validation as the runtime loader
- [x] SQLite collection: active state, launch count, last used and per-pet position
- [x] Add / remove companions without restarting the app
- [x] System tray: open the panel, show or hide companions, exit
- [x] Closing the panel hides it to the tray instead of quitting
- [x] First-run activation and persistence across restarts
- [x] 63 automated tests across loading, movement, animation, engine, window,
  settings, collection, pack installation, controller and multi-pet sessions
- [x] Consistent dark UI, including rendered-page review in a native Qt session

### Character art pipeline

- [x] Six CC0 cat packs with idle, walk, run, sleep, react, special, sit and grooming clips
- [x] Data-only behavior rules: idle activities, run variants, pre-sleep clips and cursor attention
- [x] Runtime sprite-sheet clips and one-file-per-frame packs
- [x] Optional per-frame timing (`frame_durations_ms`) and per-frame events (`frame_events`)
- [x] Per-clip offsets, mirror policy, character anchors and directional walk clips
- [x] Palette variants, overlay layers and optional ground shadows
- [x] Animated pack inspector with reachability linting
- [x] Reusable sprite-sheet importer with shared crop alignment, auto-grid cells, dry runs,
  duplicate detection, contact sheets and zip input
- [x] `pixel_art` pack flag for nearest-neighbor scaling
- [x] Validated pack metadata cache for fast startup

### Milestone 4 - community catalog

- [x] Static, data-only catalog format with relative pack and preview URLs
- [x] SHA-256 and exact-size verification before installation
- [x] Safe ZIP extraction: no traversal, absolute paths, symlinks or ZIP bombs
- [x] Discover page with search, universe filter, installed state and install progress
- [x] Download through Qt Network, local file catalogs and HTTP(S) catalogs
- [x] Request timeout and clear HTTP or timeout errors in the Discover page
- [x] `tools/build_catalog.py` to zip packs and generate the catalog
- [x] `tools/validate_pack.py` and `tools/validate_catalog.py` for CI and authors
- [x] Runtime engine unchanged: catalog, download and install are a separate layer

### Planned next, deliberately not built yet

- [ ] Start with Windows
- [ ] Drag-and-drop pack installation
- [ ] Sound effects and richer personality settings
- [ ] More animal, fantasy and anime packs
- [ ] A hosted community catalog with moderation and signing
- [ ] Rebuild and sign the packaged application after each release

---

## Requirements

- Windows 10 or Windows 11
- Python 3.12 or newer
- A desktop session with Windows composition enabled (required for transparent
  windows to blend with the desktop)

Verified in this environment with Python 3.14.6, PySide6 6.12.1 and
Pillow 13.0.0.

## Setup

From the project folder in **PowerShell**:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Or in **Git Bash**:

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

The control panel opens and Mochi appears near the bottom-right corner of the
primary screen. On first launch, DesktopVerse activates the preferred character
(`original_mochi`) or the first healthy character in the library. That choice is
stored in SQLite, so the same companions return on the next launch.

### The control panel

| Page | What it shows |
| --- | --- |
| **Home** | Installed / on-desktop counts, active companions, quick walk and remove actions, recently used characters, show/hide controls |
| **My Companions** | The full collection with add-to-desktop and remove controls |
| **Character Library** | Search, universe filter, preview cards, active state and local pack installation |
| **Settings** | Companion size, walking speed, animation speed, always-on-top and autonomous wandering; **Save changes** applies them live |
| **About** | Version, architecture summary, data locations and pack rules |

The sidebar **Exit DesktopVerse** button quits the application. Closing the
panel with the window close button hides it to the tray; the companions keep
running. If the system tray is unavailable, closing the panel exits instead.

### Tray

The tray menu contains:

- **Open DesktopVerse**
- **Show companions**
- **Hide companions**
- **Exit DesktopVerse**

Clicking the tray icon also opens the panel. Hiding companions does not change
their active state; they return with **Show companions** or on the next launch.

### Adding and removing companions

Open **Character Library**, then use **Add to desktop** on any card. There is no
practical limit on simultaneous companions; new ones are staggered so they do
not cover each other. **Remove** closes that companion and remembers it as
inactive. The pack remains installed in the library. Changes take effect
immediately, with no restart.

### Installing a character pack

1. Open **Character Library** and choose **Install local pack...**.
2. Select the pack folder itself, the folder containing `character.json`.
3. DesktopVerse validates the pack and copies it into the library.

Installation is always a copy, never a move. The original folder is untouched.
The destination is built from safe slugs:
`characters/<universe-slug>/<character-id-slug>/`. Duplicate character IDs,
missing manifests and invalid packs are rejected with a readable message. When
the library was empty, the first successfully installed character is activated
and appears on the desktop immediately.

### Community catalog

Open **Discover** in the sidebar to browse the community catalog. Each card
shows the pack author, version, size, license and a preview. **Download &
install** fetches the ZIP, checks its SHA-256 and exact byte size, then installs
it through the same validator as a local folder. A bad checksum or unsafe
archive is rejected and removed.

The app ships with a local sample catalog at `catalog/catalog.json`. To point it
at a hosted catalog, set `DESKTOPVERSE_CATALOG_URL` before launch. See
[`catalog/README.md`](catalog/README.md) for the schema, hosting notes and the
build and validation commands.

### Companion controls

| Input | Result |
| --- | --- |
| Hover over a companion | Reaction animation (rate-limited) |
| Single click | Special move |
| Double click | Special move |
| Left-drag | Move the companion; it stays on screen and remembers its position |
| Right-click | Companion menu |

The companion menu offers **Take a walk**, **Go to sleep / Wake up**,
**Always on top**, **Reset position**, **Settings...** and
**Exit DesktopVerse**.

### Settings

The Settings page and the companion's **Settings...** dialog share the same
controls and validation. Saving applies changes to every open companion and
persists them.

- Companion size (30% - 250%)
- Walking speed (5 - 200 px/s)
- Animation speed (25% - 300% of each pack's FPS)
- Always on top
- Automatic wandering and napping

Scalar preferences live in `config/settings.json` (created when first-run state or preferences are saved).
Collection state does **not** live there: active flags, usage and positions are
in SQLite. A legacy `last_position` key in an older settings file is ignored.

### Data and logs

| Path | Purpose |
| --- | --- |
| `config/defaults.json` | Shipped defaults (read-only) |
| `config/settings.json` | Your scalar preferences, created when first-run state or preferences are saved |
| `data/desktopverse.db` | Collection, active state, launch counts and positions |
| `data/desktopverse.log` | Startup, pack warnings and unexpected errors; rotates at 1 MB |
| `data/pack_cache.json` | Validated frame metadata, keyed by file timestamps; safe to delete |
| `characters/` | Installed character packs |

Deleting `data/desktopverse.db` resets the collection, active state and
positions. DesktopVerse treats the next launch as a fresh first run. Character
packs are not deleted. Deleting `config/settings.json` resets the scalar
preferences.

In a source checkout, bundled and user-installed packs share `characters/`. In a
packaged build, bundled packs ship with the app while installed packs live next
to the executable.

---

## Project structure

```text
DesktopVerse/
├── main.py                     # Thin entry point
├── requirements.txt
├── README.md
├── config/
│   ├── defaults.json           # Shipped defaults (read-only)
│   └── settings.json           # Created at runtime (ignored by git)
├── core/
│   ├── application.py          # Bootstrap: logging, controller, panel, tray
│   ├── controller.py           # Catalog + collection + sessions orchestration
│   ├── collection_store.py     # SQLite collection, active flags, usage, positions
│   ├── pack_installer.py       # Validated copy installation
│   ├── character_loader.py     # Pack discovery and validation
│   ├── pet_manager.py          # Companion sessions, windows, menus, geometry
│   ├── pet_engine.py           # Behavior: walk, nap, react, timers
│   ├── animation_engine.py     # Frame timing and animation state machine
│   ├── asset_manager.py        # DPI-aware pixmap cache
│   ├── settings.py             # Typed settings + atomic JSON persistence
│   ├── version.py              # App name and version
│   └── paths.py                # Source vs frozen resource/user roots
├── models/
│   ├── character.py            # Validated character
│   ├── animation.py            # Animation clip and overlay layer
│   ├── behavior.py             # Data-only idle/run/sleep rules
│   └── pet_state.py            # States + pure walking movement
├── ui/
│   ├── control_panel.py        # Sidebar shell and Home / Companions / Settings / About
│   ├── character_library.py    # Search, filter, cards and install flow
│   ├── pack_inspector.py       # Animated clip preview and reachability report
│   ├── tray.py                 # System tray icon and menu
│   ├── settings_form.py        # Shared settings controls
│   ├── settings_window.py      # Compact dialog opened from a companion
│   ├── pet_window.py           # Transparent window, painting, mouse input
│   ├── context_menu.py         # Right-click menu (signals only)
│   ├── widgets.py              # Preview cards, pills, empty states
│   └── theme.py                # Dark palette and stylesheet
├── characters/                 # Content, not code
│   ├── manifest.json           # Optional human-readable catalog
│   ├── README.md               # Character pack authoring guide
│   └── original/mochi/         # Bundled placeholder pack
├── assets/
│   ├── icons/app.png, app.ico, check.png
│   └── sounds/                 # Reserved for a later milestone
├── data/                       # Database and logs
├── tools/
│   ├── generate_placeholder_character.py
│   └── import_sprite_sheet.py # Slice sheets into validated PNG packs
└── tests/
```

`window_manager.py` and `interaction_engine.py` from the original sketch remain
intentionally absent. `PetManager` already owns session and window lifecycle,
and mouse semantics are small enough to live in `PetEngine` and `PetWindow`.
Splitting them would add indirection without a second consumer; they will be
introduced only when a real responsibility needs them.

---

## Important technical decisions

### Data-only character packs

A `Character` is loaded from a folder. `PetEngine` asks for `idle`, `walk`,
`sleep`, `react` and `special` when the pack defines them, and falls back to the
default clip otherwise. Adding a companion never requires a Python edit.

### One controller owns application state

The control panel renders state; it does not own it. `DesktopVerseController`
decides what should be running, synchronizes the catalog with SQLite, spawns
sessions, installs packs and applies settings. The panel, tray and companion
menus all call the same controller methods, which is why add/remove behavior is
identical everywhere and testable without driving widgets.

### Packs are validated, not trusted

The loader rejects path escapes (`../`), skips unreadable frames and invalid
animations, reports duplicate IDs and continues with every healthy pack. One
broken community pack cannot stop the app from starting. The installer uses the
same loader before copying, so an invalid folder cannot enter the library.

### SQLite for the collection, JSON for preferences

Scalar preferences are small, human-readable and easy to edit, so they remain a
validated JSON file. The collection is relational and grows with the library:
active state, launch count, recent use and one position per character. SQLite
keeps that out of the settings schema and makes future export, sorting and
metadata features straightforward. Database writes happen synchronously on the
GUI thread; at this scale they are tiny and avoid cross-thread complexity.

### No background threads

Qt timers run everything on the event loop. Animation ticks only while a clip is
playing, and the movement timer only while walking. An idle companion costs a
handful of frame updates per second, not a busy loop or a thread per companion.

### Animation priority instead of a tangle of flags

Each clip has a priority. Idle is 0, sleep 5, walk 10, react 40 and special 60.
A higher priority can interrupt a lower one; a one-shot special cannot be cut
off by idle breathing. One-shot clips return to the default animation
automatically, so a companion always settles into a valid state.

Clips normally play at one FPS, but a pack can add `frame_durations_ms` with one
hold time per frame. The player then changes the timer interval on each frame,
which keeps contact poses readable without slowing the whole animation. The
user's animation-speed setting scales both modes. Packs without the field keep
the original FPS behavior.

### Behavior is pack data, not Python

The engine still understands five abstract states, but a pack can describe how
those states are expressed. `behavior` adds weighted idle activities (sit,
groom, itch), an alternate walk clip with a speed multiplier (run), a clip to
play before sleeping (lay) and cursor attention. Every referenced clip is
validated; a pack without the block behaves exactly as before. The bundled cats
now use ten authored clips each instead of five, with no new art.

### Sheet clips, events and transitions

A clip can point at one sprite sheet plus frame rectangles instead of a folder of
PNGs. The renderer crops the cell before scaling and caches it like any other
frame. `frame_events` attaches names to individual frames; `AnimationPlayer`
emits them so sounds or effects can be added without touching clip logic.
`frame_durations_ms` already varies hold times per frame. Transition clips
(`walk_in`, `lay`, `wake`, `<state>_in`) are ordinary one-shot clips: the engine
chains them into the state they introduce.

### Variants, layers, offsets and the pack cache

Palette variants are generated from one pack as separate library entries; the
renderer swaps exact colors before scaling. Overlay layers draw expressions or
accessories on top, indexed by the base frame and limited to named states.
Per-clip offsets, a character anchor and a per-clip mirror flag fix airborne
poses and front-facing art. Frame metadata is cached by file timestamps in
`data/pack_cache.json`, so a warm start skips reopening unchanged images
(measured 254 ms cold vs. 127 ms warm for the bundled nine characters).

---

## Character packs

See [`characters/README.md`](characters/README.md) for the complete format. The
short version:

```text
characters/<universe>/<character>/
├── character.json
├── preview.png
├── idle/frame_001.png ...
├── walk/...
├── sleep/...
├── react/...
└── special/...
```

The preferred workflow is **Character Library -> Install local pack...**, which
validates and copies the folder and makes it available immediately. You can
still place a pack manually under `characters/`; it is discovered on the next
start, and you can activate it from the library. A pack needs no Python changes,
no registration file and no manifest edit.

The bundled placeholder art can be regenerated with:

```bash
python tools/generate_placeholder_character.py
```

### Sprite sheets and pixel art

Use `tools/import_sprite_sheet.py` to turn horizontal strips or grid sheets into
a complete pack. It slices each sheet, uses one shared crop across all frames,
optionally upscales with nearest-neighbor sampling, creates a square preview and
writes `character.json`. Cell size can be inferred from `--columns`/`--rows`,
and `--dry-run`, `--contact-sheet` and `--from-zip` cover inspection, visual QA
and batch input:

```bash
python tools/import_sprite_sheet.py \
  --animations path/to/animations.json \
  --out characters/animals/my_cat \
  --id animals_my_cat --name "My Cat" --universe Animals \
  --author "Artist" --frame-width 50 --frame-height 50 \
  --scale 10 --pixel-art
```

Set `"pixel_art": true` in a pack to use nearest-neighbor scaling at runtime.
Without it, sprites use smooth scaling for painted art. The importer's
`--help` and [`characters/README.md`](characters/README.md) document the full
spec, including behavior rules, palette variants, overlay layers and sheet
clips.

### Pack inspector

Every library card has a **Preview** button. It plays each clip at real speed,
shows frame timing and events, and marks clips that no state, interaction or
behavior rule can reach. Use it before adding a pack to the desktop; the same
reachability result appears as a load warning in the library.

### Art credits

The six bundled cats use the **Pet Cats Pack by LuizMelo**, released under
**CC0 1.0**. Credit is not required, but the pack author is recorded in each
`character.json` and in the library card.

---

## Tests

The suite uses only the standard library `unittest` (no pytest dependency).
GUI tests force Qt's offscreen platform, so they do not open windows on your
desktop.

```powershell
python -m unittest discover -s tests -t . -v
```

Coverage in Milestone 2, the art pipeline and Milestone 4 (123 tests):

- settings clamping, defaults, corrupt files and round-trip persistence
- bundled pack discovery, invalid JSON, missing folders, path escapes,
  duplicate IDs, preview escapes, default-animation fallback and `pixel_art`
- sprite-sheet slicing, shared crop alignment, preview generation and importer
  output validation, including per-frame timing, auto-grid cells, dry runs,
  duplicate detection, contact sheets and zip input
- data-only behavior rules, pre-sleep chains, run variants and directional walks
- palette variants, overlay layers, anchors, offsets, mirror policy and events
- pack reachability linting and the validated metadata cache
- animated pack inspector construction and playback
- nearest-neighbor vs. smooth pixmap scaling, sheet-cell cropping and cache separation
- direct single-pack validation used by the installer
- walking speed, screen-edge bouncing and animation priorities
- one-shot completion, idle return and missing-animation fallback
- engine click / hover / walk / drag pause / live settings
- window transparency, flags, always-on-top, click and drag behavior
- SQLite sync, activation, launch counts, positions, recent use and metadata
- installer success, duplicate IDs, invalid folders, destination collisions and
  path-safe folder slugs
- controller startup, first-run activation, add/remove, persisted active state,
  quit vs. companion-window close, pack installation and the empty-library
  install path
- multiple sessions, independent positions, per-session shutdown persistence and
  hide/show behavior
- catalog schema, duplicate and unsafe IDs, relative URLs, sizes and checksums
- safe ZIP extraction: traversal, absolute paths, symlinks, missing manifests
- local catalog downloads, checksum mismatch cleanup and archive installation
- HTTP catalog and download success, HTTP status errors, request timeouts and
  stalled responses

---

## Troubleshooting

**No companion appears.** Open the control panel and check **My Companions**.
A character can be installed but inactive. Add it with **Add to desktop**. Also
check `data/desktopverse.log` and the Character Library warning line for skipped
packs.

**The panel was closed but DesktopVerse is still running.** That is the tray
behavior. Click the tray icon or use **Open DesktopVerse**; choose **Exit
DesktopVerse** to stop it.

**The companion shows a black or white rectangle.** Windows needs desktop
composition/transparency for translucent windows. This is normally on; remote
desktop sessions and some GPU overlays can disable it.

**A companion is behind another window.** Enable **Always on top** in Settings
or the companion's right-click menu.

**A pack does not install.** Confirm you selected the pack folder itself (the
one containing `character.json`), not its parent. Check `data/desktopverse.log`
for the exact validation message.

**A companion is lost off-screen.** Use **Reset position** in its right-click
menu. Positions are clamped to the visible desktop on spawn.

---

## Roadmap

1. **Milestone 3** - zip import, drag-and-drop installation, sound effects,
   personalities and richer idle behaviors.
2. **Milestone 4** - downloadable packs, validation tooling and a community
   catalog, without changing the runtime engine.
3. **Packaging** - a tested PyInstaller build that keeps settings, the database
   and user packs next to the executable.
