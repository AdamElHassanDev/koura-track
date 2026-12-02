"""Construct the detailed-ground polygon from the stage definition."""

import json

import numpy as np
from shapely import transform
from shapely.geometry import LineString, Point, box, shape
from shapely.ops import unary_union


def _parts(zone, stage, proj, buffer_m):
    for part in zone["stages"][stage]["parts"]:
        kind = part["type"]
        if kind == "stage":
            yield from _parts(zone, part["ref"], proj, buffer_m)
        elif kind == "box":
            sw = proj.to_local(part["west"], part["south"])
            ne = proj.to_local(part["east"], part["north"])
            yield box(*sw, *ne)
        elif kind == "disc":
            village = zone["villages"][part["village"]]
            xy = proj.to_local(village["lon"], village["lat"])
            yield Point(*xy).buffer(part["metres"], quad_segs=8)
        elif kind == "route_buffer":
            lat, lon = zip(*zone["routes"][part["route"]]["polyline"])
            xy = np.column_stack(proj.to_local(lon, lat))
            yield LineString(xy).buffer(buffer_m or part["metres"], quad_segs=4)


def stage_zone(zone, stage, proj, buffer_m=None):
    return unary_union(list(_parts(zone, stage, proj, buffer_m))).buffer(0)


def read_wgs84_area(path, projection):
    """Load one WGS84 GeoJSON region and project it into the pinned map grid."""
    document = json.loads(path.read_text(encoding="utf-8"))
    if document["type"] == "FeatureCollection":
        features = document["features"]
        if len(features) != 1:
            raise ValueError("Supply one detailed-ground boundary feature")
        document = features[0]
    if document["type"] == "Feature":
        document = document["geometry"]
    area = shape(document)
    if area.geom_type not in ("Polygon", "MultiPolygon") or area.is_empty or not area.is_valid:
        raise ValueError("The detailed-ground boundary must be a valid WGS84 polygon")
    west, south, east, north = area.bounds
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("The detailed-ground boundary has invalid longitude or latitude")
    return transform(area, projection.to_local, interleaved=False)
