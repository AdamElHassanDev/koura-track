"""Rebuild the first row of properties after the Btouratij mosque's upper bend."""

import argparse
from pathlib import Path
import shutil
import sys

import numpy as np
from shapely import LineString, Point, Polygon
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'openlaps'), str(ROOT / 'koura')]
from koura.ride import road_tris
from koura.tools.btouratij_frontages import FacadeMesh, PROJECTION, TOUR, dump, latlon, location
from koura.tools.btouratij_memorial_ride import lattice
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import footprint, local_asphalt, read


def reference(seconds, description):
    return f'{TOUR}&t={seconds}s and Esri z19. {description}'


def painted_shutter(face, start, end, depth, bottom, top):
    face.box(start-.08, end+.08, depth-.04, depth+.03, bottom-.07, top+.07, 'trim')
    face.rectangle(start, end, depth+.044, bottom, top, 'door')
    for height in np.arange(bottom+.07, top-.01, .087):
        face.box(start+.04, end-.04, depth+.044, depth+.059, height, height+.012, 'hardware')


def balcony(face, left, right, floor, depth, *, posts):
    face.box(left, right, -.10, depth, floor-.23, floor, 'trim')
    face.box(left+.07, right-.07, depth-.10, depth-.035, floor+.83, floor+.88, 'hardware')
    for x in np.arange(left+.19, right-.12, .22):
        face.box(x-.012, x+.012, depth-.086, depth-.046, floor, floor+.85, 'rail')
    for x in posts:
        face.box(x-.13, x+.13, depth-.31, depth-.05, floor, floor+2.58, 'trim')


def garage_house(out, polygon):
    outline = list(polygon.exterior.coords)
    mesh = FacadeMesh()
    street = mesh.wall(outline[5], outline[6])
    end = street.length
    for a, b in [(1.45,4.57), (4.95,8.14)]:
        painted_shutter(street, a, b, .045, .08, 2.31)
    street.rectangle(end-4.20, end-.23, .06, .00, 2.58, 'recess')
    street.box(end-4.37, end-4.18, .025, .21, .00, 2.65, 'trim')
    street.box(end-.25, end-.07, .025, .21, .00, 2.65, 'trim')
    for a, b in [(2.4, 4.5), (6.0, 8.2)]:
        painted_shutter(street, a, b, .04, 3.13, 4.60)
    balcony(street, .10, end-.06, 2.71, .87, posts=[end-.29])
    balcony(street, .10, end-.06, 5.52, 1.14, posts=[end-.30, end-4.28])
    street.box(.10, end-.07, -.09, 1.27, 8.10, 8.40, 'trim')
    # The exterior stair runs parallel to the lower end wall. The treads
    # and parapet reproduce the distinct broad rise at the entrance.
    stair = mesh.wall(outline[4], outline[5])
    for i in range(15):
        step = .235
        stair.box(stair.length-(i+1)*step-.19, stair.length-i*step-.19, -.05, 1.19,
                  .00, 2.67-i*.178, 'limestone')
    stair.surface([(stair.length-3.82,1.20,.09),(stair.length-.19,1.20,2.80),
                   (stair.length-.19,1.20,3.57),(stair.length-3.82,1.20,.86)], 'plaster')
    return mesh.save(out, 'btouratij-upper-white-house-shutters-and-stairs',
                     reference(219, 'Two shutters, one open carport bay, terrace slabs and the side stairs. Dimensions estimated from footage.'))


def pergola_house(out, polygon):
    outline = list(polygon.exterior.coords)
    mesh = FacadeMesh()
    face = mesh.wall(outline[2], outline[3])
    end = face.length
    face.box(.30, end-.21, -.10, .81, 2.52, 2.82, 'edge')
    for x in [.70, 8.2, end-.43]:
        face.box(x-.14, x+.14, .43, .70, 2.82, 5.39, 'trim')
    face.box(.33, end-.22, .50, .78, 5.34, 5.60, 'trim')
    for x in np.arange(.6, end-.36, .90):
        face.box(x-.08, x+.08, -.14, .83, 5.34, 5.52, 'edge')
    for x in [3.6, 7.8, 12.5, 16.7]:
        face.box(x-.62, x+.62, .02, .11, 3.00, 4.90, 'trim')
        face.rectangle(x-.51, x+.51, .12, 3.11, 4.77, 'concrete')
        for offset in [-.31, -.09, .13, .35]:
            s = x+offset
            face.box(s-.031, s+.031, .113, .146, 3.13, 4.76, 'trim')
    return mesh.save(out, 'btouratij-upper-arched-gate-villa-pergola',
                     reference(229, 'Pale stone wall, white shutters, raised terrace, square posts and open pergola beams.'))


def arch_gate(out, endpoints):
    mesh = FacadeMesh()
    face = mesh.wall(*endpoints)
    width = face.length
    centre, radius = width/2, width/2-.18
    rise, spring = .56, 1.76
    face.box(0, width, -.19, .19, .00, .08, 'limestone')
    for a,b in [(0,.18),(width-.18,width)]:
        face.box(a,b,-.19,.19,.07,spring,'trim')
    angles = np.linspace(0, np.pi, 21)
    inner = np.column_stack([centre+radius*np.cos(angles), spring+rise*np.sin(angles)])
    outer = np.column_stack([centre+(radius+.18)*np.cos(angles),spring+(rise+.18)*np.sin(angles)])
    for i in range(len(angles)-1):
        a,b,c,d = inner[i], inner[i+1], outer[i+1], outer[i]
        for depth,normal in [(.19,(0,1,0)),(-.19,(0,-1,0))]:
            face.surface([(x,depth,z) for x,z in (a,b,c,d)], 'trim', normal)
        for (x1,z1),(x2,z2) in [(a,b),(d,c)]:
            face.surface([(x1,-.19,z1),(x2,-.19,z2),(x2,.19,z2),(x1,.19,z1)],'edge',(0,0,1))
    face.box(.20,width-.20,-.036,.036,.08,.48,'recess')
    face.box(.20,width-.20,-.044,.044,1.57,1.627,'rail')
    for x in np.linspace(.23,width-.23,9):
        h = spring+rise*np.sqrt(1-((x-centre)/radius)**2)
        face.box(x-.012,x+.012,-.023,.024,.46,h-.015,'rail')
    for mid in [.48, width-.48]:
        for sign in [-1, 1]:
            t = np.linspace(.1, np.pi*1.8, 19)
            curl = np.column_stack([mid+sign*.17*np.cos(t),1.03+.39*np.sin(t)])
            for (a,z),(b,h) in zip(curl[:-1],curl[1:],strict=True):
                face.surface([(a,.05,z),(b,.05,h),(b,.05,h+.029),(a,.05,z+.029)], 'rail')
    return mesh.save(out, 'btouratij-upper-villa-plaster-arch-and-iron-gate',
                     reference(231, 'Cream arch with black iron grille and solid kickplate. Opening width estimated.'))


def terrace_fence(out, line, top):
    xy = np.asarray(line.coords)
    segments = []
    for i, (start, end) in enumerate(zip(xy[:-1], xy[1:], strict=True)):
        mesh = FacadeMesh()
        face = mesh.wall(start, end)
        # The along-wall rise in this spot is approximately 6 cm per metre.
        # Each panel still takes its own base elevation from the terrain.
        centre = face.length/2

        def grade(distance):
            return top - .06*(distance-centre)

        for x in [.035, centre, face.length-.035]:
            z = grade(x)
            face.box(x-.025,x+.025,-.025,.025,z-.11,z+1.23,'rail')
        for z in [.12, 1.17]:
            face.surface([(0,0,grade(0)+z),(face.length,0,grade(face.length)+z),
                          (face.length,0,grade(face.length)+z+.022),(0,0,grade(0)+z+.022)],
                         'hardware')
        for x in np.arange(.12, face.length-.37, .23):
            for reverse in (False, True):
                a,b = (x+.30,x) if reverse else (x,x+.30)
                low,high = grade(a)+.14, grade(b)+1.15
                face.surface([(a,0,low),(b,0,high),(b+.012,0,high),(a+.012,0,low)], 'hardware')
        segments.append(mesh.save(out, f'btouratij-upper-terrace-wire-{i+1}',
            reference(237, 'Dark wire mesh and posts observed above the dry-stone terrace wall.')))
    return segments


def prepare(base, output, stills, features, glb):
    shutil.copytree(base, output)
    triangles = road_tris(glb, ('1ROAD_calzada_', '1LOOSE_calzada_'))[:,:,::2].copy()
    triangles[:,:,1] *= -1
    specifications = {
        'ms-48': (8.38, '#d1c9b8', '#b3ab99', 219, garage_house),
        'ms-56': (5.64, '#c6b599', '#a89e8e', 229, pergola_house),
    }
    buildings = read(output/'buildings.json')
    landmarks = read(output/'landmarks.json')
    controls = {'buildings': {}, 'walls': [], 'poles': []}
    outlines = {row['id']: orient(Polygon(row['xy']),1) for row in read(features)
                if row['id'] in specifications}
    if outlines.keys() != specifications.keys():
        raise ValueError('The photographed house outlines are missing from the local aerial inventory')
    plaster, c1 = patch(stills, output, 'btouratij_upper_white_exterior', 219,
                        [[323,354],[428,361],[429,453],[324,444]], (320,288))
    ashlar, c2 = patch(stills, output, 'btouratij_upper_gate_villa_ashlar', 229,
                       [[1394,211],[1546,179],[1545,292],[1394,327]], (380,278))
    for (key, (height, colour, roof, time, model)), image in zip(
            specifications.items(), (plaster, ashlar), strict=True):
        outline = outlines[key]
        asphalt = local_asphalt(triangles, LineString(outline.exterior.coords))
        if outline.distance(asphalt) < .17:
            raise ValueError(f'{key} does not clear the exported road')
        previous = [row for row in buildings['by_point']
                    if outline.covers(Point(PROJECTION.to_local(row['lon'], row['lat'])))]
        if len(previous) != 1 or not previous[0]['name'].startswith('Btouratij roof '):
            raise ValueError(f'{key} does not match a single existing building override')
        building = previous[0]
        building.pop('levels', None)
        building.update({
            'name': f'Uphill photographed frontage {key}',
            'height_m': height,'colour': colour,'roof': 'flat','roof_colour': roof,
            'facades': [{'edge': i, 'image': image, 'fit': 'tile'}
                        for i in range(len(outline.exterior.coords)-1)],
            'source': reference(time, 'Aerial footprint; height estimated using visible floor levels.'),
            'state':'textured',
        })
        landmarks.append(model(output, outline))
        controls['buildings'][key] = {'outline_clearance_m': outline.distance(asphalt),
                                      'height_above_ground_m': height}
    controls['house_textures'] = [c1, c2]
    dump(output/'buildings.json', buildings)

    dry, stone_ctrl = patch(stills, output, 'btouratij_upper_dry_limestone', 235,
                            [[16,533],[288,555],[284,730],[17,893]], (490,320))
    cement, concrete_ctrl = patch(stills, output, 'btouratij_upper_weathered_cement', 223,
                                  [[1163,706],[1513,765],[1512,919],[1170,830]], (420,285))
    controls['wall_textures'] = [stone_ctrl, concrete_ctrl]
    walls = read(output/'walls.json')
    runs = [
        ('crest-low-stone-parapet', ((412.0,3700),(407.3,3707.7),(405.0,3711.5)), .48, dry, 219),
        ('crest-valley-concrete-parapet', ((405.0,3711.5),(402.5,3714.5),(401.0,3718.6),
            (397.0,3725.5),(392.5,3731.6),(388.7,3735.1)), .95, cement, 223),
        ('villa-before-arched-gate', ((388.7,3735.1),(386.5,3739.4),(382.4,3745.0)), 1.65, None, 229),
        ('villa-after-arched-gate', ((380.85,3747.0),(378.4,3750.3),(374.6,3755.0),
            (371.8,3759.1)), .83, cement, 231),
        ('dry-stone-olive-terrace', ((370.3,3741.1),(366.0,3747.3),(360.4,3754.4),
            (354.8,3762.1),(350.0,3768.1),(346.1,3775.0),(343.8,3781.1),(341.4,3788.0),
            (339.9,3793.7),(337.7,3800.0),(335.8,3806.5),(333.4,3813.0),(331.5,3816.0)), 1.15, dry, 235),
        ('olive-terrace-north-return', ((317.0,3828.3),(325.1,3830.2),
            (330.2,3832.1),(328.5,3840.0),(327.1,3846.4),(325.8,3851.9)), .74, dry, 243),
    ]
    for name, xy, height, image, time in runs:
        line = LineString(xy)
        item = {'id': f'btouratij-upper-{name}', 'line': list(map(latlon, line.coords)),
                'height_m': height,'thickness_m': .30,
                'material': 'limestone' if image == dry else '#b1a38d',
                'state': 'textured' if image else 'shape','collider': True,
                'source':reference(time, 'Roadside run aligned to the aerial verge, with heights estimated from street footage.')}
        if image:
            item.update(image=image, photo_repeat_m=2.30)
        gap = footprint(line,item).distance(local_asphalt(triangles,line))
        if gap < .13:
            raise ValueError(f'{name} clears the generated road by only {gap:.2f} m')
        walls.append(item)
        if name == 'dry-stone-olive-terrace':
            landmarks.extend(terrace_fence(output, LineString(xy[2:]), height))
        controls['walls'].append({'id':item['id'],'length_m':line.length,'road_clearance_m':gap})
    dump(output/'walls.json', walls)
    gate = ((380.85,3747.0),(382.4,3745.0))
    landmarks.append(arch_gate(output,gate))

    for index, (xy,time,height) in enumerate([((406.70,3711.28),221,8.6), ((370.90,3762.20),233,8.3),
                                               ((351.3,3800.3),237,8.2)],1):
        point = Point(xy)
        gap = point.distance(local_asphalt(triangles,point))
        if gap < .87:
            raise ValueError(f'Pole {index} has insufficient clearance ({gap:.2f} m)')
        pole = lattice(xy)
        pole.update(id=f'btouratij-upper-grid-pole-{index}',
                    anchor='terrain',source=reference(time,'Rust-coloured electricity pylon at the photographed roadside. Exact height estimated.'))
        pole['size_m'][2] = height
        for part in pole['shape']['parts'][1:]:
            part['material'] = '#594634' if index == 2 else '#75614e'
        landmarks.append(pole)
        controls['poles'].append({'id':pole['id'],'road_clearance_m':gap})
    dump(output/'landmarks.json', landmarks)

    details = read(output/'s1_details.json')
    driveway = Polygon([(379.8,3698.7),(394.3,3689.9),(407.0,3696.9),
                        (398.0,3710.0),(391.2,3719.6),(388.9,3718.4),(386.5,3703.3)])
    details['paved_surfaces'].append({
        'id':'btouratij-upper-white-house-asphalt-entry','surface':'asphalt','state':'shape',
        'ring':list(map(latlon, list(driveway.exterior.coords)[:-1])),
        'source':reference(219,'Garage forecourt at the crest. Area clipped to the road and building outlines during the build.'),
    })
    for index,(xy,species,height,crown,time) in enumerate([
            ((379.2,3755.1),'pino',8.4,5.2,231),
            ((355.5,3788.0),'pino',4.6,3.1,235),
            ((348.9,3807.9),'olivo',5.0,4.6,237),
        ],1):
        point=Point(xy)
        if any(p.buffer(.25).covers(point) for p in outlines.values()):
            continue
        details['trees'].append({'id':f'btouratij-upper-observed-tree-{index}', **location(xy),
            'species':species,'crown_m':crown,'height_m':height,'collider':False,
            'state':'shape','source':reference(time,'Visible roadside tree, crown size estimated.')})
    dump(output/'s1_details.json', details)
    dump(output/'nakhle-approach-controls.json', controls)
    print(f'{len(runs)} traced walls, two photographed houses, one arched gate and three utility pylons')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base','output','stills','features','glb'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.base,args.output,args.stills,args.features,args.glb)


if __name__ == '__main__':
    main()
