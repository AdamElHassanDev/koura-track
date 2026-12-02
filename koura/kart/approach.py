"""Blend the venue's service road into the finished circuit pavement."""

import numpy as np
import shapely
from openlaps.roads import iter_polys, triangulate_polygon
from scipy.interpolate import CubicHermiteSpline
from shapely.geometry import LineString


def fit_entrance(edge, entrance, plane, plane_grade, deck):
    """Match the deck at the join while maintaining the existing approach further back."""
    endpoint = np.asarray(entrance["destination"])
    distances = np.linalg.norm(edge.P[[0, -1]] - endpoint, axis=1)
    end = int(np.argmin(distances))
    if distances[end] > 2.0:
        raise ValueError("The Karting Mania service edge does not reach the authored entrance")
    remaining = edge.s[-1] - edge.s if end else edge.s
    # The final part shares the deck plane, so the clipped boundary can meet it at any angle.
    order = slice(None, None, -1) if end else slice(None)
    reverse_path = LineString(edge.P[order])
    crossings = shapely.get_coordinates(reverse_path.intersection(deck))
    if not len(crossings):
        raise ValueError("The Karting Mania service edge misses the paved deck")
    overlap = shapely.line_locate_point(reverse_path, shapely.points(crossings)).max()
    blend = entrance["blend_m"]
    level_m = max(7.0, float(overlap) + 2.0)
    available = float(remaining.max()) - blend
    if level_m >= available:
        # A short ramp stays on the deck plane across the full join. Measure
        # its edges too, since the outside edge can meet the deck first.
        edge_overlap = float(overlap)
        for side in (-edge.hw, edge.hw):
            side_path = LineString((edge.P + side * edge.N)[order])
            side_hits = shapely.get_coordinates(side_path.intersection(deck))
            if len(side_hits):
                edge_overlap = max(edge_overlap, float(shapely.line_locate_point(reverse_path, shapely.points(side_hits)).max()))
        level_m = edge_overlap + 0.8
    if level_m >= available:
        raise ValueError(f"Karting Mania entrance needs {blend + level_m:.1f} m to blend before its upstream junction, "
                         f"but has {float(remaining.max()):.1f} m")
    position = np.clip((blend + level_m - remaining) / blend, 0.0, 1.0)
    weight = position**3 * (10.0 + position * (-15.0 + 6.0 * position))
    along = remaining[order]
    window = np.array([level_m, blend + level_m])
    deck_z = plane(edge.P)
    values = [np.interp(window[0], along, deck_z[order]), np.interp(window[1], along, edge.Z[order])]
    slopes = [np.interp(window[0], along, np.gradient(deck_z[order], along)),
              np.interp(window[1], along, np.gradient(edge.Z[order], along))]
    profile = CubicHermiteSpline(window, values, slopes)
    inside = (remaining > window[0]) & (remaining < window[1])
    edge.Z[inside] = profile(remaining[inside])
    edge.Z[remaining <= window[0]] = deck_z[remaining <= window[0]]
    edge.B += ((-edge.N @ plane_grade) - edge.B) * weight
    samples = remaining <= blend + level_m
    return 100 * float(np.max(np.abs(np.gradient(edge.Z, edge.s)[samples])))


def trim_entrance(pos, uv, faces, deck):
    """Clip approach triangles to the deck edge with their profile and UVs intact."""
    triangles = pos[faces, :2]
    footprints = shapely.polygons(triangles)
    touched = shapely.intersects(footprints, deck) & (shapely.area(footprints) > 1e-8)
    positions = [pos]
    coordinates = [uv]
    output_faces = [faces[~touched]]
    offset = len(pos)
    for face, footprint in zip(faces[touched], footprints[touched]):
        original = pos[face]
        basis = original[1:, :2] - original[0, :2]
        for fragment in iter_polys(footprint.difference(deck)):
            if fragment.area <= 1e-8:
                continue
            xy, tris = triangulate_polygon(fragment, 0.4)
            if not len(tris):
                continue
            relative = np.linalg.solve(basis.T, (xy - original[0, :2]).T).T
            z = original[0, 2] + relative @ (original[1:, 2] - original[0, 2])
            positions.append(np.column_stack([xy, z]))
            coordinates.append(uv[face[0]] + relative @ (uv[face[1:]] - uv[face[0]]))
            output_faces.append(tris + offset)
            offset += len(xy)
    return np.vstack(positions), np.vstack(coordinates), np.vstack(output_faces)


def match_deck(piece, plane, deck):
    """Restore the deck profile at the trim after the road junction is smoothed."""
    from openlaps.mesh import vertex_normals

    xy = piece.pos[:, :2]
    distance = shapely.distance(shapely.points(xy), deck)
    weight = np.clip(1.0 - distance / 2.5, 0.0, 1.0)
    weight = weight**2 * (3.0 - 2.0 * weight)
    piece.pos[:, 2] += (plane(xy) - piece.pos[:, 2]) * weight
    piece.nrm = vertex_normals(piece.pos, piece.faces)
