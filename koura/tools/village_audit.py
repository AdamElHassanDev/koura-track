"""Find terrain, wall and facade defects in the exported Btouratij core.

Writes measured candidates in a JSON report with local east/north, latitude and
longitude. The thresholds are for geometry triage. They do not certify a visual
match to source photographs.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import shape
from shapely.ops import polygonize

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'koura')]

from render_fullcircle import Scene
from verify_background import sample_mesh
from openlaps.geo import LocalProjection
from koura.tools.village_coverage import read, village_scope


@dataclass
class MeshPart:
    name: str
    triangles: np.ndarray
    uv: np.ndarray | None
    texture: int


def mesh_kind(name):
    if '_terreno_' in name and name.startswith('1'):
        return 'ground'
    if name.startswith(('1ROAD_calzada_', '1LOOSE_calzada_')):
        return 'road'
    if name.startswith('1PAVEMENT_'):
        return 'paving'
    if name.startswith('1WALL_edificios_'):
        return 'building'
    if name.startswith('1WALL_barreras_'):
        return 'wall'
    return None


def read_core(path, scope):
    groups = defaultdict(list)
    lower, upper = np.asarray(scope.bounds).reshape(2, 2)
    with Scene(path) as scene:
        for i, mesh in enumerate(scene.meshes):
            kind = mesh_kind(mesh.name)
            if kind is None:
                continue
            lo, hi = scene.minimum[i], scene.maximum[i]
            if np.any([hi[0] < lower[0], lo[0] > upper[0], -lo[2] < lower[1], -hi[2] > upper[1]]):
                continue
            faces = scene.accessor(mesh.indices).reshape(-1, 3)
            positions = scene.accessor(mesh.attributes['POSITION'])[:, (0, 2, 1)].copy()
            positions[:, 1] *= -1  # GLB south becomes local north.
            triangles = positions[faces]
            xy = triangles[:, :, :2]
            active = ((xy.max(axis=1) >= lower) & (xy.min(axis=1) <= upper)).all(axis=1)
            if not active.any():
                continue
            uv = None
            if kind in {'building', 'wall'} and 'TEXCOORD_0' in mesh.attributes:
                uv = scene.accessor(mesh.attributes['TEXCOORD_0'])[faces[active]]
            groups[kind].append(MeshPart(mesh.name, triangles[active], uv, mesh.texture))
    return groups


def levels(parts, points):
    """Sample by export tile so one large triangle cannot enlarge every search."""
    result = np.full(len(points), np.nan)
    if not len(points):
        return result
    tree = shapely.STRtree(shapely.points(points))
    for part in parts:
        lo, hi = part.triangles[:, :, :2].reshape(-1, 2).min(axis=0), part.triangles[:, :, :2].reshape(-1, 2).max(axis=0)
        here = tree.query(shapely.box(*(lo-.004), *(hi+.004)))
        if len(here):
            result[here] = np.fmax(result[here], sample_mesh(part.triangles, points[here]))
    return result


def panels(parts, minimum_height):
    """Combine the two triangles that make up each vertical face."""
    by_edge = {}
    vertex_pairs = np.array([(0, 1), (1, 2), (2, 0)])
    for part in parts:
        xyz = part.triangles
        cross = np.cross(xyz[:, 1]-xyz[:, 0], xyz[:, 2]-xyz[:, 0])
        length = np.linalg.norm(cross[:, :2], axis=1)
        vertical = (length > .05) & (np.abs(cross[:, 2]) < .04*length)
        for face in xyz[vertical]:
            pair = face[vertex_pairs, :2]
            i = np.argmax(np.linalg.norm(pair[:, 1]-pair[:, 0], axis=1))
            a, b = sorted(map(tuple, np.round(pair[i], 3)))
            bottom, top = float(face[:, 2].min()), float(face[:, 2].max())
            if top-bottom < minimum_height:
                continue
            # Preserve surfaces made from distinct meshes so duplicates are detectable.
            if a == b:
                continue
            key = (part.name, a, b)
            if key in by_edge:
                _, prior_bottom, prior_top, _ = by_edge[key]
                bottom, top = min(bottom, prior_bottom), max(top, prior_top)
            by_edge[key] = (np.asarray((a, b)), bottom, top, part.name)
    return list(by_edge.values())


def skeleton(panels_):
    by_height = defaultdict(set)
    for segment, bottom, _, _ in panels_:
        by_height[round(bottom, 3)].add(tuple(map(tuple, segment)))
    return [poly for edges in by_height.values() for poly in polygonize(
        [shapely.LineString(edge) for edge in edges]) if poly.area >= 6]


def find_wall_defects(panels_, grounds, roads, add, kind):
    if not panels_:
        return
    segments = np.array([row[0] for row in panels_])
    length = np.linalg.norm(segments[:, 1]-segments[:, 0], axis=1)
    site = (segments[:, :1]+np.array([.15, .5, .85])[None,:,None]*(segments[:, 1:]-segments[:, :1]))
    road_level = levels(roads, site.reshape(-1, 2)).reshape(-1, 3)
    ground_level = levels(grounds, site.reshape(-1, 2)).reshape(-1, 3)
    for i, (_, bottom, top, mesh) in enumerate(panels_):
        road = road_level[i]
        land = np.fmax(road, ground_level[i])
        supported = land[np.isfinite(land)]
        if ((road > bottom+.10) & (road < top-.20)).sum() >= 2 and length[i] >= .40:
            add(f'{kind}_across_road', site[i, 1], mesh=mesh, span_m=length[i])
        if len(supported) >= 2 and (gap := bottom-supported.max()) >= .15:
            add(f'{kind}_above_ground', site[i, 1], mesh=mesh, gap_m=gap)
        if len(supported) >= 2 and (depth := supported.min()-top) >= .15:
            add(f'{kind}_buried', site[i, 1], mesh=mesh, burial_m=depth)


def coplanar_panels(records, add):
    if not records:
        return
    lines = shapely.linestrings(np.asarray([r[0] for r in records]))
    tree = shapely.STRtree(lines)
    a, b = tree.query(shapely.buffer(lines, .02, cap_style='flat'), predicate='intersects')
    for i, j in zip(a[a < b], b[a < b], strict=True):
        first, base, top, mesh = records[i]
        second, subbase, subtop, other = records[j]
        if min(top, subtop)-max(base, subbase) < .20:
            continue
        axis = first[1]-first[0]
        axis_length = np.linalg.norm(axis)
        unit = axis/axis_length
        offset = second-first[0]
        distance = offset @ np.array([-unit[1], unit[0]])
        if abs(distance[0]-distance[1]) > .015 or abs(distance).max() > .02:
            continue
        along = offset @ unit
        overlap = min(axis_length, along.max())-max(0, along.min())
        if overlap >= .3:
            at = first[0]+unit*np.clip(along.mean(), 0, axis_length)
            add('coplanar_vertical_panels', at, mesh=mesh, other_mesh=other, overlap_m=overlap)


def building_intersections(polygons, add):
    tree = shapely.STRtree(polygons)
    a, b = tree.query(polygons, predicate='intersects')
    for i, j in zip(a[a < b], b[a < b], strict=True):
        intersection = polygons[i].intersection(polygons[j])
        if intersection.area >= 1 and intersection.area >= .04*min(polygons[i].area, polygons[j].area):
            add('building_footprints_overlap', intersection.representative_point().coords[0], area_m2=intersection.area)


def texture_defects(parts, add):
    parts_by_texture = defaultdict(list)
    for part in parts:
        if part.uv is None:
            for centre in part.triangles.mean(axis=1):
                add('textured_face_missing_uv', centre[:2], mesh=part.name)
            continue
        x = part.triangles[:, 1:] - part.triangles[:, :1]
        t = part.uv[:, 1:] - part.uv[:, :1]
        area = np.linalg.norm(np.cross(x[:, 0], x[:, 1]), axis=1)
        uv_area = np.abs(t[:, 0, 0]*t[:, 1, 1]-t[:, 0, 1]*t[:, 1, 0])
        active = area > .15
        scale = np.sqrt(uv_area[active]/area[active])
        parts_by_texture[part.texture].append((part.name, part.triangles[active].mean(axis=1), scale))
    for texture, rows in parts_by_texture.items():
        scales = np.concatenate([row[2] for row in rows])
        # A uniformly mapped flat swatch is intentional. Use the texture's own
        # valid faces as the scale reference and require enough samples.
        positive = scales[scales > 1e-7]
        if len(positive) < 20:
            continue
        reference = np.median(positive)
        for mesh, site, scale in rows:
            factor = scale/reference
            for i in np.flatnonzero((factor < .10) | (factor > 10.0)):
                add('uv_scale_outlier', site[i, :2], mesh=mesh, texture=texture, scale_ratio=factor[i])


def ground_defects(groups, scope, add):
    lower, upper = np.asarray(scope.bounds).reshape(2,2)
    # A 5 m grid covers the box, and the road and apron centroids catch much
    # smaller ground protrusions where close-up detail matters.
    x, y = (np.arange(lo+2.5, hi, 5) for lo, hi in zip(lower, upper, strict=True))
    points = np.column_stack([axis.ravel() for axis in np.meshgrid(x,y)])
    points = points[shapely.contains_xy(scope, *points.T)]
    parts = groups['ground']+groups['road']+groups['paving']
    coverage = levels(parts, points)
    for index in np.flatnonzero(~np.isfinite(coverage)):
        add('ground_gap_on_grid', points[index])
    for kind in ('road', 'paving'):
        array = [part.triangles[::3].mean(axis=1) for part in groups[kind]]
        if not array:
            continue
        surface = np.concatenate(array)
        covered = levels(groups['ground'], surface[:, :2])
        delta = covered-surface[:, 2]
        for i in np.flatnonzero(delta > .08):
            add(f'ground_above_{kind}', surface[i, :2], intrusion_m=delta[i])
        for i in np.flatnonzero((delta > -.02) & (delta <= .02)):
            add(f'ground_near_{kind}_plane', surface[i, :2], clearance_m=-delta[i])
    return len(points)


def audit(glb, core='btouratij_core', boundary=None):
    zones = json.loads((ROOT/'inputs/zone.json').read_text())
    origin = zones['origin']
    proj = LocalProjection.marco(origin['lat'], origin['lon'], (0,0,1,1))
    requested = village_scope(proj, zones, core, boundary)
    scope = requested
    if boundary:
        road_export = read(glb.with_suffix('.roads.json'))
        scope = requested.intersection(shape(road_export['zone']))
        if scope.is_empty:
            raise ValueError('The village boundary misses the exported zone')
    groups = read_core(glb, scope)
    results = []
    counted = set()

    def add(kind, xy, **fields):
        if not shapely.contains_xy(scope, *xy):
            return
        cell = tuple(np.floor(np.array(xy)/2).astype(int))
        key = kind, cell, fields.get('mesh'), fields.get('other_mesh')
        if key in counted:
            return
        counted.add(key)
        lon, lat = proj.to_lonlat(*xy)
        results.append({'kind':kind,'xy':[round(float(i),3) for i in xy],
                        'lat':round(float(lat),8),'lon':round(float(lon),8),
                        **{k:round(float(v),4) if isinstance(v, np.floating) else v for k,v in fields.items()}})

    frontage = {kind:panels(groups[kind], limit) for kind, limit in (('building', 1.6), ('wall', .2))}
    for kind, records in frontage.items():
        find_wall_defects(records, groups['ground']+groups['paving'], groups['road'], add, kind)
    coplanar_panels(frontage['wall']+frontage['building'], add)
    footprints = [polygon for polygon in skeleton(frontage['building'])
                  if scope.covers(polygon.representative_point())]
    building_intersections(footprints, add)
    texture_defects(groups['building']+groups['wall'], add)
    checked = ground_defects(groups, scope, add)
    return {'export':str(glb), 'scope':str(boundary) if boundary else core,
            'requested_km2':round(requested.area/1e6,3),'audited_km2':round(scope.area/1e6,3),
            'grid_samples':checked,'recovered_building_rings':len(footprints),
            'loaded_mesh_triangles':{kind:sum(len(p.triangles) for p in parts) for kind,parts in groups.items()},
            'counts':dict(sorted(Counter(r['kind'] for r in results).items())), 'candidates':results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('glb', type=Path)
    parser.add_argument('report', type=Path)
    parser.add_argument('--core', default='btouratij_core')
    parser.add_argument('--boundary',type=Path,help='Optional single WGS84 village GeoJSON feature')
    args = parser.parse_args()
    result = audit(args.glb, args.core, args.boundary)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'candidates'}, indent=2))


if __name__ == '__main__':
    main()
