"""Fix an overlapping outbuilding and ground intrusion found by the Btouratij audit."""

import argparse
from pathlib import Path
import shutil
import sys

from shapely import Point, box
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'koura'), str(ROOT / 'openlaps')]
from koura.tools.btouratij_frontages import dump, latlon, location
from koura.tools.village_audit import panels, read, read_core, skeleton


SITE = (1584.075, 4174.820)
SOURCE = 'Esri World Imagery z19 and measured overlap between the northeast house and outbuilding.'


def repair(base, output, glb):
    x, y = SITE
    building_mesh = read_core(glb, box(x - 35, y - 35, x + 35, y + 35))['building']
    footprints = skeleton(panels(building_mesh, 1.6))
    shared = sorted((p for p in footprints if p.covers(Point(SITE))), key=lambda p: p.area)
    if len(shared) != 2:
        raise ValueError('The two overlapping exported footprints could not be recovered')
    outbuilding, house = shared
    overlap = outbuilding.intersection(house).area
    trimmed = outbuilding.difference(house.buffer(.025))
    if not (1 < overlap < 2 and trimmed.geom_type == 'Polygon' and trimmed.area > .9 * outbuilding.area):
        raise ValueError('The overlap is different from the confirmed roof trace')
    shutil.copytree(base, output)
    path = output / 'buildings.json'
    rows = read(path)
    rows['remove'].append(location(trimmed.representative_point().coords[0]) | {'source': SOURCE})
    rows['add'].append({
        'name': 'Small outbuilding adjoining the northeast Btouratij house',
        'ring': list(map(latlon, list(orient(trimmed).exterior.coords)[:-1])),
        'levels': 1, 'roof': 'flat', 'colour': '#afa593', 'roof_colour': '#9b958a',
        'state': 'shape', 'source': SOURCE,
    })
    dump(path, rows)
    detail_path = output / 's1_details.json'
    details = read(detail_path)
    details.setdefault('terrain_clearances', []).append({
        'id': 'btouratij-northeast-road-ground-clearance', 'state': 'shape',
        **location((1235.033, 4283.632)), 'radius_m': 3.4, 'lower_by_m': .28,
        'source': 'The village export audit measured terrain 9 cm above the finished road at this junction.',
    })
    dump(detail_path, details)
    return overlap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('base', 'output', 'glb'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(f'Removed {repair(args.base, args.output, args.glb):.3f} m² of footprint overlap')


if __name__ == '__main__':
    main()
