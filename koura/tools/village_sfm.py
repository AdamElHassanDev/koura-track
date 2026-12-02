"""Register a time range of the Btouratij street tour with CPU COLMAP."""

import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import pycolmap


def reconstruct(video, output, start, end, fps, threads, camera_params=None):
    if start < 0 or end <= start or fps <= 0 or threads < 1:
        raise ValueError("Supply a positive time range, frame rate and thread count")
    output.mkdir(parents=True, exist_ok=False)
    frames = output / "frames"
    frames.mkdir()
    models = output / "models"
    models.mkdir()
    width, height = 960, 540
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-threads", str(threads),
        "-ss", str(start), "-i", str(video), "-t", str(end - start),
        "-filter_threads", str(threads), "-vf", f"fps={fps}:start_time=0,scale={width}:{height}",
        "-threads", "1", "-q:v", "2", "-start_number", "0", str(frames / "%06d.jpg"),
    ], check=True)

    # The presenter's corner overlay is stationary in the image. Excluding
    # it prevents its features being mistaken for a landmark in the scene.
    mask_path = output / "camera-mask.png"
    subprocess.run([
        "ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi",
        "-i", f"color=white:s={width}x{height}", "-filter_threads", "1",
        "-vf", "drawbox=x=785:y=390:w=175:h=150:color=black:t=fill",
        "-frames:v", "1", "-threads", "1", str(mask_path),
    ], check=True)
    database = output / "features.db"
    cpu = pycolmap.Device.cpu
    options = pycolmap.FeatureExtractionOptions(
        max_image_size=width, num_threads=threads, use_gpu=False)
    options.sift.max_num_features = 2400
    reader = pycolmap.ImageReaderOptions(
        camera_model="SIMPLE_RADIAL", camera_mask_path=str(mask_path))
    if camera_params is not None:
        reader.camera_params = ",".join(map(str, camera_params))
    pycolmap.extract_features(
        database, frames, camera_mode=pycolmap.CameraMode.SINGLE,
        reader_options=reader, extraction_options=options, device=cpu,
    )
    pycolmap.match_sequential(
        database, pairing_options=pycolmap.SequentialPairingOptions(overlap=10),
        matching_options=pycolmap.FeatureMatchingOptions(num_threads=threads, use_gpu=False),
        device=cpu,
    )
    reconstructed = pycolmap.incremental_mapping(
        database, frames, models, pycolmap.IncrementalPipelineOptions(
            num_threads=threads, random_seed=0, ba_use_gpu=False, max_runtime_seconds=300,
            ba_refine_focal_length=camera_params is None,
            ba_refine_extra_params=camera_params is None))
    reports = []
    for key, model in sorted(reconstructed.items()):
        registered = sorted((im for im in model.images.values() if im.has_pose), key=lambda im: im.name)
        poses = [
            {
                "time_s": start + int(Path(im.name).stem) / fps,
                "frame": im.name,
                "centre": im.projection_center().tolist(),
                "camera_up": (im.cam_from_world().rotation.inverse() * np.array([0., -1., 0.])).tolist(),
                "camera_forward": (im.cam_from_world().rotation.inverse() * np.array([0., 0., 1.])).tolist(),
            }
            for im in registered
        ]
        reports.append({
            "model": key, "registered_frames": len(poses), "points_3d": model.num_points3D(),
            "camera_params": next(iter(model.cameras.values())).params.tolist(),
            "reprojection_px": model.compute_mean_reprojection_error(), "poses": poses,
        })
    result = {
        "video": str(video), "range_s": [start, end], "fps": fps,
        "input_frames": len(list(frames.glob("*.jpg"))), "models": reports,
    }
    (output / "camera-path.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", required=True, type=float)
    parser.add_argument("--end", required=True, type=float)
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--camera-params", nargs=4, type=float, metavar=("F", "CX", "CY", "K"),
                        help="Fixed SIMPLE_RADIAL lens parameters at 960×540")
    args = parser.parse_args()
    result = reconstruct(args.video, args.output, args.start, args.end, args.fps, args.threads,
                         args.camera_params)
    print([(model["model"], model["registered_frames"], model["reprojection_px"])
           for model in result["models"]])


if __name__ == "__main__":
    main()
