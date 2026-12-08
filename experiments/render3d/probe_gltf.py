"""Probe: load a skinned GLB, list clips, pose two animations, render alpha.

Run with:
    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        experiments/render3d/probe_gltf.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from panda3d.core import Filename, PNMImage, loadPrcFileData

ASSET = Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else "experiments/render3d/assets/RobotExpressive/RobotExpressive.glb"
)
OUT = Path("data/smoke")


def capture(base, path: Path) -> PNMImage:
    image = PNMImage()
    if not base.win.getScreenshot(image):
        raise RuntimeError("Panda3D could not capture the offscreen buffer")
    image.write(Filename.from_os_specific(str(path.resolve())))
    return image


def main() -> int:
    loadPrcFileData(
        "",
        "\n".join(
            [
                f"model-path {ASSET.parent.resolve().as_posix()}",
                "window-type offscreen",
                "win-size 512 512",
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
    from panda3d.core import AmbientLight, DirectionalLight  # noqa: PLC0415

    base = ShowBase()
    try:
        base.setBackgroundColor(0, 0, 0, 0)
        base.win.setClearColorActive(True)
        base.win.setClearColor((0, 0, 0, 0))

        ambient = AmbientLight("ambient")
        ambient.set_color((0.65, 0.65, 0.75, 1.0))
        base.render.set_light(base.render.attach_new_node(ambient))

        key = DirectionalLight("key")
        key.set_color((1.0, 0.95, 0.88, 1.0))
        key_np = base.render.attach_new_node(key)
        key_np.set_hpr(-30, -45, 0)
        base.render.set_light(key_np)

        robot = Actor(ASSET.name)
        robot.reparent_to(base.render)
        robot.set_shader_auto()
        names = robot.getAnimNames()
        print("animations:", names)

        low, high = robot.get_tight_bounds()
        center = (low + high) / 2
        height = high.z - low.z
        print(f"bounds low={low} high={high} height={height:.3f}")

        base.camLens.set_fov(38)
        distance = max(2.0, height * 2.2)
        base.cam.set_pos(center.x, center.y - distance, center.z + height * 0.25)
        base.cam.look_at(center)

        OUT.mkdir(parents=True, exist_ok=True)
        images: dict[str, PNMImage] = {}
        preferred = ("Idle", "Walking") if "Idle" in names else ("Survey", "Walk")
        for clip in preferred:
            if clip not in names:
                print(f"missing clip {clip}")
                continue
            robot.pose(clip, 0)
            base.graphicsEngine.renderFrame()
            image = capture(base, OUT / f"panda-{clip.lower()}.png")
            images[clip] = image
            opaque = sum(
                1
                for y in range(0, image.getYSize(), 4)
                for x in range(0, image.getXSize(), 4)
                if image.getAlpha(x, y) > 0.5
            )
            print(
                f"{clip}: has_alpha={image.hasAlpha()} "
                f"opaque_samples={opaque} corner_alpha={image.getAlpha(0, 0):.2f}"
            )

        if len(images) == 2:
            idle, walking = list(images.values())
            changed = sum(
                1
                for y in range(0, idle.getYSize(), 8)
                for x in range(0, idle.getXSize(), 8)
                if abs(idle.getBright(x, y) - walking.getBright(x, y)) > 0.02
            )
            print("posed_pixel_samples_changed:", changed)
        return 0
    finally:
        base.destroy()


if __name__ == "__main__":
    sys.exit(main())
