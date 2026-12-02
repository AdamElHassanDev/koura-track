"""Apply the filmed Nakhle approach façades and their roadside enclosure."""

import argparse
from pathlib import Path
import shutil
import sys

import numpy as np
from shapely import LineString, Point, box, union_all
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'openlaps'), str(ROOT/'koura')]
from koura.ride import road_tris
from koura.tools.btouratij_frontages import FacadeMesh, PROJECTION, dump, latlon, location
from koura.tools.btouratij_nakhle_approach import balcony
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import footprint, local_asphalt, read
from koura.tools.village_audit import panels, read_core, skeleton

RIDE = 'https://www.youtube.com/watch?v=_MhRX5NSwLU'


def source(time, description):
    return f'{RIDE}&t={time}s and Esri z19. {description}'


def choose_outline(polygons, xy, name):
    matches = [p for p in polygons if p.covers(Point(xy))]
    if len(matches) != 1:
        raise ValueError(f'{name} did not resolve to one exported aerial outline')
    return orient(matches[0], 1)


def closest_edge(outline, target, minimum):
    edges = [LineString([a,b]) for a,b in zip(outline[:-1],outline[1:],strict=True)]
    return min((i for i,e in enumerate(edges) if e.length >= minimum),
               key=lambda i: edges[i].distance(Point(target)))


def finish_south_block(output, ring, front, *, identifier="nakhle-approach-pink-block-shade-hoods"):
    mesh = FacadeMesh()
    a, b = ring[front], ring[front+1]
    face = mesh.wall(a,b)
    for floor in (1.32, 4.32, 7.32, 10.32):
        for x in np.linspace(2.28, face.length-2.28, 7):
            face.rectangle(x-1.64,x+1.64,.031,floor,floor+1.30,'glass')
            face.box(x-1.72,x+1.72,.016,.18,floor-.17,floor-.04,'trim')
            for d in (-1.58,-.79,0,.79,1.58):
                face.box(x+d-.025,x+d+.025,.029,.062,floor,floor+1.31,'trim')
            face.box(x-1.77,x+1.77,-.03,.51,floor+1.34,floor+1.49,'edge')
            face.box(x-1.78,x+1.78,.42,.52,floor+1.49,floor+1.58,'trim')
    face.box(.08,face.length-.08,-.05,.20,12.43,12.63,'trim')
    return mesh.save(output,identifier,
                     source(35,'Four rows of glazing with projecting horizontal shades. Window spans estimated from the ride.'))


def finish_orange_house(output, ring, front):
    mesh = FacadeMesh()
    face = mesh.wall(ring[front],ring[front+1])
    for x in (face.length*.24,face.length*.72):
        left,right = x-2.04,x+2.04
        for floor in (3.19,6.15,9.10):
            balcony(face,left,right,floor,.91,posts=[])
            for window in (x-.90,x+.74):
                face.rectangle(window-.47,window+.47,.029,floor+.13,floor+1.97,'glass')
                face.box(window-.52,window+.52,.018,.097,floor+1.97,floor+2.02,'trim')
            # The lower balcony face is rounded with a pale solid fascia.
            curve = [(x+2.04*np.cos(t),.93+.77*np.sin(t)) for t in np.linspace(0,np.pi,13)]
            for (u,v),(uu,vv) in zip(curve[:-1],curve[1:],strict=True):
                face.surface([(u,v,floor-.22),(uu,vv,floor-.22),
                              (uu,vv,floor+.10),(u,v,floor+.10)],'limestone')
                face.surface([(x,.92,floor),(u,v,floor),(uu,vv,floor)],'limestone',(0,0,1))
                face.surface([(x,.92,floor-.22),(u,v,floor-.22),(uu,vv,floor-.22)],'limestone',(0,0,-1))
        # Dark arched glazing below the nearest balcony.
        spring, radius = 1.63, .66
        arch = [(x+radius*np.cos(t),spring+radius*np.sin(t)) for t in np.linspace(0,np.pi,17)]
        face.rectangle(x-radius,x+radius,.026,.24,spring,'recess')
        for (a,h),(b,j) in zip(arch[:-1],arch[1:],strict=True):
            face.surface([(x,.026,spring),(a,.026,h),(b,.026,j)],'recess')
        for d in np.linspace(-.57,.57,7):
            face.box(x+d-.012,x+d+.012,.036,.07,.24,spring+np.sqrt(radius**2-d**2),'rail')
    return mesh.save(output,'nakhle-approach-orange-house-balconies',
                     source(63,'Round pale balconies and recessed ground-level arched openings. Their depth is estimated.'))


def prepare(base, output, stills, glb):
    shutil.copytree(base, output)
    area = box(130,3970,280,4200)
    building_parts = read_core(glb,area)['building']
    outlines = skeleton(panels(building_parts,1.2))
    buildings = read(output/'buildings.json')
    landmarks = read(output/'landmarks.json')
    details = read(output/'s1_details.json')
    walls = read(output/'walls.json')
    controls = {'frontages': [],'walls': [],'photos': {}}
    triangles = road_tris(glb,('1ROAD_calzada_','1LOOSE_calzada_'))[:,:,::2].copy()
    triangles[:,:,1] *= -1

    pink = choose_outline(outlines,(248,4016),'pink block')
    amber = choose_outline(outlines,(215,4150),'orange house')
    finish_specs = [
        (pink,(262,4030),'Pink block on the Nakhle approach',12.55,'#bc9387','#b7aa9d',
         35,[[664,189],[684,189],[686,214],[665,217]],finish_south_block),
        (amber,(211,4143),'Orange and yellow house at the crest',12.62,'#c99648','#a39b8c',
         58,[[1488,51],[1537,51],[1536,96],[1490,96]],finish_orange_house),
    ]
    for outline,target,name,height,colour,roof,t,quad,finish in finish_specs:
        ring = list(outline.exterior.coords)
        site = outline.representative_point()
        front = closest_edge(ring,target,23.)
        image, photo = patch(stills,output,finish.__name__+'_plaster',t,quad,(300,280))
        controls['photos'][name] = photo
        old = [row for row in buildings['by_point']
               if outline.covers(Point(PROJECTION.to_local(row['lon'],row['lat'])))]
        if len(old) > 1:
            raise ValueError(f'{name} has overlapping authoring rows')
        row = old[0] if old else location(site.coords[0])
        for key in ('levels','roof_levels'):
            row.pop(key,None)
        row.update(name=name,height_m=height,colour=colour,roof='flat',roof_colour=roof,
                   facades=[{'edge':i,'image':image,'fit':'tile'} for i in range(len(ring)-1)],
                   source=source(t,'Aerial footprint. Finish and floor count from the street-level ride.'),
                   state='textured')
        if not old:
            buildings['by_point'].append(row)
        landmarks.append(finish(output,ring,front))
        controls['frontages'].append({'name':name,'ground_outline_m2':outline.area,'front_length_m':
                                      LineString(ring[front:front+2]).length})
    dump(output/'buildings.json',buildings)

    plaster, controls['photos']['pink block boundary'] = patch(
        stills,output,'nakhle-pink-block-concrete',35,
        [[277,273],[528,271],[528,316],[278,319]],(500,300))
    runs = [
        ('pink-block-south-boundary', ((279.0,3970.0),(276.5,3983.0),(272.6,4000.0),
                                      (270.6,4010.0),(266.0,4023.0)),1.44,35),
        ('pink-block-north-boundary', ((264.4,4029.0),(261.8,4039.0),(258.2,4047.0),
                                      (253.9,4055.8),(248.4,4066.4),(244.5,4074.4)),1.48,45),
        ('ridge-courtyard-wall', ((240.9,4080.3),(235.0,4089.3),(230.8,4096.4),
                                  (225.1,4104.8),(219.2,4111.5)),1.28,54),
        ('ridge-pine-enclosure', ((212.9,4118.5),(206.3,4125.1),(196.3,4134.0),
                                  (184.8,4142.8),(172.3,4151.0),(159.3,4158.0)),.50,63),
    ]
    for name,xy,height,time in runs:
        line = LineString(xy)
        wall = {'id':f'nakhle-approach-{name}','line':list(map(latlon,xy)),'height_m':height,
                'thickness_m':.30,'material':'#b0a395','image':plaster,'photo_repeat_m':2.6,
                'state':'textured','collider':True,'source':source(time,'Roadside property enclosure. The two vehicle openings are retained.')}
        clearance = footprint(line,wall).distance(local_asphalt(triangles,line))
        if clearance < .20:
            raise ValueError(f'{name} clears road by only {clearance:.2f} m')
        walls.append(wall)
        controls['walls'].append({'name':name,'length_m':line.length,'road_clearance_m':clearance})
    dump(output/'walls.json',walls)

    # The low pine enclosure carries distinct pale piers and black open panels.
    line = LineString(runs[-1][1])
    for i, (a,b) in enumerate(zip(list(line.coords)[:-1],list(line.coords)[1:],strict=True)):
        panel_mesh = FacadeMesh()
        face = panel_mesh.wall(a,b)
        cells = int(np.ceil(face.length/2.45))
        for along in np.linspace(.13,face.length-.13,cells+1):
            face.box(along-.11,along+.11,-.14,.14,.38,1.94,'trim')
        for bottom in (.54,1.69):
            face.box(.13,face.length-.13,-.035,.035,bottom,bottom+.055,'rail')
        for along in np.arange(.35,face.length-.24,.155):
            face.box(along-.011,along+.011,-.025,.025,.54,1.75,'rail')
        landmarks.append(panel_mesh.save(output,f'nakhle-approach-pine-enclosure-iron-{i+1}',
                         source(63,'Pale masonry posts and iron rail panels below the roadside pines.')))
    dump(output/'landmarks.json',landmarks)

    for i,(xy,kind,height,crown,t) in enumerate([
            ((264.0,3990.0),'pino',8.4,5.0,32),
            ((262.5,4008.4),'pino',7.8,4.3,35),
            ((207.3,4118.6),'pino',12.,8.5,63),
            ((189.0,4134.9),'pino',11.,7.5,63),
            ((170.8,4148.5),'pino',12.,5.1,63),
            ((356.0,3778.0),'arbusto',2.4,2.5,12),
            ((355.5,3781.5),'pino',4.4,3.4,12),
            ((352.4,3792.0),'arbusto',2.3,2.8,12),
            ((349.9,3804.1),'olivo',4.8,4.3,14),
            ((383.6,3746.4),'pino',8.8,5.0,7),
            ((368.5,3739.5),'encino',7.4,6.1,6),
            ((410.6,3707.8),'olivo',5.4,5.6,0),
    ],1):
        # Preserve the identifiers after removing the canopy whose trunk
        # could not be separated from the northwest block in the imagery.
        identifier = i if i < 3 else i + 1
        point = Point(xy)
        if point.distance(local_asphalt(triangles,point)) < 1.2:
            raise ValueError(f'Planted tree {i} too close to the track')
        details['trees'].append({'id':f'nakhle-approach-visible-crown-{identifier}',**location(xy),
                                'species':kind,'height_m':height,'crown_m':crown,'state':'shape',
                                'source':source(t,'Verified roadside canopy location. Tree dimensions estimated.')})
    # The cycle ride shows plain asphalt past the pink block and through
    # the crest. Clip paint only, using the existing road centerline.
    route = read(glb.with_suffix('.roads.json'))['segments']
    window = box(150,3866,345,4161)
    lines = [LineString(row['xy']).intersection(window)
             for row in route if 628054537 in row['way_ids']]
    masked = union_all(lines).buffer(1.45, cap_style='flat')
    if masked.geom_type != 'Polygon':
        raise ValueError('The confirmed ride corridor must form a continuous road strip')
    details['unmarked_road_sections'].append({
        'id':'nakhle-approach-unmarked-ridge','state':'shape',
        'ring':list(map(latlon,list(masked.exterior.coords)[:-1])),
        'source':source(32,'Unmarked asphalt on the filmed Nakhle approach through the crest.'),
    })
    dump(output/'s1_details.json',details)
    dump(output/'nakhle-ridge-controls.json',controls)
    print('Two ridge frontages, four walls and photographed roadside planting staged')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base','output','stills','glb'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.base,args.output,args.stills,args.glb)


if __name__ == '__main__':
    main()
