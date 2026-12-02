"""Join overlapping reconstructions of one drive using held-out camera poses."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np


@dataclass
class Segment:
    source: str
    frames: dict

    @classmethod
    def from_model(cls, path, model):
        frames = {row["time_s"]: row for row in model["poses"]}
        return cls(f"{path.parent.name}/{model['model']}", frames)


def similarity(source, target):
    x = source - source.mean(axis=0)
    y = target - target.mean(axis=0)
    u, singular, vt = np.linalg.svd(x.T @ y)
    signs = np.array([1, 1, np.linalg.det(u @ vt)])
    rotation = (u * signs) @ vt
    scale = (singular * signs).sum() / np.sum(x * x)
    offset = target.mean(axis=0) - scale * source.mean(axis=0) @ rotation
    return scale, rotation, offset


def join(reference, candidate):
    common = sorted(reference.keys() & candidate.keys())
    if len(common) < 12 or common[-1] - common[0] < 5:
        return None
    source = np.array([candidate[t]["centre"] for t in common])
    target = np.array([reference[t]["centre"] for t in common])
    rng = np.linalg.norm(np.ptp(target, axis=0))
    if rng < 1e-8 or np.linalg.norm(np.ptp(source, axis=0)) < 1e-8:
        return None
    even = np.arange(len(common)) % 2 == 0
    scale, rotation, offset = similarity(source[even], target[even])
    position_error = np.linalg.norm(scale * source[~even] @ rotation + offset - target[~even], axis=1)
    forward_src = np.array([candidate[t]["camera_forward"] for t in common])
    forward_dst = np.array([reference[t]["camera_forward"] for t in common])
    forward_dot = np.sum((forward_src @ rotation) * forward_dst, axis=1)
    heading_error = np.degrees(np.arccos(np.clip(forward_dot, -1, 1)))
    residual = float(np.percentile(position_error, 90) / rng)
    angle = float(np.percentile(heading_error, 90))
    if residual > .04 or angle > 7:
        return None
    return (len(common), residual, angle), similarity(source, target)


def continuous_runs(frames):
    rows = [frames[t] for t in sorted(frames)]
    deltas = np.diff([row["time_s"] for row in rows])
    speeds = np.linalg.norm(np.diff([row["centre"] for row in rows], axis=0), axis=1) / deltas
    cutoff = max(np.percentile(speeds, 60) * 3, np.median(speeds) * 4)
    splits = np.flatnonzero((deltas > 1.5) | (speeds > cutoff)) + 1
    starts = [0, *splits]
    ends = [*splits, len(rows)]
    return [rows[lo:hi] for lo, hi in zip(starts, ends, strict=True)]


def stitch(paths):
    reports = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    if len({doc["video"] for doc in reports}) != 1:
        raise ValueError("All camera models must come from the same drive")
    pending = [Segment.from_model(path, row) for path, doc in zip(paths, reports, strict=True)
               for row in doc["models"] if row["registered_frames"] >= 12]
    components = []
    while pending:
        seed = max(pending, key=lambda item: len(item.frames))
        pending.remove(seed)
        combined = dict(seed.frames)
        sources = [{"segment": seed.source, "shared_frames": 0}]
        while pending:
            choices = [(item, match) for item in pending if (match := join(combined, item.frames))]
            if not choices:
                break
            item, (score, (scale, rotation, offset)) = max(choices, key=lambda option: (
                option[1][0][0], -option[1][0][1]))
            for time, row in item.frames.items():
                if time in combined:
                    continue
                combined[time] = row | {
                    "centre": (scale * np.asarray(row["centre"]) @ rotation + offset).tolist(),
                    "camera_up": (np.asarray(row["camera_up"]) @ rotation).tolist(),
                    "camera_forward": (np.asarray(row["camera_forward"]) @ rotation).tolist(),
                }
            count, error, angle = score
            sources.append({"segment": item.source, "shared_frames": count,
                            "holdout_normalized_error_p90": error, "forward_error_deg_p90": angle})
            pending.remove(item)
        components.append({"sources": sources, "runs": continuous_runs(combined),
                           "frames": [combined[t] for t in sorted(combined)]})
    return {"video": reports[0]["video"], "components": components}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("inputs", type=Path, nargs="+")
    args = parser.parse_args()
    result = stitch(args.inputs)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Continuous camera runs:", sorted((len(run) for v in result["components"]
                                             for run in v["runs"]), reverse=True))


if __name__ == "__main__":
    main()
