"""Apply photographed construction and garden details along the Nakhle approach."""

import argparse
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image
from shapely import LineString, Point, Polygon, box, union_all
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'openlaps'), str(ROOT/'koura')]
from koura.ride import road_tris
from koura.tools.btouratij_frontages import FacadeMesh, PROJECTION, TOUR, dump, latlon, location
from koura.tools.btouratij_memorial_ride import lattice
from koura.tools.btouratij_nakhle_approach import balcony
from koura.tools.btouratij_nakhle_ridge import RIDE, choose_outline, closest_edge, finish_south_block
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import footprint, local_asphalt, read
from koura.tools.village_audit import panels, read_core, skeleton


class BlockworkMesh(FacadeMesh):
    """Map the photographed blockwork on the vertical masonry faces."""

    def __init__(self, texture):
        super().__init__()
        # Keep the original solids at the top of a wider atlas.
        old = self.atlas
        width, height = old.size
        self.atlas = Image.new('RGB', (width, 224))
        self.atlas.paste(old, (0, 0))
        u, _ = self.swatches['concrete']
        slot = round(u*width-16)
        self.atlas.paste('#888881', (slot, 0, slot+32, height))
        self.swatches = {key: (u, v*height/224) for key,(u,v) in self.swatches.items()}
        with Image.open(texture) as photo:
            self.atlas.paste(photo.resize((width, 192), Image.Resampling.LANCZOS), (0, 32))

    def surface(self, points, material, direction):
        super().surface(points, material, direction)
        if material != 'limestone' or abs(direction[2]) > .01:
            return
        count = len(points)
        vertices = np.asarray(self.vertices[-count:])
        horizontal = vertices[:, :2] @ np.array([-direction[1], direction[0]])
        elevation = vertices[:, 2]
        u = (horizontal-horizontal.min())/np.ptp(horizontal)
        v = (elevation.max()-elevation)/np.ptp(elevation)
        self.uv[-count:] = np.column_stack([.008+.984*u, (33+189*v)/224]).tolist()


def shell(destination, texture, asphalt):
    # The 2024 aerial marks the graded pad. The swept 2026 view defines the
    # street-facing alignment and proportions of the later construction.
    a, b = (245.7,4098.4), (256.4,4081.8)
    model = BlockworkMesh(texture)
    face = model.wall(a,b)
    length = face.length
    depth = 10.65
    rear = (np.asarray([a,b]) - depth*face.outside).tolist()
    ground = orient(Polygon([a,b,*reversed(rear)]),1)
    clearance = ground.distance(asphalt)
    if clearance < 2.0:
        raise ValueError('The photographed construction plot needs a setback from the road')
    face.box(0,length,-depth,.02,.00,.73,'concrete')
    for level in (.73,3.34,6.02):
        face.box(-.13,length+.12,-depth-.10,.35,level,level+.19,'concrete')
        bottom, top = level+.19,level+2.61
        # Eight cast supports enclose open rectangular bays and two broad
        # runs of block infill. The photographed openings are left open.
        for x in (.19,3.24,5.70,8.43,10.66,13.44,16.34,length-.19):
            face.box(x-.17,x+.17,-.38,.056,bottom,top,'concrete')
        for left,right in ((.36,3.07),(5.87,8.26),(10.83,13.27),(16.51,length-.36)):
            face.box(left,right,-.24,.012,bottom,top,'limestone')
        for x in (.20,length-.21):
            face.box(x-.17,x+.18,-depth,-.38,bottom,top,'limestone')
        face.box(.30,length-.30,-depth-.14,-depth+.12,bottom,top,'limestone')
    face.box(-.15,length+.17,-depth-.20,.41,8.62,8.85,'concrete')
    face.box(2.8,3.1,-3.6,-.35,.76,8.62,'concrete')
    landmark = model.save(destination,'nakhle-ridge-unfinished-blockwork',
        f'{RIDE}&t=42s and Esri z19. Three open levels, masonry panels and projecting concrete slabs. Dimensions estimated from the 2026 ride.')
    landmark['collider'] = True
    return landmark, {'footprint_m2':ground.area,'road_clearance_m':clearance}


def gate(destination, a, b, *, name, seconds, material):
    mesh=FacadeMesh()
    face=mesh.wall(a,b)
    edge=face.length
    for x in (.19,edge-.19):
        face.box(x-.19,x+.19,-.24,.24,.00,2.30,'trim')
        face.box(x-.225,x+.225,-.26,.26,2.28,2.43,'edge')
    face.box(.39,edge-.39,-.025,.035,.09,.58,material)
    for z in (.60,1.26,1.97):
        face.box(.39,edge-.39,-.041,.046,z,z+.052,material)
    for x in np.arange(.45,edge-.44,.145):
        face.box(x-.013,x+.013,-.025,.026,.57,2.08,material)
        face.surface([(x-.04,.029,2.04),(x+.04,.029,2.04),(x,.029,2.17)],material)
    return mesh.save(destination,name,
        f'{TOUR if seconds>180 else RIDE}&t={seconds}s. Panels and paired masonry piers preserved at the photographed vehicle opening.')


def villa_relief(destination, outline):
    ring = list(outline.exterior.coords)
    longest = max(((a,b) for a,b in zip(ring[:-1],ring[1:],strict=True)),
                  key=lambda e: LineString(e).length if min(e[0][0],e[1][0]) < 345 else 0)
    mesh=FacadeMesh()
    face=mesh.wall(*longest)
    length=face.length
    for x in (length*.21,length*.77):
        face.rectangle(x-1.10,x+1.10,.045,4.69,6.31,'glass')
        face.box(x-1.26,x+1.26,.02,.29,6.37,6.53,'edge')
        face.box(x-1.17,x+1.17,.02,.18,4.60,4.77,'trim')
    centre=length*.49
    face.rectangle(centre-.72,centre+.72,.044,4.57,6.04,'recess')
    balcony(face,centre-1.61,centre+1.61,4.36,.96,posts=[])
    face.box(centre-1.66,centre+1.66,-.03,.58,6.80,7.04,'trim')
    return mesh.save(destination,'btouratij-upper-terrace-villa-relief',
                     f'{TOUR}&t=252s. Two square dark windows, recessed central balcony and pale window caps.')


def prepare(base, output, stills, ride, features, glb):
    shutil.copytree(base,output)
    xyz=road_tris(glb,('1ROAD_calzada_', '1LOOSE_calzada_'))[:,:,::2].copy()
    xyz[:,:,1]*=-1
    landmarks=read(output/'landmarks.json')
    walls=read(output/'walls.json')
    details=read(output/'s1_details.json')
    buildings=read(output/'buildings.json')
    report={'wall_clearance_m':{},'photos':{}}
    blocks,report['photos']['gray block'] = patch(
        ride,output,'nakhle_unfinished_concrete_blocks',45,
        [[1427,135],[1456,128],[1459,184],[1429,193]],(245,368))
    gray,data=shell(output,output/blocks,local_asphalt(xyz,Point(250,4088)))
    landmarks.append(gray)
    report['gray_shell']=data
    concrete,report['photos']['garden wall'] = patch(
        stills,output,'btouratij_garden_wall_panels',243,
        [[1538,562],[1647,548],[1656,718],[1543,725]],(320,440))
    villa_stone,report['photos']['cream ashlar'] = patch(
        stills,output,'btouratij_terrace_cream_ashlar',252,
        [[1203,423],[1239,419],[1241,453],[1204,457]],(360,240))
    terrace='facades/btouratij_upper_dry_limestone.jpg'
    geometry=[
        ('iron-gate-garden-south',[(346.0,3809.0),(344.8,3816.0),(343.2,3820.7)],1.55,concrete,241),
        ('iron-gate-garden-north',[(341.8,3825.6),(340.0,3831.0),(338.6,3837.7),(337.4,3842.7)],1.61,concrete,243),
        ('screened-terrace-south',[(336.5,3846.8),(335.2,3853.7),(333.0,3860.5),(330.4,3868.0)],1.12,concrete,247),
        ('screened-terrace-stone',[(330.4,3868.0),(328.1,3875.1),(325.6,3881.1),(322.7,3887.0),
                                  (320.0,3893.0),(317.3,3898.0),(315.1,3902.5)],.66,terrace,255),
        ('pine-parcel-return',[(315.1,3902.5),(312.1,3909.1),(309.5,3915.0),(307.5,3921.0)],.58,terrace,255),
    ]
    for name,coords,height,image,t in geometry:
        line=LineString(coords)
        row={'id':f'btouratij-upper-{name}','line':list(map(latlon,coords)),'height_m':height,
             'thickness_m':.28,'material':'limestone','state':'textured','image':image,
             'photo_repeat_m':2.35,'collider':True,
             'source':f'{TOUR}&t={t}s. Capped garden boundary and driveway opening matched against the aerial verge.'}
        gap=footprint(line,row).distance(local_asphalt(xyz,line))
        if gap<.28:
            raise ValueError(f'{name} overlaps the reserved road verge ({gap:.2f} m)')
        report['wall_clearance_m'][name]=gap
        walls.append(row)
    dump(output/'walls.json',walls)
    landmarks.append(gate(output,(341.8,3825.6),(343.2,3820.7),
                          name='btouratij-upper-iron-driveway-gate',seconds=241,material='rail'))
    landmarks.append(gate(output,(264.4,4029.0),(266.0,4023.0),
                          name='nakhle-pink-block-first-driveway-gate',seconds=35,material='glass'))

    footprints={item['id']:orient(Polygon(item['xy']),1) for item in read(features)
                if item['id'] in {'ms-23','ms-68'}}
    if footprints.keys() != {'ms-23','ms-68'}:
        raise ValueError('Both photographed garden frontages must exist in the aerial inventory')
    for key, outline in footprints.items():
        point=outline.representative_point()
        old=[r for r in buildings['by_point']
             if outline.covers(Point(PROJECTION.to_local(r['lon'],r['lat'])))]
        if len(old)>1:
            raise ValueError(f'{key} has duplicate building entries')
        row=old[0] if old else location(point.coords[0])
        row.pop('levels',None)
        row.update(name=f'Upper olive-terrace frontage {key}',height_m=7.5 if key=='ms-23' else 8.3,
                   roof='flat',roof_colour='#c1b7a6',colour='#c3b59f',state='textured',
                   source=f'{TOUR}&t={241 if key=="ms-23" else 252}s. Light ashlar and flat roof; visible height estimated.',
                   facades=[{'edge':i,'image':villa_stone,'fit':'tile'}
                            for i in range(len(outline.exterior.coords)-1)])
        if not old:
            buildings['by_point'].append(row)
    landmarks.append(villa_relief(output,footprints['ms-68']))

    # The ride passes the pink complex in two distinct sections. Match the
    # second wing independently so the south block cannot absorb its windows.
    campus = read_core(glb,box(155,4036,250,4115))['building']
    north = choose_outline(skeleton(panels(campus,1.2)),(204,4075),'pink north wing')
    ring = list(north.exterior.coords)
    front = closest_edge(ring,(245,4076),23.)
    masonry = 'facades/finish_south_block_plaster.jpg'
    north_source = f'{RIDE}&t=44s and Esri z19. Pink second wing, photographed glazing and horizontal shades.'
    buildings['by_point'].append({
        **location(north.representative_point().coords[0]),
        'name':'Pink complex second wing','height_m':12.55,'colour':'#bc9387',
        'roof':'flat','roof_colour':'#b7aa9d','state':'textured','source':north_source,
        'facades':[{'edge':i,'image':masonry,'fit':'tile'} for i in range(len(ring)-1)],
    })
    landmarks.append(finish_south_block(output,ring,front,identifier='nakhle-approach-second-wing-shades'))
    report['north_wing_street_face_m'] = LineString(ring[front:front+2]).length
    dump(output/'buildings.json',buildings)

    for index,(xy,seconds,colour) in enumerate([
        ((283.5,3970.0),32,'#ab8c4f'),((339.0,3847.3),18,'#806456')
    ],1):
        point=Point(xy)
        if point.distance(local_asphalt(xyz,point))<.80:
            raise ValueError('A surveyed lattice pole sits too close to the road')
        pole=lattice(xy)
        pole.update(id=f'nakhle-approach-observed-mast-{index}',anchor='terrain',
                    source=f'{RIDE}&t={seconds}s. Roadside lattice mast with photographed paint colour.')
        for part in pole['shape']['parts'][1:]:
            part['material']=colour
        landmarks.append(pole)
    dump(output/'landmarks.json',landmarks)

    for index,(xy,height,crown,kind) in enumerate([
        ((339.4,3833.4),3.6,2.75,'encino'),((338.6,3838.5),3.6,2.75,'encino'),
        ((337.3,3843.7),3.5,2.7,'encino'),((333.6,3862.0),4.1,3.0,'pino'),
        ((330.8,3872.0),5.6,3.6,'pino'),((328.3,3880.0),6.2,3.9,'pino'),
        ((323.8,3888.0),6.8,4.1,'pino'),((320.0,3897.5),6.0,3.5,'pino'),
        ((291.2,3994.9),4.6,3.6,'olivo')
    ],1):
        point=Point(xy)
        if point.distance(local_asphalt(xyz,point))<1.0:
            raise ValueError(f'Garden tree {index} is too close to the surveyed road')
        details['trees'].append({'id':f'nakhle-garden-tree-{index}',**location(xy),
            'species':kind,'height_m':height,'crown_m':crown,'state':'shape',
            'source':f'{TOUR}&t=243s and {RIDE}&t=33s. Visible verge or garden tree with estimated crown spread.'})

    for name, coords, source in [
        ('garden-gate-entry',[(340.0,3819.9),(343.1,3818.6),(344.8,3820.2),
                             (342.7,3827.3),(339.2,3825.4)],f'{TOUR}&t=241s'),
        ('pink-first-gate-entry',[(266.2,4021.9),(272.1,4022.8),(270.0,4030.2),
                                 (263.3,4029.6)],f'{RIDE}&t=35s'),
    ]:
        details['paved_surfaces'].append({
            'id':f'nakhle-approach-{name}','state':'shape','surface':'concrete',
            'ring':list(map(latlon,coords)), 'source':source+'. Photographed driveway transition.',
        })

    road=read(glb.with_suffix('.roads.json'))['segments']
    area=box(130,3690,450,4170)
    corridor=union_all([LineString(row['xy']).intersection(area)
                        for row in road if 628054537 in row['way_ids']]).buffer(2.0)
    if corridor.geom_type!='Polygon':
        raise ValueError('The filmed road must have a connected surveyed envelope')
    details.setdefault('surveyed_roadside_sections', []).append({
        'id':'btouratij-mosque-to-nakhle-seen-roadside','state':'shape',
        'ring':list(map(latlon,list(corridor.exterior.coords)[:-1])),
        'source':f'{TOUR}&t=219s and {RIDE}&t=32s. Disable guessed roadside furniture where both verges are visible.',
    })
    dump(output/'s1_details.json',details)
    dump(output/'nakhle-frontage-detail-controls.json',report)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('base','output','stills','ride','features','glb'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.base,args.output,args.stills,args.ride,args.features,args.glb)


if __name__=='__main__':
    main()
