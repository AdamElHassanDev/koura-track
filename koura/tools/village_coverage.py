"""Inventory every Btouratij street and plot against located source frames."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
import shapely
from shapely.geometry import shape
from shapely.ops import substring

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'openlaps')]
from openlaps.geo import LocalProjection
from koura.stages import read_wgs84_area


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def read_csv(path):
    with path.open(newline='', encoding='utf-8') as stream:
        return list(csv.DictReader(stream))


def pieces(shape):
    if shape.geom_type == 'LineString':
        if shape.length > .05:
            yield shape
    elif hasattr(shape, 'geoms'):
        for part in shape.geoms:
            yield from pieces(part)


def stretches(network, scope):
    results = []
    for record in network['segments']:
        for line in pieces(shapely.LineString(record['xy']).intersection(scope)):
            stops = np.r_[np.arange(0, line.length, 50), line.length]
            if len(stops) > 2 and stops[-1]-stops[-2] < 5:
                stops = np.delete(stops, -2)
            for start, end in zip(stops[:-1], stops[1:], strict=True):
                run = substring(line, start, end)
                key = sha256(shapely.to_wkb(shapely.normalize(run), byte_order=0)).hexdigest()[:12]
                results.append({'id':key,'way_ids':record['way_ids'],'length_m':round(run.length,3),
                                'geometry':run,'evidence':[], 'plots':[]})
    return sorted(results,key=lambda r:r['id'])


def bearing_error(row, shape, point):
    if 'bearing_deg' not in row:
        return 0.0
    station = shape.project(point)
    a = np.asarray(shape.interpolate(max(0,station-1.5)).coords[0])
    b = np.asarray(shape.interpolate(min(shape.length,station+1.5)).coords[0])
    axis = np.degrees(np.arctan2(*(b-a))) % 360
    return abs((row['bearing_deg']-axis+90) % 180-90)


def village_scope(project, config, core='btouratij_core', boundary=None):
    if boundary:
        return read_wgs84_area(boundary, project)
    extent = config['fine_boxes'][core]
    x,y = project.to_local([extent['west'],extent['east'],extent['east'],extent['west']],
                           [extent['south'],extent['south'],extent['north'],extent['north']])
    return shapely.Polygon(np.column_stack((x,y)))


def inventory(network, manifests, annotations, output, boundary=None):
    config = read(ROOT/'inputs/zone.json')
    origin = config['origin']
    project = LocalProjection.marco(origin['lat'],origin['lon'],(0,0,1,1))
    scope = village_scope(project, config, boundary=boundary)
    exported = read(network)
    included = scope.intersection(shape(exported['zone']))
    rows = stretches(exported, included)
    segments = [row['geometry'] for row in rows]
    tree = shapely.STRtree(segments)
    located = {}
    for file in manifests:
        source = read(file)
        for frame in source['frames']:
            x,y = project.to_local(frame['lon'],frame['lat'])
            p = shapely.Point(float(x),float(y))
            # View direction reduces false matches at close parallel streets.
            candidates = tree.query(p,predicate='dwithin',distance=8)
            options = [(segments[i].distance(p), int(i)) for i in candidates
                       if bearing_error(frame,segments[i],p) <= 55]
            if not options:
                continue
            offset,index = min(options)
            evidence = {'time_s':frame['time_s'],'source':source['source'],'place':frame.get('place'),
                        'pose_offset_m':round(offset,2),'pose_note':frame.get('confidence', 'Approximate pose')}
            key = (source['source'],frame['time_s'])
            current = located.get(key)
            if current is None or offset < current[0]:
                located[key] = (offset,index,evidence)
    for _,index,item in located.values():
        rows[index]['evidence'].append(item)
    buildings = read_csv(ROOT/'koura/overrides/s1_buildings.csv')
    if not boundary:
        buildings = [row for row in buildings if row['core']=='A']
    plotted = []
    for building in buildings:
        lon,lat = float(building['lon']),float(building['lat'])
        east,north = project.to_local(lon,lat)
        point = shapely.Point(float(east), float(north))
        if boundary and not scope.covers(point):
            continue
        index = int(tree.nearest(point))
        distance = segments[index].distance(point)
        entry = {'id':building['id'],'lat':lat,'lon':lon,
                 'nearest_street_m':round(distance,2),'street_id':rows[index]['id'],
                 'source':building['source'],'checklist_status':building['status']}
        rows[index]['plots'].append(building['id'])
        plotted.append(entry)
    observations = []
    for file in annotations:
        for row in read(file):
            if (type(row['time_s']) is not int or not 0 <= row['time_s'] <= 1021
                    or row['confidence'] not in ('high','medium','low')
                    or row['side'] not in ('left','right','across','both','unknown')
                    or not all(isinstance(row[key], str) and row[key].strip() for key in ('kind','description'))):
                raise ValueError(f'Invalid tour annotation in {file}: {row}')
            lat, lon = row['lat'], row['lon']
            if lat is not None or lon is not None:
                if not (isinstance(lat, (int,float)) and isinstance(lon, (int,float))
                        and -90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError(f'Invalid anchor coordinates in {file}: {row}')
            observations.append(row)
    for record in rows:
        record['xy'] = list(record.pop('geometry').coords)
        record['status'] = 'frame_pose_available' if record['evidence'] else 'location_evidence_pending'
        record['evidence'].sort(key=lambda row:row['time_s'])
    counts = Counter(row['status'] for row in rows)
    covered_ids = {row['id'] for row in rows if row['evidence']}
    summary = {'scope_km2':round(scope.area/1e6,3),
               'build_ground_in_scope_km2':round(included.area/1e6,3),
               'street_stretches':len(rows),
               'built_streets_km':round(sum(r['length_m'] for r in rows)/1000,3),
               'stretch_status':dict(counts),
               'length_with_a_frame_pose_km':round(sum(r['length_m'] for r in rows if r['evidence'])/1000,3),
               'approximate_frame_poses':len(located),'building_checklist_rows':len(plotted),
               'building_rows_near_stretch_with_frame':sum(r['street_id'] in covered_ids and r['nearest_street_m'] <= 35 for r in plotted),
               'unlocated_observations':sum(r['lat'] is None for r in observations)}
    output.mkdir(parents=True,exist_ok=True)
    write(output/'coverage.json',{'summary':summary,'stretches':rows,'buildings':plotted,
                                 'tour_observations':sorted(observations,key=lambda row:row['time_s'])})
    print(json.dumps(summary,indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('road_export',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--poses',nargs='+',type=Path,required=True)
    parser.add_argument('--annotations',nargs='*',type=Path,default=[])
    parser.add_argument('--boundary',type=Path,help='Optional single WGS84 village GeoJSON feature')
    args=parser.parse_args()
    inventory(args.road_export,args.poses,args.annotations,args.output,args.boundary)


if __name__=='__main__':
    main()
