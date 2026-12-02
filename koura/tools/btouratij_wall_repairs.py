"""Fit documented Btouratij walls to the exported asphalt and extend the uphill wall."""

import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from shapely import LineString, polygons, union_all
from shapely.ops import substring

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from koura.ride import road_tris
from openlaps.geo import LocalProjection


PROJECTION = LocalProjection.marco(34.3305, 35.8295, (0, 0, 1, 1))
UPHILL = [(418.8,3612.45), (421.1,3616.05), (425.0,3621.0), (429.0,3627.0), (431.4,3630.3)]
TOUR = 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y'
OFFSETS = {'btouratij-memorial-corner-wall': 1.51, 'btouratij-carport-far-retaining-wall': .70}


def latlon(point):
    lon, lat = PROJECTION.to_lonlat(*point)
    return [round(float(lat), 8), round(float(lon), 8)]


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def local_asphalt(triangles, line):
    xmin, ymin, xmax, ymax = line.buffer(6).bounds
    x, y = triangles.transpose(2, 0, 1)
    relevant = ((x.max(axis=1) >= xmin) & (x.min(axis=1) <= xmax)
                & (y.max(axis=1) >= ymin) & (y.min(axis=1) <= ymax))
    return union_all(polygons(triangles[relevant]))


def footprint(line, row):
    start = 0.0
    runs = []
    for gap in row.get('gaps', []):
        runs.append(substring(line, start, gap['start_m']))
        start = gap['end_m']
    runs.append(substring(line, start, line.length))
    return union_all([part.buffer(row['thickness_m']/2, cap_style='flat', join_style='mitre', mitre_limit=2)
                      for part in runs])


def repair(base, destination, glb):
    xy = road_tris(glb)[:, :, ::2].copy()
    xy[:, :, 1] *= -1
    walls = read(base/'walls.json')
    report = []
    pending = set(OFFSETS)
    for row in walls:
        name = row['id']
        if name not in OFFSETS:
            continue
        pending.remove(name)
        line = LineString([PROJECTION.to_local(lon,lat) for lat,lon in row['line']])
        asphalt = local_asphalt(xy, line)
        before = footprint(line, row).intersection(asphalt).area
        shifted = line.offset_curve(OFFSETS[name], join_style='mitre', mitre_limit=2)
        if shifted.geom_type != 'LineString' or not shifted.is_simple:
            raise ValueError(f'Offset breaks the visible wall run for {name}')
        if 'gaps' in row:
            row['gaps'] = [{k:float(shifted.project(line.interpolate(value))) for k,value in gap.items()}
                           for gap in row['gaps']]
        after = footprint(shifted, row)
        gap = after.distance(asphalt)
        if gap < .03:
            raise ValueError(f'{name} needs more than {OFFSETS[name]:g} m to clear asphalt')
        row['line'] = list(map(latlon, shifted.coords))
        row['source'] += ' Moved toward the photographed property side to clear the exported asphalt. Original vehicle openings retained.'
        report.append({'id':name,'before_overlap_m2':round(before,4),'after_overlap_m2':0,
                       'minimum_asphalt_clearance_m':round(gap,4),'alignment_offset_m':OFFSETS[name]})
    if pending:
        raise ValueError(f'Authoring base is missing wall IDs {sorted(pending)}')
    line = LineString(UPHILL)
    new = {'id':'btouratij-uphill-olive-retaining-continuation','line':list(map(latlon, UPHILL)),
           'height_m':1.85,'thickness_m':.27,'material':'limestone','collider':True,
           'image':'facades/btouratij_mosque_uphill_b2_wall.jpg','photo_repeat_m':2.2,
           'source':f'{TOUR}&t=188s and 2024 Esri z19. Continue the pale rough limestone left of the villa gate, under the trees. Height estimated.',
           'state':'textured'}
    gap = footprint(line,new).distance(local_asphalt(xy,line))
    if gap < .25 or not (base/new['image']).is_file():
        raise ValueError('The traced uphill wall has no safe road clearance or texture')
    walls.append(new)
    report.append({'id':new['id'],'length_m':round(line.length,3),'minimum_asphalt_clearance_m':round(gap,4)})
    details = read(base/'s1_details.json')
    lat,lon = latlon((424.65,3626.85))
    details['trees'].append({'id':'btouratij-uphill-wall-canopy','lat':lat,'lon':lon,'species':'pino',
                             'crown_m':6.2,'height_m':6.6,'collider':False,'state':'shape',
                             'source':f'{TOUR}&t=192s and Esri z19. Rounded canopy just above the retaining wall.'})
    shutil.copytree(base, destination)
    write(destination/'walls.json',walls)
    write(destination/'s1_details.json',details)
    write(destination/'wall-repair-audit.json',report)
    print(json.dumps(report,indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('glb', type=Path)
    args = parser.parse_args()
    repair(args.base,args.destination,args.glb)


if __name__ == '__main__':
    main()
