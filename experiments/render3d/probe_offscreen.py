"""Probe: can Panda3D render an alpha offscreen buffer on this machine?

Run with the production interpreter and Panda3D's isolated site-packages:

    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        experiments/render3d/probe_offscreen.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from panda3d.core import Filename, PNMImage, loadPrcFileData


def main() -> int:
    loadPrcFileData(
        "",
        "\n".join(
            [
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

    from direct.showbase.ShowBase import ShowBase  # noqa: PLC0415 - after PRC setup

    base = ShowBase()
    try:
        base.setBackgroundColor(0, 0, 0, 0)
        base.graphicsEngine.renderFrame()
        screenshot = PNMImage()
        if not base.win.getScreenshot(screenshot):
            raise RuntimeError("Panda3D could not capture the offscreen buffer")
        output = Path("data/smoke/panda-offscren.png")
        output.parent.mkdir(parents=True, exist_ok=True)
        screenshot.write(Filename.from_os_specific(str(output.resolve())))

        print(f"buffer={base.win.getXSize()}x{base.win.getYSize()}")
        print(f"has_alpha={screenshot.hasAlpha()}")
        print(f"corner_alpha={screenshot.getAlpha(0, 0):.3f}")
        print(f"wrote={output}")
        return 0
    finally:
        base.destroy()


if __name__ == "__main__":
    sys.exit(main())
