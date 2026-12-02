"""Use the street footage to finish the B3 villa and its limestone retaining wall."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image
from shapely import Polygon
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/'openlaps'), str(ROOT/'koura')]
from koura.footage.rectify import rectify
from koura.tools.btouratij_frontages import FacadeMesh, WallFace, dump, frontage_window
from koura.tools.village_audit import MeshPart, levels, read_core
from render_fullcircle import Scene

TOUR = 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y'


def patch(stills, output, identifier, time, quad, size):
    w,h = size
    controls = {'frame_s':time,'image_points_px':quad,
                'rectified_points_px':[[0,0],[w-1,0],[w-1,h-1],[0,h-1]],
                'output_size_px':size}
    with Image.open(stills/f'{time}.png') as source:
        detail,_ = rectify(source,controls)
    path = f'facades/{identifier}.jpg'
    detail.save(output/path,quality=95,subsampling=0)
    return path,controls


def roof_levels(glb, site, place=None):
    polygon = Polygon(site)
    scope = polygon.buffer(4.)
    point = np.array([place if place is not None else polygon.centroid.coords[0]])
    parts = read_core(glb,scope)
    ground = levels(parts['ground'],point)[0]
    roofs = []
    with Scene(glb) as scene:
        for mesh in scene.meshes:
            if not mesh.name.startswith('edificios_azotea_'):
                continue
            positions = scene.accessor(mesh.attributes['POSITION'])[:,(0,2,1)].copy()
            positions[:,1] *= -1
            triangles = positions[scene.accessor(mesh.indices).reshape(-1,3)]
            in_area = ((triangles[:,:,:2].max(axis=1)>=point-1)
                       & (triangles[:,:,:2].min(axis=1)<=point+1)).all(axis=1)
            if in_area.any():
                roofs.append(MeshPart(mesh.name,triangles[in_area],None,mesh.texture))
    roof = levels(roofs,point)[0]
    if not np.isfinite(roof-ground) or not 3 < roof-ground < 12:
        raise ValueError('The filmed roof could not be tied to the exported building')
    return roof-ground


def b3_detail(ring, roof):
    model = FacadeMesh()
    wall = WallFace(model, ring[6], ring[7])
    length = wall.length
    # The visible recessed veranda has a slab lip, two square limestone
    # pillars and a short dark steel railing. The corner bands follow the
    # surveyed footprint when the player approaches at a shallow angle.
    left, right, depth = 1.1, min(length-.6, 7.6), .88
    floor = max(2.25, roof-3.25)
    ceiling = floor+2.33
    wall.rectangle(left, right, .032, floor+.12,ceiling-.13,'recess')
    wall.box(left-.12,right+.10,-.09,depth,floor-.22,floor+.07,'limestone')
    wall.box(left-.12,right+.10,-.09,depth+.08,ceiling-.13,ceiling+.16,'limestone')
    wall.box(left-.16,right+.14,-.025,depth+.13,ceiling+.15,ceiling+.21,'edge')
    for x in (left+.15, right-.18):
        wall.box(x-.145,x+.145,depth-.30,depth-.03,floor+.07,ceiling-.13,'limestone')
    wall.box(left+.16,right-.16,depth-.11,depth-.068,floor+.83,floor+.89,'rail')
    for x in np.arange(left+.32,right-.2,.16):
        wall.box(x-.011,x+.011,depth-.105,depth-.075,floor+.10,floor+.83,'rail')
    near = model.wall(ring[7],ring[8])
    if near.length > 1.9:
        frontage_window(near, near.length/2, floor+.78, .78, .93)
    return model


def rooftop_dish(ring, glb):
    model = FacadeMesh()
    site = np.asarray([430.50,3604.45])
    # Centre of the roof's road-side bay seen in the 03:11–03:12 views.
    roof = roof_levels(glb,ring,site)
    support = model.wall(site+[0.,-.09],site+[.4,-.09])
    support.box(.16,.245,-.14,-.045,roof-.055,roof+.67,'hardware')
    centre = np.r_[site,roof+.79]
    normal = np.array([-0.56,-.45,.70])
    normal /= np.linalg.norm(normal)
    across = np.cross(normal,[0.,0.,1.])
    across /= np.linalg.norm(across)
    up = np.cross(normal,across)
    angles = np.linspace(0,2*np.pi,24,endpoint=False)
    rim = centre + .46*np.cos(angles)[:,None]*across + .35*np.sin(angles)[:,None]*up
    for a,b in zip(rim,np.roll(rim,-1,axis=0),strict=True):
        model.surface([centre-.10*normal,a,b],'glass',normal)
        model.surface([centre-.12*normal,b,a],'hardware',-normal)
    return model


def rooftop_tank(ring, glb):
    model = FacadeMesh()
    site = np.array([432.35,3605.9])
    roof = roof_levels(glb,ring,site)
    angles = np.linspace(0,2*np.pi,20,endpoint=False)
    xy = site + np.column_stack([.73*np.cos(angles), .51*np.sin(angles)])
    bottom = np.c_[xy,np.full(len(xy),roof+.02)]
    top = np.c_[site+.84*(xy-site),np.full(len(xy),roof+.72)]
    for i in range(len(xy)):
        j = (i+1) % len(xy)
        outward = np.r_[(xy[i]+xy[j])*.5-site,0.]
        model.surface([bottom[i],bottom[j],top[j],top[i]],'hardware',outward)
        model.surface([np.r_[site,roof+.91],top[i],top[j]],'concrete',(0,0,1))
    return model


def restore(base, output, stills, features, glb):
    item = next(row for row in json.loads(features.read_text()) if row['id']=='ms-158')
    ring = np.asarray(orient(Polygon(item['xy']),1).exterior.coords)
    height = roof_levels(glb, ring)
    shutil.copytree(base,output)
    limestone, limestone_control = patch(stills,output,'btouratij_b3_cream_courses',192,
        [[1590,134],[1874,145],[1870,207],[1594,196]],(540,170))
    wall_skin, wall_control = patch(stills,output,'btouratij_uphill_weathered_limestone',188,
        [[18,590],[260,636],[260,854],[25,942]],(480,404))
    buildings = json.loads((output/'buildings.json').read_text())
    villa = next(row for row in buildings['by_point'] if row['name']=='B3 villa uphill of the Btouratij mosque')
    villa.update(facades=[{'edge':edge,'image':limestone,'fit':'tile'} for edge in range(len(ring)-1)],
                 state='textured',
                 source=f'{TOUR}&t=192s, confirmed against Esri z19. Cream horizontal limestone courses and the visible road-facing covered porch.')
    dump(output/'buildings.json',buildings)
    walls = json.loads((output/'walls.json').read_text())
    continuation = next(row for row in walls if row['id']=='btouratij-uphill-olive-retaining-continuation')
    continuation.update(image=wall_skin,photo_repeat_m=2.65,
                        source=continuation['source']+' Weathered courses rectified directly from the continuing wall visible at 03:08.')
    dump(output/'walls.json',walls)
    landmarks = json.loads((output/'landmarks.json').read_text())
    landmarks.append(b3_detail(ring,height).save(output,'btouratij-b3-square-pillared-veranda',
                     f'{TOUR}&t=192s. Modelled cream slab, square pillars and dark rail from the confirmed street-facing side.'))
    landmarks.append(rooftop_dish(ring,glb).save(output,'btouratij-b3-roof-dish',
                     f'{TOUR}&t=191s. Profile and mounting estimated from the roof detail visible from the road.'))
    landmarks.append(rooftop_tank(ring,glb).save(output,'btouratij-b3-roof-water-tank',
                     f'{TOUR}&t=191s. Dark rounded tank on the visible roof. Placement and scale estimated from the approach.'))
    dump(output/'landmarks.json',landmarks)
    dump(output/'uphill-photo-controls.json',{'villa_limestone':limestone_control,'retaining_wall':wall_control})



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('stills',type=Path)
    parser.add_argument('features',type=Path)
    parser.add_argument('glb',type=Path)
    args=parser.parse_args()
    restore(args.base,args.output,args.stills,args.features,args.glb)


if __name__=='__main__':
    main()
