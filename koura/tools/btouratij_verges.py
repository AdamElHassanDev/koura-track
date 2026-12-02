"""Recover roadside shrubs and tree crowns visible in the village references."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from shapely import Point

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'openlaps')]
from koura.ride import road_tris
from koura.tools.btouratij_wall_repairs import local_asphalt
from openlaps.geo import LocalProjection


PROJECTION = LocalProjection.marco(34.3305, 35.8295, (0,0,1,1))
TOUR = 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y'
# Crown centres in the cached z19 view, on the property side visible in the tour.
PLANTS = [
    ('memorial-garden-left-canopy',(741.1,3347.4),'encino',7.6,7.4,21),
    ('memorial-garden-wall-low-1',(762.7,3324.3),'arbusto',3.7,1.9,21),
    ('memorial-garden-wall-low-2',(768.1,3327.1),'arbusto',4.4,2.6,21),
    ('carport-opposite-tree',(600.8,3463.1),'encino',7.1,8.0,57),
    ('carport-opposite-garden',(604.0,3455.7),'encino',6.8,7.6,57),
    ('carport-opposite-low-growth',(600.8,3457.3),'arbusto',4.2,2.3,57),
    ('civic-stone-wall-understorey-west',(510.7,3531.8),'arbusto',3.6,2.2,86),
    ('civic-stone-wall-understorey-east',(515.0,3530.9),'arbusto',3.9,2.4,86),
    ('civic-stone-wall-canopy',(510.6,3536.2),'encino',7.5,6.6,86),
    ('uphill-wall-lower-understorey',(418.0,3615.4),'arbusto',2.9,1.9,188),
    ('uphill-wall-middle-understorey',(420.3,3620.7),'arbusto',3.5,2.4,192),
    ('uphill-wall-upper-understorey',(424.3,3629.5),'arbusto',4.2,2.4,192),
]


def place(base, output, glb):
    source = json.loads((base/'s1_details.json').read_text(encoding='utf-8'))
    entries = source['trees']
    triangles = road_tris(glb, ('1ROAD_calzada_', '1LOOSE_calzada_'))[:,:,::2].copy()
    triangles[:,:,1] *= -1
    added = []
    for name, centre, species, crown, height, time in PLANTS:
        point = Point(*centre)
        asphalt = local_asphalt(triangles, point)
        if not asphalt.is_empty and asphalt.distance(point) < 1.15:
            raise ValueError(f'Verge crown {name} is too close to the exported driving surface')
        lon, lat = PROJECTION.to_lonlat(*centre)
        item = {'id':f'btouratij-verge-{name}', 'lat':float(lat), 'lon':float(lon),
                'species':species,'crown_m':crown,'height_m':height,'collider':False,'state':'shape',
                'source':f'{TOUR}&t={time}s and 2024 Esri z19. Crown centre measured in the aerial and checked against the visible street frontage.'}
        entries.append(item)
        added.append(item['id'])
    shutil.copytree(base,output)
    (output/'s1_details.json').write_text(json.dumps(source,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'mapped_verge_plants':len(added),'ids':added},indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('glb',type=Path)
    args = parser.parse_args()
    place(args.base,args.output,args.glb)


if __name__=='__main__':
    main()
