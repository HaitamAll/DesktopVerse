"""Benchmark live 3D rendering against the baked 2D pack.

Run:
    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        experiments/render3d/benchmark.py --seconds 3

The 3D path poses, renders and reads back a 512x512 transparent frame for each
companion, one after another in one GL context.  The 2D path plays the baked
Fox pack through SpriteRenderer/AssetManager at 256x256.  CPU time is process
time; GPU values come from nvidia-smi when it is available.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from experiments.render3d.pack3d import load_pack3d  # noqa: E402
from experiments.render3d.panda_scene import (  # noqa: E402
    PandaScene,
    renderer_info,
    shutdown_engine,
    startup_seconds,
)
from experiments.render3d.renderer_interface import SpriteRenderer  # noqa: E402

DEFAULT_PACK = Path("experiments/render3d/packs/fox")
DEFAULT_BAKED = Path("experiments/render3d/baked/fox")
DEFAULT_OUTPUT = Path("experiments/render3d/results/benchmark.json")
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class GpuSampler:
    def __init__(self) -> None:
        self.available = shutil.which("nvidia-smi") is not None
        self.name = ""
        self.samples: list[tuple[float, float]] = []
        self.intel_samples: list[float] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._intel_thread: threading.Thread | None = None
        self._intel_script = Path(__file__).with_name("gpu_counter.ps1")
        self.intel_available = (
            os.name == "nt"
            and shutil.which("powershell.exe") is not None
            and self._intel_script.is_file()
        )
        self._intel_samples_requested = 3

    def query_name(self) -> str:
        if not self.available:
            return "unavailable"
        try:
            output = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            ).strip()
            return output.splitlines()[0] if output else "unknown"
        except (OSError, subprocess.SubprocessError):
            self.available = False
            return "unavailable"

    def start(self, samples: int = 3) -> None:
        if not self.available and not self.intel_available:
            return
        self._stop.clear()
        self._intel_samples_requested = max(2, samples)
        if self.available:
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        if self.intel_available:
            self._intel_thread = threading.Thread(target=self._sample_intel, daemon=True)
            self._intel_thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._intel_thread is not None:
            self._intel_thread.join(timeout=6)

    def _sample_intel(self) -> None:
        """One PowerShell process collects all GPU samples for this run.

        Spawning PowerShell every 0.25 s distorted the CPU numbers badly; a
        persistent sampler keeps the performance run representative.
        """
        try:
            output = subprocess.check_output(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(self._intel_script),
                    "-TargetPid",
                    str(os.getpid()),
                    "-Samples",
                    str(self._intel_samples_requested),
                    "-Interval",
                    "1",
                ],
                text=True,
                timeout=self._intel_samples_requested * 2 + 6,
                creationflags=CREATE_NO_WINDOW,
            )
            for line in output.splitlines():
                value = line.strip()
                if value:
                    self.intel_samples.append(float(value))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass

    def _sample(self) -> None:
        while not self._stop.is_set():
            try:
                output = subprocess.check_output(
                    [
                        "nvidia-smi",
                        "--query-gpu=utilization.gpu,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    text=True,
                    timeout=3,
                    creationflags=CREATE_NO_WINDOW,
                ).strip()
                util, used = output.splitlines()[0].split(",")
                self.samples.append((float(util), float(used)))
            except (OSError, subprocess.SubprocessError, ValueError):
                pass
            self._stop.wait(0.25)

    def summary(self) -> dict:
        intel = {
            "available": self.intel_available,
            "samples": len(self.intel_samples),
            "utilization_avg_percent": round(statistics.fmean(self.intel_samples), 1)
            if self.intel_samples
            else 0.0,
            "utilization_max_percent": round(max(self.intel_samples), 1)
            if self.intel_samples
            else 0.0,
        }
        if not self.samples:
            return {"available": self.available, "samples": 0, "intel_3d": intel}
        utils = [sample[0] for sample in self.samples]
        memories = [sample[1] for sample in self.samples]
        return {
            "available": True,
            "samples": len(self.samples),
            "utilization_avg_percent": round(statistics.fmean(utils), 1),
            "utilization_max_percent": round(max(utils), 1),
            "memory_max_mib": round(max(memories), 1),
            "intel_3d": intel,
        }


def process_rss_mb() -> float | None:
    try:
        import psutil  # noqa: PLC0415

        return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)
    except Exception:
        return None


def measure_3d(pack, count: int, seconds: float, gpu: GpuSampler) -> dict:
    load_started = time.perf_counter()
    scenes = [PandaScene(pack) for _ in range(count)]
    load_seconds = time.perf_counter() - load_started

    first_frame_started = time.perf_counter()
    for scene in scenes:
        scene.play("walk", restart=True)
        scene.render_image()
    first_frame_ms = (time.perf_counter() - first_frame_started) * 1000.0 / count

    # Warm the shader, pose path and readback before measuring.
    for _ in range(8):
        for scene in scenes:
            scene.advance(1 / 30.0)
            scene.render_image()

    rss_start = process_rss_mb()
    gpu.start(max(2, round(seconds)))
    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    latencies: list[float] = []
    frames = 0
    try:
        while time.perf_counter() - wall_start < seconds:
            for scene in scenes:
                scene.advance(1 / 30.0)
                started = time.perf_counter()
                scene.render_image()
                latencies.append((time.perf_counter() - started) * 1000.0)
                frames += 1
    finally:
        wall = time.perf_counter() - wall_start
        cpu = time.process_time() - cpu_start
        gpu.stop()
        rss_end = process_rss_mb()
        for scene in scenes:
            scene.release()

    p50 = statistics.median(latencies) if latencies else 0.0
    p95 = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 20 else max(latencies, default=0.0)
    capacity = (1000.0 / p95) / 30.0 if p95 > 0 else 0.0
    return {
        "characters": count,
        "load_seconds": round(load_seconds, 2),
        "first_frame_ms": round(first_frame_ms, 1),
        "frames": frames,
        "wall_seconds": round(wall, 2),
        "frames_per_second_total": round(frames / wall, 1) if wall > 0 else 0.0,
        "fps_per_character": round(frames / wall / count, 1) if wall > 0 else 0.0,
        "cycles_per_second": round(frames / wall / count, 1) if wall > 0 else 0.0,
        "frame_ms_p50": round(p50, 2),
        "frame_ms_p95": round(p95, 2),
        "cpu_percent": round(cpu / wall * 100.0, 1) if wall > 0 else 0.0,
        "rss_mb_start": rss_start,
        "rss_mb_end": rss_end,
        "sustainable_at_30fps": round(capacity, 1),
        "gpu": gpu.summary(),
    }


def measure_3d_paced(
    pack, count: int, seconds: float, gpu: GpuSampler, target_fps: float = 30.0
) -> dict:
    """Measure the realistic case: every companion updates at target_fps."""
    scenes = [PandaScene(pack) for _ in range(count)]
    for scene in scenes:
        scene.play("walk", restart=True)
        scene.render_image()
    for _ in range(8):
        for scene in scenes:
            scene.advance(1 / target_fps)
            scene.render_image()

    interval = 1.0 / target_fps
    rss_start = process_rss_mb()
    gpu.start(max(2, round(seconds)))
    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    next_tick = wall_start
    latencies: list[float] = []
    cycles = 0
    try:
        while time.perf_counter() - wall_start < seconds:
            for scene in scenes:
                scene.advance(interval)
                started = time.perf_counter()
                scene.render_image()
                latencies.append((time.perf_counter() - started) * 1000.0)
            cycles += 1
            next_tick += interval
            delay = next_tick - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_tick = time.perf_counter()
    finally:
        wall = time.perf_counter() - wall_start
        cpu = time.process_time() - cpu_start
        gpu.stop()
        rss_end = process_rss_mb()
        for scene in scenes:
            scene.release()

    p50 = statistics.median(latencies) if latencies else 0.0
    p95 = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 20 else max(latencies, default=0.0)
    return {
        "characters": count,
        "target_fps": target_fps,
        "frames": cycles * count,
        "wall_seconds": round(wall, 2),
        "fps_per_character": round(cycles / wall, 1) if wall > 0 else 0.0,
        "frame_ms_p50": round(p50, 2),
        "frame_ms_p95": round(p95, 2),
        "cpu_percent": round(cpu / wall * 100.0, 1) if wall > 0 else 0.0,
        "rss_mb_start": rss_start,
        "rss_mb_end": rss_end,
        "gpu": gpu.summary(),
    }


def measure_2d(pack_dir: Path, count: int, seconds: float, gpu: GpuSampler) -> dict:
    load_started = time.perf_counter()
    character, issues = CharacterLoader([]).load_pack(pack_dir)
    assets = AssetManager(cache_limit=1024)
    renderers = [SpriteRenderer(assets) for _ in range(count)]
    for renderer in renderers:
        renderer.load(character)
        renderer.play("walk", restart=True)
    load_seconds = time.perf_counter() - load_started

    canvas = QSize(256, 256)
    for renderer in renderers:
        renderer.render(canvas)

    for _ in range(8):
        for renderer in renderers:
            renderer.advance(1 / 30.0)
            renderer.render(canvas)

    rss_start = process_rss_mb()
    gpu.start(max(2, round(seconds)))
    wall_start = time.perf_counter()
    cpu_start = time.process_time()
    frames = 0
    frame_us: list[float] = []
    try:
        while time.perf_counter() - wall_start < seconds:
            for renderer in renderers:
                renderer.advance(1 / 30.0)
                started = time.perf_counter_ns()
                renderer.render(canvas)
                frame_us.append((time.perf_counter_ns() - started) / 1000.0)
                frames += 1
    finally:
        wall = time.perf_counter() - wall_start
        cpu = time.process_time() - cpu_start
        gpu.stop()
        rss_end = process_rss_mb()

    for renderer in renderers:
        renderer.release()
    return {
        "characters": count,
        "source": pack_dir.as_posix(),
        "issues": len(issues),
        "load_seconds": round(load_seconds, 3),
        "canvas": [256, 256],
        "frames": frames,
        "wall_seconds": round(wall, 2),
        "frames_per_second_total": round(frames / wall, 1) if wall > 0 else 0.0,
        "fps_per_character": round(frames / wall / count, 1) if wall > 0 else 0.0,
        "frame_us_p50": round(statistics.median(frame_us), 1) if frame_us else 0.0,
        "frame_us_p95": round(statistics.quantiles(frame_us, n=20)[18], 1) if len(frame_us) >= 20 else 0.0,
        "cpu_percent": round(cpu / wall * 100.0, 1) if wall > 0 else 0.0,
        "rss_mb_start": rss_start,
        "rss_mb_end": rss_end,
        "gpu": gpu.summary(),
    }


def print_table(title: str, rows: list[dict]) -> None:
    print(f"\n{title}")
    print(f"{'chars':>5} {'char FPS':>9} {'cpu %':>7} {'p50 ms':>7} {'p95 ms':>7} {'intel GPU %':>11} {'rss MB':>8}")
    for row in rows:
        gpu_pct = row.get("gpu", {}).get("intel_3d", {}).get("utilization_avg_percent", 0.0)
        print(
            f"{row['characters']:>5} {row['fps_per_character']:>9.1f} "
            f"{row['cpu_percent']:>7.1f} {row.get('frame_ms_p50', 0):>7.2f} "
            f"{row.get('frame_ms_p95', 0):>7.2f} {gpu_pct:>11.1f} {row.get('rss_mb_end', 0):>8.1f}"
        )


def print_2d_table(rows: list[dict]) -> None:
    print("\nBaked 2D, maximum throughput (existing sprite engine, 256x256)")
    print(f"{'chars':>5} {'cpu %':>7} {'fetch us p50':>13} {'fetch us p95':>13} {'rss MB':>8}")
    for row in rows:
        print(
            f"{row['characters']:>5} {row['cpu_percent']:>7.1f} "
            f"{row.get('frame_us_p50', 0):>13.1f} {row.get('frame_us_p95', 0):>13.1f} "
            f"{row.get('rss_mb_end', 0):>8.1f}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark 3D and baked 2D rendering")
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK)
    parser.add_argument("--baked", type=Path, default=DEFAULT_BAKED)
    parser.add_argument("--seconds", type=float, default=3.0)
    parser.add_argument("--counts", default="1,2,4")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    counts = [int(value) for value in args.counts.split(",") if value.strip()]
    if not counts or any(value < 1 for value in counts):
        print("--counts must be positive integers", file=sys.stderr)
        return 1
    if not args.baked.is_dir():
        print(f"Baked pack not found: {args.baked}; run bake.py first.", file=sys.stderr)
        return 1

    app = QApplication.instance() or QApplication([sys.argv[0]])
    pack = load_pack3d(args.pack)
    adapter = renderer_info()
    gpu = GpuSampler()
    gpu.name = gpu.query_name()

    results_3d: list[dict] = []
    results_paced: list[dict] = []
    results_2d: list[dict] = []
    try:
        for count in counts:
            print(f"measuring live 3D max throughput with {count} character(s)...")
            results_3d.append(measure_3d(pack, count, args.seconds, gpu))
        for count in counts:
            print(f"measuring live 3D at 30 FPS with {count} character(s)...")
            results_paced.append(measure_3d_paced(pack, count, args.seconds, gpu))
    finally:
        shutdown_engine()

    for count in counts:
        print(f"measuring baked 2D with {count} character(s)...")
        results_2d.append(measure_2d(args.baked, count, args.seconds, gpu))

    machine = {
        "platform": platform.platform(),
        "processor": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpus": os.cpu_count(),
        "gpu": gpu.name,
        "panda_renderer": adapter,
        "python": platform.python_version(),
    }
    payload = {
        "machine": machine,
        "settings": {
            "seconds": args.seconds,
            "three_d_buffer": [512, 512],
            "two_d_canvas": [256, 256],
            "panda_startup_seconds": round(startup_seconds() or 0.0, 3),
        },
        "three_d_max": results_3d,
        "three_d_paced_30fps": results_paced,
        "two_d_baked": results_2d,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print_table("Live 3D, maximum throughput (Panda3D offscreen, 512x512)", results_3d)
    print_table("Live 3D, paced to 30 FPS per companion", results_paced)
    print_2d_table(results_2d)
    print(f"\nGPU: {gpu.name}")
    print(f"Saved {args.output}")
    app.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
