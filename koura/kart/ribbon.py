"""Karting Mania driving surface as a structured ribbon, independent of the road pipeline.

The road pipeline triangulated the circuit like a street: a 2 m unstructured mesh, generic asphalt,
automatic filler patches and seams. This module builds the circuit the way a track is built:

* stations every `ds` metres along the closed centreline;
* at each station the real left and right asphalt edge, found by casting the station normal
  against the surveyed asphalt outline (so the width is asymmetric where the trace is);
* `lanes` strips across, so adjacent quads share vertices: no seams, no lips, no gaps;
* UVs in metres (u across, v along), so one tiling asphalt texture stays isotropic;
* height = a base function supplied by the caller (the plane `_pista_kart` fits at build time,
  or any terrain sampler) plus an optional per-station `z_offset_m` from the survey file.
  No absolute height is stored anywhere.

Use as a library (`build_ribbon`) from the build, or from the command line for a stand-alone check:

    python -m koura.kart.ribbon SURVEY.json out/kart/ribbon/   [--kn5]

The command writes `report.json` (length, width range, edge error against the outline, folded
quads) and `preview.png` (both edges drawn on the WP11 reference aerial when it is present).
"""

import argparse
import json
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT, ROOT / "openlaps"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

# WP11 reference aerial (private, ignored by git): pixel <-> lat/lon is linear over the crop.
AERIAL = ROOT / "handoff/evidence/karting_mania_aerial.png"
AERIAL_LON0, AERIAL_DLON = 35.851135, 0.0000026823
AERIAL_LAT0, AERIAL_DLAT = 34.328694, 0.0000022148


def projection():
    from openlaps.geo import LocalProjection

    origin = json.loads((ROOT / "inputs/zone.json").read_text())["origin"]
    return LocalProjection.marco(origin["lat"], origin["lon"], (-1, -1, 1, 1))


def _local(proj, latlon):
    a = np.asarray(latlon, float)[:, :2]
    return np.column_stack(proj.to_local(a[:, 1], a[:, 0]))


def _resample_closed(xy, ds):
    """Points every `ds` m along a closed polyline (first point not repeated)."""
    ring = np.vstack([xy, xy[:1]])
    seg = np.hypot(*np.diff(ring, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    total = s[-1]
    n = max(int(round(total / ds)), 8)
    t = np.linspace(0.0, total, n, endpoint=False)
    return np.column_stack([np.interp(t, s, ring[:, 0]), np.interp(t, s, ring[:, 1])]), t, total


def _circular_smooth(a, window):
    if window <= 1:
        return a
    k = np.ones(window) / window
    pad = window // 2
    ext = np.concatenate([a[-pad:], a, a[:pad]], axis=0)
    if a.ndim == 1:
        return np.convolve(ext, k, mode="valid")[: len(a)]
    return np.column_stack([np.convolve(ext[:, j], k, mode="valid")[: len(a)] for j in range(a.shape[1])])


def _normals(c, smooth):
    t = np.roll(c, -1, axis=0) - np.roll(c, 1, axis=0)
    t = _circular_smooth(t, smooth)   # smoothed tangents keep normals from crossing in hairpins
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    return t, np.column_stack([-t[:, 1], t[:, 0]])   # normal points to the left of travel order


def _edge_offsets(c, n, boundary, fallback_half, reach=20.0):
    """Signed distance along each normal to the nearest outline crossing on the left (+) and right (-)."""
    left = np.empty(len(c))
    right = np.empty(len(c))
    for i, (p, v) in enumerate(zip(c, n)):
        for side, out in ((1.0, left), (-1.0, right)):
            ray = LineString([p, p + side * v * reach])
            hit = ray.intersection(boundary)
            pts = [g for g in getattr(hit, "geoms", [hit]) if not g.is_empty]
            d = [np.hypot(*(np.asarray(g.coords[0]) - p)) for g in pts if g.geom_type == "Point"]
            out[i] = min(d) if d else fallback_half[i]
    return left, right


def build_ribbon(data, proj, *, ds=0.5, lanes=8, height=None, smooth=9):
    """Return vertices (N,3), uvs (N,2), faces (M,3) and a report. `height(xy) -> z` defaults to 0."""
    centre = _local(proj, [row[:2] for row in data["centreline"]])
    width = np.asarray([row[2] for row in data["centreline"]], float)
    outline = Polygon(_local(proj, data["asphalt"]["outer"]), [_local(proj, data["asphalt"]["inner"])])
    if not outline.is_valid:
        raise ValueError("asphalt outline is not a valid polygon")

    c, s, total = _resample_closed(centre, ds)
    seg = np.hypot(*np.diff(np.vstack([centre, centre[:1]]), axis=0).T)
    s_src = np.concatenate([[0.0], np.cumsum(seg)])[:-1] * (total / seg.sum())
    half = np.interp(s, s_src, width, period=total) / 2
    tangent, normal = _normals(c, smooth)

    dl, dr = _edge_offsets(c, normal, outline.boundary, half)
    # A crossing much farther than the surveyed half width means the ray slipped through a gap
    # (pit opening, apron). Use the surveyed width there.
    dl = np.where(dl > 1.6 * half, half, dl)
    dr = np.where(dr > 1.6 * half, half, dr)
    dl, dr = _circular_smooth(dl, 5), _circular_smooth(dr, 5)

    left = c + normal * dl[:, None]
    right = c - normal * dr[:, None]
    frac = np.linspace(0.0, 1.0, lanes + 1)
    xy = (left[:, None, :] * (1 - frac)[None, :, None] + right[:, None, :] * frac[None, :, None]).reshape(-1, 2)

    z = np.zeros(len(xy)) if height is None else np.asarray(height(xy), float)
    if "z_offset_m" in data:
        off = np.interp(s, s_src, np.asarray(data["z_offset_m"], float), period=total)
        z = z + np.repeat(off, lanes + 1)
    pos = np.column_stack([xy, z])

    across = (dl + dr)[:, None] * frac[None, :]
    uv = np.column_stack([across.ravel() / 4.0, np.repeat(s / 4.0, lanes + 1)])

    m, k = len(c), lanes + 1
    i = np.arange(m)[:, None]
    j = np.arange(lanes)[None, :]
    a = (i * k + j).ravel()
    b = (i * k + j + 1).ravel()
    c2 = (((i + 1) % m) * k + j).ravel()
    d = (((i + 1) % m) * k + j + 1).ravel()
    faces = np.concatenate([np.column_stack([a, c2, b]), np.column_stack([b, c2, d])])

    # Seamless closure: the last station row joins row 0. The v coordinate jumps there, so the
    # closing row gets duplicated vertices with v = total / 4 to keep the texture continuous.
    last = (m - 1) * k
    dup = pos[:k].copy()
    dup_uv = uv[:k].copy()
    dup_uv[:, 1] = total / 4.0
    pos = np.vstack([pos, dup])
    uv = np.vstack([uv, dup_uv])
    closing = faces[:, 1] < k  # faces whose "next row" is row 0 come from the last station
    closing &= faces[:, 0] >= last
    for col in (1, 2):
        sel = closing & (faces[:, col] < k)
        faces[sel, col] += m * k

    tri = pos[faces][:, :, :2]
    signed = 0.5 * ((tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1])
                    - (tri[:, 2, 0] - tri[:, 0, 0]) * (tri[:, 1, 1] - tri[:, 0, 1]))
    orient = np.sign(np.median(signed))
    folded = int(np.sum(signed * orient <= 1e-4))
    if orient < 0:   # AC wants counter-clockwise faces seen from above
        faces = faces[:, [0, 2, 1]]

    edge_pts = shapely.points(np.vstack([left, right]))
    edge_err = shapely.distance(edge_pts, outline.boundary)
    ribbon = shapely.union_all(shapely.polygons(tri[::1]))
    report = {
        "length_m": round(float(total), 2),
        "stations": int(m),
        "lanes": int(lanes),
        "width_m": {"min": round(float((dl + dr).min()), 2), "median": round(float(np.median(dl + dr)), 2),
                    "max": round(float((dl + dr).max()), 2)},
        "edge_to_outline_m": {"p50": round(float(np.percentile(edge_err, 50)), 3),
                              "p95": round(float(np.percentile(edge_err, 95)), 3),
                              "max": round(float(edge_err.max()), 3)},
        "outline_area_m2": round(outline.area, 1),
        "ribbon_area_m2": round(float(ribbon.area), 1),
        "outline_not_covered_m2": round(float(outline.difference(ribbon).area), 1),
        "ribbon_outside_outline_m2": round(float(ribbon.difference(outline).area), 1),
        "folded_faces": folded,
        "vertices": int(len(pos)),
        "faces": int(len(faces)),
    }
    return pos, uv, faces, {"left": left, "right": right, "centre": c, "s": s, "footprint": ribbon}, report


def asphalt_texture(size=1024, seed=7, tone=63):
    """Four-metre asphalt tile with a charcoal base and fine aggregate."""
    from PIL import Image, ImageFilter

    rng = np.random.default_rng(seed)
    base = rng.normal(0.0, 1.0, (size, size))
    fine = np.asarray(Image.fromarray(((base * 18) + 128).clip(0, 255).astype(np.uint8))
                      .filter(ImageFilter.GaussianBlur(0.6)), float) - 128
    blotch = np.asarray(Image.fromarray(((rng.normal(0, 1, (size // 32, size // 32)) * 40) + 128)
                                        .clip(0, 255).astype(np.uint8)).resize((size, size), Image.BICUBIC), float) - 128
    grey = tone + fine * 0.31 + blotch * 0.047
    rgb = np.stack([grey * 1.012, grey, grey * 0.986], axis=-1).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgb)


def add_to_scene(scene, pos, uv, faces, *, group="kart_track", physics="KART"):
    from openlaps.textures import png

    key = "kart_asphalt_v2.png"
    if "kart_asphalt_v2" not in scene.materials:
        image = asphalt_texture()
        scene.images[key] = image
        scene.textures[key] = png(image)
        scene.material("kart_asphalt_v2", key, ambient=0.44, diffuse=0.52, specular=0.05)
    scene.add(group, "kart_asphalt_v2", pos, uv, faces, phys=physics)


def preview(edges, proj, out_png):
    from PIL import Image, ImageDraw

    if AERIAL.exists():
        img = Image.open(AERIAL).convert("RGB")
    else:
        img = Image.new("RGB", (1536, 1792), (40, 40, 40))
    draw = ImageDraw.Draw(img)
    for key, colour in (("left", (255, 60, 60)), ("right", (60, 160, 255)), ("centre", (255, 255, 0))):
        lon, lat = proj.to_lonlat(edges[key][:, 0], edges[key][:, 1])
        px = (np.asarray(lon) - AERIAL_LON0) / AERIAL_DLON
        py = (AERIAL_LAT0 - np.asarray(lat)) / AERIAL_DLAT
        pts = list(map(tuple, np.column_stack([px, py])))
        draw.line(pts + pts[:1], fill=colour, width=1)
    img.save(out_png)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("survey", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--ds", type=float, default=0.5)
    parser.add_argument("--lanes", type=int, default=8)
    parser.add_argument("--kn5", action="store_true", help="also write ribbon.kn5 on a flat z=0 base")
    args = parser.parse_args()
    proj = projection()
    data = json.loads(args.survey.read_text())
    pos, uv, faces, edges, report = build_ribbon(data, proj, ds=args.ds, lanes=args.lanes)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    preview(edges, proj, args.out_dir / "preview.png")
    if args.kn5:
        from openlaps.export_ac import write_kn5
        from openlaps.mesh import Scene

        scene = Scene()
        add_to_scene(scene, pos, uv, faces)
        write_kn5(scene, args.out_dir / "ribbon.kn5")
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
