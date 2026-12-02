"""Rebuild the roadside wing and glass entrance of the uphill ashlar house."""

import argparse
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image
from shapely import LineString, Polygon
from shapely.affinity import translate
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'openlaps'), str(ROOT / 'koura')]
from koura.ride import road_tris
from koura.footage.rectify import rectify
from koura.tools.btouratij_frontages import FacadeMesh, dump, frontage_window, latlon, location
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import local_asphalt, read

SOURCE = 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y&t=198s, tracked street-tour corners and Esri World Imagery z19.'
PLAN = [(439.48, 3650.06), (450.40, 3647.35), (453.90, 3664.10), (438.20, 3670.25), (431.30, 3666.00)]


def front_details(front, side, stills, output):
    mesh = FacadeMesh()
    swatch_width, swatch_height = mesh.atlas.size
    atlas = Image.new('RGB', (swatch_width + 3*256, 256))
    atlas.paste(mesh.atlas, (0, 0))
    atlas_width, atlas_height = atlas.size
    mesh.swatches = {key: (u*swatch_width/atlas_width, v*swatch_height/atlas_height)
                     for key, (u, v) in mesh.swatches.items()}
    mesh.atlas = atlas
    face = mesh.wall(*front.coords)
    lane = mesh.wall(*side.coords)
    end = face.length

    def glazing(index, left, right, low, high, quad):
        x = swatch_width + 256*index
        with Image.open(stills/'198.png') as photo:
            image, _ = rectify(photo, {'image_points_px': quad, 'output_size_px': [256, 256],
                                     'rectified_points_px': [[0,0],[255,0],[255,255],[0,255]]})
        atlas.paste(image, (x, 0))
        face.rectangle(left, right, .045, low, high, 'glass')
        u0, u1 = (x+.5)/atlas_width, (x+255.5)/atlas_width
        v0, v1 = .5/atlas_height, 255.5/atlas_height
        mesh.uv[-4:] = [(u0,v1), (u1,v1), (u1,v0), (u0,v0)]
    # The photographed balcony and deep flat cornice extend over the stair and bay.
    face.box(.05, end-.07, -.045, 1.28, 3.00, 3.24, 'plaster')
    face.box(.05, end-.07, -.045, 1.51, 5.55, 5.83, 'plaster')
    face.box(.12, end-.10, 1.08, 1.15, 4.02, 4.08, 'rail')
    for x in np.arange(.19, end-.1, .18):
        face.box(x-.011, x+.011, 1.09, 1.14, 3.24, 4.05, 'rail')
    bays = [(.38, 3.58, [[289,403],[483,401],[485,568],[290,569]]),
            (6.12, end-.50, [[718,402],[982,405],[986,576],[714,578]])]
    for index, (start, stop, quad) in enumerate(bays):
        glazing(index, start, stop, 1.11, 2.91, quad)
        for x in np.linspace(start, stop, 4):
            face.box(x-.025, x+.025, .035, .078, 1.11, 2.94, 'rail')
        face.box(start, stop, .035, .12, 1.05, 1.14, 'trim')
    glazing(2, 4.05, 5.88, .99, 2.91, [[541,400],[658,396],[660,601],[545,604]])
    for x in (4.08, 4.98, 5.85):
        face.box(x-.025, x+.025, .035, .085, 1.01, 2.94, 'rail')
    for step in range(6):
        face.box(3.93, 6.02, .005, 1.5-.23*step, 0, .17*(step+1), 'trim')
    for x in (3.88, 6.07):
        face.box(x-.025, x+.025, .23, .28, 1.02, 1.95, 'rail')
        face.box(x-.025, x+.025, 1.46, 1.51, .15, 1.07, 'rail')
        face.surface([(x, .26, 1.90), (x, 1.49, 1.03), (x, 1.49, .97), (x, .26, 1.84)], 'rail', (1, 0, 0))
    for at, z, width, height in ((4.55, 1.37, 1.34, .92), (9.35, 1.26, 1.46, .86),
                                 (4.55, 3.92, 1.04, .90), (9.35, 3.88, 1.05, .92)):
        frontage_window(lane, at, z, width, height)
        if z < 2:
            for x in np.arange(at-width/2+.07, at+width/2, .13):
                lane.box(x-.013, x+.013, .065, .12, z+.07, z+.50, 'rail')
    lane.box(.05, lane.length-.05, .005, .055, .06, .57, 'edge')
    return mesh.save(output, 'btouratij-ashlar-house-glazed-entry', SOURCE)


def rebuild(base, output, stills, buildings, glb):
    existing = Polygon(next(row['xy'] for row in read(buildings) if row['id'] == 'ms-181'))
    # Match the satellite stair outline while keeping the observed wall angle.
    # The road-centre registration alone puts this façade over the asphalt.
    wing = translate(Polygon(PLAN), xoff=2.75)
    extended = existing.union(wing)
    if extended.geom_type != 'Polygon' or not extended.is_valid or wing.intersection(existing).area < 20:
        raise ValueError('The traced roadside wing does not join the aerial footprint')
    points = list(orient(extended).exterior.coords)
    frontage = list(wing.exterior.coords)
    front = LineString(frontage[:2])
    side = LineString([frontage[-2], frontage[0]])
    road = road_tris(glb, ('1ROAD_calzada_', '1LOOSE_calzada_'))[:, :, ::2].copy()
    road[:, :, 1] *= -1
    asphalt = local_asphalt(road, side)
    clearance = wing.distance(asphalt)
    porch_edge = list(front.offset_curve(-1.6).coords)
    porch = Polygon([*front.coords, *reversed(porch_edge)])
    if clearance < .7 or porch.intersects(asphalt):
        raise ValueError('The reconstructed façade or entrance projects over the road')
    shutil.copytree(base, output)
    stone, controls = patch(stills, output, 'btouratij_ashlar_roadside_house', 207,
                            [[1225, 341], [1476, 37], [1509, 262], [1238, 485]], (390, 120))
    entries = read(output / 'buildings.json')
    entries['by_point'] = [row for row in entries['by_point']
                           if row.get('name') != 'Btouratij roof ms-7cc57321c715294d']
    entries['remove'] = [row for row in entries['remove']
                         if row.get('name') != 'Replace Microsoft footprint block with the surveyed B4 stone/glazed asset']
    entries['remove'].append(location(existing.representative_point().coords[0]) | {'source': SOURCE})
    entries['add'].append({
        'name': 'Ashlar house with a glazed entrance on the uphill bend',
        'ring': list(map(latlon, points[:-1])), 'levels': 2, 'roof': 'flat',
        'colour': '#c1b49b', 'roof_colour': '#aeaa98', 'state': 'textured', 'source': SOURCE,
        'facades': [{'edge': i, 'image': stone, 'fit': 'tile'} for i, (a, b) in enumerate(zip(points, points[1:]))
                    if LineString([a, b]).intersection(wing.buffer(.02)).length >
                    .8 * LineString([a, b]).length],
    })
    entries['by_osm_id']['w1475002604'] = entries['by_osm_id'].get('w1475002604', {}) | {
        'bell_tower': False, 'source': 'Mapped church and Esri z19 roof outline. No tower is visible on the roof trace.',
    }
    dump(output / 'buildings.json', entries)
    landmarks = [row for row in read(output / 'landmarks.json')
                 if row['id'] != 'btouratij-mosque-uphill-b4-stone-glass-house']
    landmarks.append(front_details(front, side, stills, output))
    dump(output / 'landmarks.json', landmarks)
    details = read(output / 's1_details.json')
    apron = Polygon([*front.coords, *reversed(front.offset_curve(-4.45).coords)])
    if apron.difference(asphalt).area < 20:
        raise ValueError('The entrance forecourt does not meet its roadside footprint')
    for row in details['paved_surfaces']:
        if row['id'] == 'btouratij-mosque-uphill-b4-apron':
            row.update(ring=list(map(latlon, list(apron.exterior.coords)[:-1])), source=SOURCE)
            break
    else:
        raise ValueError('The original duplicate apron could not be found')
    dump(output / 's1_details.json', details)
    dump(output / 'ashlar-house-controls.json', {'image': controls, 'wing_clearance_m': clearance,
         'wing_added_m2': extended.area-existing.area})
    print(f'Extended the mapped house by {extended.area-existing.area:.1f} m² with {clearance:.2f} m wall clearance')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base', 'output', 'stills', 'buildings', 'glb'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rebuild(args.base, args.output, args.stills, args.buildings, args.glb)


if __name__ == '__main__':
    main()
