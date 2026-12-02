"""Update the southwest memorial traffic island from the newer cycling footage."""

import argparse
from pathlib import Path
import shutil
import sys

import numpy as np
from scipy.spatial.transform import Rotation
from shapely import LineString, Point, Polygon
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'openlaps')]
from koura.tools.btouratij_frontages import FacadeMesh, PROJECTION, dump, latlon, location
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import read

SOURCE = 'https://www.youtube.com/watch?v=dKM7ESllB4A&t=79s, compared with the separately surveyed southwest wedge.'
POLE_ID = 'btouratij-memorial-southwest-lattice-pole'


def local_ring(ring):
    return Polygon([PROJECTION.to_local(lon, lat) for lat, lon in ring])


def lattice(anchor):
    envelope = np.array([1.18, 1.12, 9.6])
    parts = [{'kind': 'box', 'center': [0, 0, .22 / envelope[2]],
              'size': [1, 1, .44 / envelope[2]], 'material': '#997c54'}]
    corner = np.array([[-.31,-.27],[.31,-.27],[.31,.27],[-.31,.27]])

    def member(a, b, section, colour):
        a, b = np.asarray(a), np.asarray(b)
        span = b-a
        length = np.linalg.norm(span)
        rotation, _ = Rotation.align_vectors([span/length], [[0,0,1]])
        parts.append({'kind':'box','center':((a+b)/2/envelope).tolist(),
                      'size':(np.array([section,section,length])/envelope).tolist(),
                      'rotation_deg':rotation.as_euler('xyz',degrees=True).round(6).tolist(),
                      'material':colour})

    for post in corner:
        member([*post,.44], [*post,9.4], .085, '#c0a142')
    levels = np.linspace(.45, 9.4, 10)
    for i, a in enumerate(corner):
        b = corner[(i+1)%4]
        for low, high in zip(levels,levels[1:]):
            member([*a,low],[*b,high],.045,'#bc9d3d')
            member([*b,low],[*a,high],.045,'#bc9d3d')
    return {'id':POLE_ID, **location(anchor), 'heading_deg':0, 'size_m':envelope.tolist(),
            'anchor':'auto','collider':False,'shape':{'parts':parts},'state':'shape','source':SOURCE}


def storefront(output, stills, buildings):
    plan = orient(Polygon(next(row['xy'] for row in read(buildings) if row['id'] == 'ms-101')), 1)
    outline = list(plan.exterior.coords)
    if not (outline[2][0] < outline[3][0] and outline[3][1] > 3295):
        raise ValueError('The storefront no longer matches the aerial street-facing edge')
    image, _ = patch(stills, output, 'btouratij_memorial_bakery_sign', 33,
                     [[639,227],[760,183],[765,239],[643,272]], (450,165))
    entries = read(output/'buildings.json')
    record = next(row for row in entries['by_point'] if row.get('name') == 'Btouratij roof ms-c3331ba37bf7f18f')
    source = 'https://www.youtube.com/watch?v=dKM7ESllB4A&t=81s, storefront sign, glazing and low roof; aerial footprint.'
    near = np.asarray(outline[3]); direction = near - outline[2]
    direction /= np.linalg.norm(direction)
    across = direction[[1,0]] * [-1,1]
    split = near - 10.6*direction
    cut = Polygon([split-40*across,split+40*across,split+40*across+25*direction,
                   split-40*across+25*direction])
    corner = plan.intersection(cut)
    rear = plan.difference(cut.buffer(.025))
    if corner.geom_type != 'Polygon' or rear.geom_type != 'Polygon' or not 60 < corner.area < 200:
        raise ValueError('The footage does not define a valid low corner wing within the aerial outline')
    corner_ring = list(orient(corner,1).exterior.coords)
    frontage = LineString([outline[2],outline[3]])
    scores = [LineString([a,b]).intersection(frontage.buffer(.01)).length
              for a,b in zip(corner_ring,corner_ring[1:])]
    edge = int(np.argmax(scores))
    if scores[edge] < 9:
        raise ValueError('The split bakery roof no longer contains the photographed storefront')
    entries['by_point'].remove(record)
    entries['remove'].append(location(plan.representative_point().coords[0]) | {'source': source})
    old_roof = {key: record[key] for key in ('roof','roof_colour','state') if key in record}
    entries['add'].extend([
        old_roof | {'ring':list(map(latlon,list(orient(rear,1).exterior.coords)[:-1])),
                    'name':'Shop row beside the southwest splitter','height_m':9.47,
                    'source':record['source']},
        {'ring':list(map(latlon,corner_ring[:-1])),'name':'Al Salam bakery corner wing',
         'roof':'flat','roof_colour':'#7c776c','colour':'#ada090','height_m':4.58,
         'state':'textured','source':source,
         'sign':{'edge':edge,'image':image,'panel':{'center':.55,'width_m':3.55,
                                                   'height_m':.82,'bottom_m':3.30}}},
    ])
    dump(output/'buildings.json', entries)

    mesh = FacadeMesh()
    face = mesh.wall(outline[2],outline[3])
    end = face.length
    for start, span, colour in ((end-9.95, 3.85, 'edge'), (end-5.23, 4.94, 'plaster')):
        stop = start + span
        face.rectangle(start, stop, .027, .38, 2.70, 'glass')
        for x in np.linspace(start, stop, 5):
            face.box(x-.024,x+.024,.035,.09,.37,2.72,'rail')
        face.surface([(start,.06,2.96),(stop,.06,2.96),(stop,1.06,2.61),(start,1.06,2.61)],
                     colour,(0,0,1))
        face.box(start,stop,1.04,1.08,2.48,2.62,colour)
    return mesh.save(output,'btouratij-memorial-bakery-frontage',
                     'https://www.youtube.com/watch?v=dKM7ESllB4A&t=81s, storefront glazing and sloped awnings.')


def prepare(base, output, stills, survey, buildings):
    ring = read(survey)['ground_paint_lines']['separate_southwest_hatched_wedge']
    footprint = local_ring(ring)
    if not footprint.is_valid or not 25 < footprint.area < 35:
        raise ValueError('The southwest splitter no longer matches the surveyed outline')
    pole = (752.37,3295.33)
    if not footprint.buffer(-.64).covers(Point(pole)):
        raise ValueError('The lattice foundation falls outside the paved splitter')
    intersections = read(base/'junctions.json')
    junction = next(row for row in intersections if row['id'] == 'btouratij-statue-junction')
    previous = junction['splitter_islands']
    retained = [row for row in previous if not footprint.intersects(local_ring(row['ring']))]
    if len(previous)-len(retained) != 2:
        raise ValueError('Expected two older paint strips on this splitter')
    shutil.copytree(base, output)
    image, controls = patch(stills, output, 'btouratij_memorial_southwest_pavers', 31.4,
                            [[1187,544],[1434,554],[1459,611],[1182,590]], (256,192))
    retained.append({'ring':ring, 'image':image, 'kerb_material':'#a9a89c',
                     'kerb_height_m':.08,'kerb_width_m':.35,'content':[POLE_ID]})
    junction['splitter_islands'] = retained
    junction['source'] += ' ' + SOURCE
    dump(output/'junctions.json', intersections)
    landmarks = read(output/'landmarks.json')
    landmarks.append(lattice(pole))
    landmarks.append(storefront(output, stills, buildings))
    dump(output/'landmarks.json', landmarks)
    dump(output/'memorial-ride-controls.json', {'island_area_m2':footprint.area,
                                                'pavers':controls,'source':SOURCE})
    print(f'Textured southwest splitter {footprint.area:.1f} m²')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base','output','stills','survey','buildings'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    prepare(args.base,args.output,args.stills,args.survey,args.buildings)


if __name__ == '__main__':
    main()
