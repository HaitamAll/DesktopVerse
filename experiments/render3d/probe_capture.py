"""Probe: measure Panda3D framebuffer -> Qt image conversion paths.

Run with:
    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        experiments/render3d/probe_capture.py
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# IMPORTANT: Qt must be imported before Panda3D on Windows. Importing Qt after
# a Panda3D module segfaults at import time on this machine.
from PySide6.QtGui import QImage  # noqa: E402

from panda3d.core import (  # noqa: E402
    AmbientLight,
    DirectionalLight,
    Filename,
    PNMImage,
    loadPrcFileData,
)

ASSET = Path("experiments/render3d/assets/Fox/Fox.glb")
OUT = Path("data/smoke")


def main() -> int:
    loadPrcFileData(
        "",
        "\n".join(
            [
                f"model-path {ASSET.parent.resolve().as_posix()}",
                "window-type offscreen",
                "win-size 256 256",
                "audio-library-name null",
                "framebuffer-alpha #t",
                "framebuffer-srgb #t",
                "depth-bits 24",
                "color-bits 8 8 8",
                "sync-video #f",
            ]
        ),
    )

    from direct.actor.Actor import Actor  # noqa: PLC0415
    from direct.showbase.ShowBase import ShowBase  # noqa: PLC0415

    base = ShowBase()
    try:
        base.setBackgroundColor(0, 0, 0, 0)
        base.win.setClearColorActive(True)
        base.win.setClearColor((0, 0, 0, 0))

        ambient = AmbientLight("ambient")
        ambient.set_color((0.7, 0.7, 0.8, 1.0))
        base.render.set_light(base.render.attach_new_node(ambient))
        key = DirectionalLight("key")
        key.set_color((1.0, 0.95, 0.88, 1.0))
        key_np = base.render.attach_new_node(key)
        key_np.set_hpr(-30, -45, 0)
        base.render.set_light(key_np)

        fox = Actor(ASSET.name)
        fox.reparent_to(base.render)
        fox.set_shader_auto()
        fox.pose("Survey", 0)
        low, high = fox.get_tight_bounds()
        center = (low + high) / 2
        height = high.z - low.z
        base.camLens.set_fov(38)
        distance = max(2.0, height * 2.2)
        base.cam.set_pos(center.x, center.y - distance, center.z + height * 0.15)
        base.cam.look_at(center)
        base.graphicsEngine.renderFrame()

        texture = base.win.getScreenshot()
        print("texture size:", texture.getXSize(), texture.getYSize())
        print("format:", texture.getFormat())
        print("component:", texture.getComponentType())
        print("ram bytes:", texture.getRamImageSize())
        raw = bytes(texture.getRamImage())
        print("first opaque-ish pixels:", list(raw[:8]))

        png = PNMImage()
        base.win.getScreenshot(png)
        pnm_path = OUT / "capture-pnm.png"
        OUT.mkdir(parents=True, exist_ok=True)
        png.write(Filename.from_os_specific(str(pnm_path.resolve())))
        print("pnm corner alpha:", png.getAlpha(0, 0))

        for fmt_name, fmt in (
            ("RGBA8888", QImage.Format.Format_RGBA8888),
            ("ARGB32", QImage.Format.Format_ARGB32),
        ):
            image = QImage(raw, texture.getXSize(), texture.getYSize(), fmt).copy()
            image.save(str(OUT / f"capture-{fmt_name}.png"))

        frames = 60
        started = time.perf_counter()
        for _ in range(frames):
            base.graphicsEngine.renderFrame()
            shot = base.win.getScreenshot()
            image = QImage(
                bytes(shot.getRamImage()),
                shot.getXSize(),
                shot.getYSize(),
                QImage.Format.Format_RGBA8888,
            ).copy()
        elapsed = time.perf_counter() - started
        print(f"texture->QImage: {elapsed / frames * 1000:.2f} ms/frame")

        started = time.perf_counter()
        for _ in range(frames):
            base.graphicsEngine.renderFrame()
            shot = PNMImage()
            base.win.getScreenshot(shot)
        elapsed_pnm = time.perf_counter() - started
        print(f"PNM capture only: {elapsed_pnm / frames * 1000:.2f} ms/frame")
        return 0
    finally:
        base.destroy()


if __name__ == "__main__":
    sys.exit(main())
