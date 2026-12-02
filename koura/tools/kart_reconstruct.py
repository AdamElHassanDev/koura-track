"""Reconstruct one onboard lap's camera path with FFmpeg and PyCOLMAP 4.2 on CPU."""

import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import pycolmap


def reconstruct(video, output, fps, loop, threads):
    output.mkdir(parents=True, exist_ok=False)
    frames = output / "frames"
    models = output / "models"
    frames.mkdir()
    models.mkdir()
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-threads", str(threads),
        "-i", str(video), "-filter_threads", str(threads),
        "-vf", f"fps={fps}:start_time=0", "-q:v", "2", "-start_number", "0",
        str(frames / "%06d.jpg"),
    ], check=True)
    images = sorted(path.name for path in frames.glob("*.jpg"))
    lap_frames = round((loop[1] - loop[0]) * fps)
    if round(loop[1] * fps) >= len(images) or lap_frames < 12:
        raise ValueError("The two lap crossings must lie within the extracted clip")

    database = output / "images.db"
    cpu = pycolmap.Device.cpu
    extraction = pycolmap.FeatureExtractionOptions(max_image_size=1280, num_threads=threads, use_gpu=False)
    extraction.sift.max_num_features = 4000
    pycolmap.extract_features(
        database, frames, camera_mode=pycolmap.CameraMode.SINGLE,
        reader_options=pycolmap.ImageReaderOptions(camera_model="SIMPLE_RADIAL"),
        extraction_options=extraction, device=cpu,
    )
    matching = pycolmap.FeatureMatchingOptions(num_threads=threads, use_gpu=False)
    pycolmap.match_sequential(
        database, matching_options=matching,
        pairing_options=pycolmap.SequentialPairingOptions(overlap=10), device=cpu,
    )
    # Match the overlapping footage at the known repeat of the checker.
    pairs = output / "loop-pairs.txt"
    pairs.write_text("".join(
        f"{name} {images[index + lap_frames + offset]}\n"
        for index, name in enumerate(images)
        for offset in range(-2, 3)
        if 0 <= index + lap_frames + offset < len(images)
    ), encoding="utf-8")
    pycolmap.match_image_pairs(
        database, matching_options=matching,
        pairing_options=pycolmap.ImportedPairingOptions(match_list_path=pairs), device=cpu,
    )
    options = pycolmap.IncrementalPipelineOptions(
        num_threads=threads, random_seed=0, ba_use_gpu=False, max_runtime_seconds=600,
    )
    reconstructions = pycolmap.incremental_mapping(database, frames, models, options)
    reports = []
    for model_id, reconstruction in sorted(reconstructions.items()):
        track = sorted(
            (int(Path(image.name).stem), image.projection_center().tolist())
            for image in reconstruction.images.values() if image.has_pose
        )
        if not track:
            continue
        indexes = np.array([index for index, _ in track])
        positions = np.array([position for _, position in track])
        times = indexes / fps
        start, end = (int(np.argmin(np.abs(times - crossing))) for crossing in loop)
        crossing_error = np.abs(times[[start, end]] - loop)
        closure = None
        coverage = None
        if start < end and max(crossing_error) <= 1 / fps:
            lengths = np.linalg.norm(np.diff(positions[start:end + 1], axis=0), axis=1)
            distance = float(lengths.sum())
            if distance:
                closure = float(np.linalg.norm(positions[end] - positions[start]) / distance)
            coverage = (end - start + 1) / (indexes[end] - indexes[start] + 1)
        reports.append({
            "model": model_id, "registered_frames": len(track),
            "first_s": float(times[0]), "last_s": float(times[-1]),
            "crossing_time_error_s": crossing_error.tolist(),
            "lap_closure_fraction": closure, "lap_frame_coverage_fraction": coverage,
            "camera_path_unscaled": [{"time_s": float(time), "position": position} for time, (_, position) in zip(times, track)],
        })
    return {"source": str(video), "pycolmap": pycolmap.__version__, "fps": fps,
            "frames": len(images), "crossings_s": loop, "models": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path, help="New directory for the reconstruction and report")
    parser.add_argument("--fps", type=int, default=5)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--loop", type=float, nargs=2, required=True, metavar=("FIRST", "SECOND"),
                        help="Video timestamps of two consecutive crossings of the same point")
    args = parser.parse_args()
    if args.fps < 1 or args.threads < 1 or not 0 <= args.loop[0] < args.loop[1]:
        parser.error("fps and threads must be positive and lap timestamps must increase from zero or later")
    report = reconstruct(args.video, args.output, args.fps, args.loop, args.threads)
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
