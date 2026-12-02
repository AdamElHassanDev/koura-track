"""Rebuild the photographed Btouratij frontages from the private street tour and survey."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

PROJECT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PROJECT), str(PROJECT / "openlaps")]

from koura.footage.rectify import rectify
from openlaps.geo import LocalProjection
from openlaps.koura_scenery import _model

TOUR = 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y'
PROJECTION = LocalProjection.marco(34.3305, 35.8295, (0, 0, 1, 1))
COLOURS = {
    'limestone': '#d6cbb4', 'edge': '#e0d4bb', 'plaster': '#c4b8a4',
    'trim': '#d7ccba', 'recess': '#554e40', 'door': '#4d352b',
    'glass': '#48565f', 'rail': '#534940', 'concrete': '#797267',
    'pole_foot': '#302c25', 'hardware': '#4b4941',
}


def dump(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def location(xy):
    lon, lat = map(float, PROJECTION.to_lonlat(*xy))
    return {'lat': round(lat, 8), 'lon': round(lon, 8)}


def latlon(xy):
    point = location(xy)
    return [point['lat'], point['lon']]


def photo_patch(video, target, name, second, quad, size, controls):
    w, h = size
    controls[name] = {'frame_s': second, 'image_points_px': quad,
                      'rectified_points_px': [[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]],
                      'output_size_px': size}
    with TemporaryDirectory() as directory:
        frame = Path(directory) / 'frame.png'
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-ss', str(second),
                        '-i', str(video), '-vf', 'scale=1280:720:flags=lanczos',
                        '-frames:v', '1', '-threads', '1', str(frame)], check=True)
        with Image.open(frame) as source:
            patch, _ = rectify(source, controls[name])
    relative = f'facades/{name}.jpg'
    patch.save(target / relative, quality=95, subsampling=0)
    return relative


class FacadeMesh:
    def __init__(self):
        self.vertices = []
        self.uv = []
        self.faces = []
        self.atlas = Image.new('RGB', (32 * len(COLOURS), 32))
        self.swatches = {}
        for i, (key, colour) in enumerate(COLOURS.items()):
            self.atlas.paste(colour, (32*i, 0, 32*(i+1), 32))
            self.swatches[key] = ((i + 0.5) / len(COLOURS), 0.5)

    def surface(self, points, material, direction):
        points = np.asarray(points)
        if np.dot(np.cross(points[1] - points[0], points[2] - points[0]), direction) < 0:
            points = points[::-1]
        first = len(self.vertices)
        self.vertices.extend(points.tolist())
        self.uv.extend([self.swatches[material]] * len(points))
        self.faces.extend([first, first+i, first+i+1] for i in range(1, len(points)-1))

    def wall(self, start, end):
        return WallFace(self, start, end)

    def save(self, target, identifier, source):
        points = np.array(self.vertices)
        anchor = (points[:, :2].max(axis=0) + points[:, :2].min(axis=0)) / 2
        bounds = points.max(axis=0) - points.min(axis=0)
        size = np.r_[bounds[:2] + 0.002, points[:, 2].max() + 0.002]
        vertices = (points - np.r_[anchor, 0]) / size
        mesh = f'models/{identifier}.json'
        skin = f'facades/{identifier}.png'
        dump(target / mesh, {'vertices': vertices.round(8).tolist(), 'faces': self.faces, 'uv': self.uv})
        self.atlas.save(target / skin)
        positions, _, faces = _model(target, mesh)
        triangles = positions[faces]
        area = np.linalg.norm(np.cross(triangles[:,1] - triangles[:,0],
                                      triangles[:,2] - triangles[:,0]), axis=1)
        if (area < 1e-10).any():
            raise ValueError(f'{identifier} contains a degenerate triangle')
        return {'id': identifier, **location(anchor), 'model': mesh, 'image': skin,
                'size_m': size.tolist(), 'heading_deg': 0, 'anchor': 'terrain',
                'collider': False, 'state': 'textured', 'source': source}


class WallFace:
    def __init__(self, mesh, start, end):
        self.mesh = mesh
        self.start = np.asarray(start)
        direction = np.asarray(end) - self.start
        self.length = np.linalg.norm(direction)
        self.along = direction / self.length
        self.outside = self.along[[1, 0]] * [1, -1]

    def surface(self, points, material, normal=(0, 1, 0)):
        x, y, z = np.asarray(points).T
        xy = self.start + x[:, None] * self.along + y[:, None] * self.outside
        direction = np.r_[normal[0] * self.along + normal[1] * self.outside, normal[2]]
        self.mesh.surface(np.column_stack([xy, z]), material, direction)

    def rectangle(self, left, right, depth, bottom, top, material):
        self.surface([(left, depth, bottom), (right, depth, bottom),
                      (right, depth, top), (left, depth, top)], material)

    def box(self, left, right, inside, outside, bottom, top, material):
        a, b, c, d, e, f, g, h = [
            (left, inside, bottom), (right, inside, bottom),
            (left, outside, bottom), (right, outside, bottom),
            (left, inside, top), (right, inside, top),
            (left, outside, top), (right, outside, top),
        ]
        for indices, normal in [((a,c,g,e),(-1,0,0)), ((b,d,h,f),(1,0,0)),
                                ((a,b,f,e),(0,-1,0)), ((c,d,h,g),(0,1,0)),
                                ((a,b,d,c),(0,0,-1)), ((e,f,h,g),(0,0,1))]:
            self.surface(indices, material, normal)


def frontage_window(wall, centre, floor, width, height):
    left, right = centre-width/2, centre+width/2
    wall.rectangle(left, right, 0.026, floor, floor+height, 'glass')
    wall.box(left-.085, right+.085, .006, .14, floor-.09, floor, 'trim')
    wall.box(left-.045, right+.045, .006, .065, floor+height, floor+height+.07, 'trim')
    for x in (left, centre, right):
        wall.box(x-.025, x+.025, .012, .067, floor, floor+height, 'trim')


def house_balcony(ring):
    mesh = FacadeMesh()
    # Two long cantilevered tiers behind the driveway, meeting the open stair bay.
    for idx, start, end in ((5, .12, 6.5), (4, .4, 5.0)):
        wall = mesh.wall(ring[idx], ring[idx+1])
        depth = 1.18 if idx == 5 else .93
        wall.box(start, end, -.075, depth, 2.53, 2.78, 'plaster')
        wall.box(start, end, depth-.14, depth+.025, 2.78, 3.47, 'plaster')
        wall.box(start, end, depth-.19, depth+.045, 3.46, 3.52, 'trim')
        wall.box(start, end, -.06, depth+.04, 5.34, 5.62, 'plaster')
        wall.box(start, end, depth-.1, depth+.04, 5.62, 5.95, 'plaster')
        wall.box(start, start+.15, -.04, depth, 2.78, 3.47, 'plaster')
    east = mesh.wall(ring[0], ring[1])
    for centre, floor, width, height in [(1.85, 3.62, 1.36, .89), (5.58, 3.68, 1.3, .83),
                                         (2.2, .87, 1.5, .98)]:
        frontage_window(east, centre, floor, width, height)
    south = mesh.wall(ring[5], ring[6])
    south.rectangle(.6, 2.4, .034, .55, 2.5, 'recess')
    frontage_window(south, 4.8, 1.0, 1.5, 1.08)
    return mesh


def civic_balcony(ring):
    mesh = FacadeMesh()
    # This corner has two pointed openings on each side of the projecting limestone arcade.
    for edge, left, right in [(2, 4.75, 9.85), (3, 0.0, 4.75)]:
        wall = mesh.wall(ring[edge], ring[edge+1])
        right = wall.length + .68 if edge == 2 else min(right, wall.length - .02)
        depth = .68
        wall.box(left, right, -.06, depth, 3.00, 3.34, 'limestone')
        wall.box(left, right, depth-.12, depth+.015, 3.34, 3.42, 'edge')
        wall.box(left, right, depth-.12, depth+.015, 3.88, 3.97, 'edge')
        wall.rectangle(left+.06, min(right-.06, wall.length-.025), .039, 3.43, 5.99, 'recess')
        width = (right-left)/2
        for k in range(2):
            a, b = left+k*width, left+(k+1)*width
            centre = (a+b)/2
            clear_half = width/2-.20
            shoulder, apex, ceiling = 4.78, 5.68, 6.12
            pillar = .16
            for col in (a + .10, b - .10):
                wall.box(col-pillar/2, col+pillar/2, depth-.13, depth+.032, 3.95, shoulder, 'edge')
                wall.box(col-.11, col+.11, depth-.18, depth+.065, shoulder-.04, shoulder+.11, 'limestone')
            span = np.linspace(a, b, 20)
            curve = shoulder + (apex-shoulder) * np.sqrt(
                np.clip(1 - (np.abs(span-centre)/clear_half)**.81, 0, 1))
            for x0, x1, z0, z1 in zip(span[:-1], span[1:], curve[:-1], curve[1:]):
                wall.surface([(x0, depth, z0), (x1, depth, z1), (x1, depth, ceiling),
                              (x0, depth, ceiling)], 'limestone')
                wall.surface([(x0, .14, z0), (x1, .14, z1), (x1, depth, z1),
                              (x0, depth, z0)], 'edge', (0, 0, -1))
            for x in np.linspace(a+.29, b-.29, 8):
                wall.box(x-.034, x+.034, depth-.105, depth-.031, 3.42, 3.88, 'edge')
                wall.box(x-.048, x+.048, depth-.115, depth-.021, 3.47, 3.55, 'limestone')
        wall.box(left, right, -.04, depth+.046, 6.09, 6.19, 'edge')
        for x in np.arange(left+.17, right-.14, .27):
            wall.box(x-.037, x+.037, depth-.035, depth+.034, 5.995, 6.09, 'edge')
        if edge == 2:
            frontage_window(wall, 3.28, 1.22, .61, .68)
        else:
            wall.rectangle(1.12, 1.92, .035, .4, 2.48, 'door')
            wall.box(1.04, 1.12, .003, .11, .4, 2.53, 'edge')
            wall.box(1.92, 2.00, .003, .11, .4, 2.53, 'edge')
            wall.box(1.04, 2.00, .003, .11, 2.45, 2.53, 'edge')
    return mesh


def pole_at_corner():
    mesh = FacadeMesh()
    face = mesh.wall([525.89, 3523.17], [526.18, 3523.20])
    for z, shift in [(0.02, 0), (1.5, .018), (6.95, .11)]:
        if z < 6:
            face.box(shift, shift + .22, -.16, .044, z, 1.5 if z < 1 else 6.95,
                     'pole_foot' if z < 1 else 'concrete')
        else:
            face.box(shift-.025, shift+.20, -.16, .06, z, 7.02, 'concrete')
    face.box(-.285, .37, -.16, .052, 6.08, 6.16, 'hardware')
    for x in [-.22, -.06, .11, .28]:
        face.box(x-.024, x+.024, -.105, -.007, 6.16, 6.24, 'trim')
    face.box(-.22, .17, -.06, .14, 5.48, 5.6, 'hardware')
    face.box(-.22, -.075, .06, .15, 5.6, 5.76, 'trim')
    return mesh


def update(base, target, video, features):
    if target.exists():
        raise FileExistsError(f'Choose a fresh authoring directory: {target}')
    shutil.copytree(base, target)
    controls = {}
    sign_photo = photo_patch(video, target, 'btouratij_civic_sign_original_87', 87,
                             [[150,205],[307,214],[292,496],[128,503]], (220, 400), controls)
    stone_photo = photo_patch(video, target, 'btouratij_fork_coursed_limestone', 86,
                              [[407,443],[493,442],[490,578],[407,532]], (220, 215), controls)
    paint_photo = photo_patch(video, target, 'btouratij_fork_cream_plaster', 87,
                              [[334,450],[422,450],[422,627],[334,653]], (220, 215), controls)
    uphill_stone = photo_patch(video, target, 'btouratij_b3_lower_limestone', 192,
                               [[790,456],[1058,509],[1058,609],[790,519]], (250, 190), controls)
    uphill_base = photo_patch(video, target, 'btouratij_b3_gate_return_masonry', 189,
                              [[935,468],[1085,497],[1081,560],[933,537]], (230, 178), controls)
    civic_stone = photo_patch(video, target, 'btouratij_arcade_coursed_limestone', 96,
                              [[27,270],[116,291],[116,409],[27,393]], (240, 210), controls)
    house_plaster = photo_patch(video, target, 'btouratij_a2_pale_plaster', 163,
                                [[762,282],[785,287],[786,304],[763,299]], (220, 180), controls)
    # Preserve the masonry joint and place the two wings just clear of the existing drivable mesh.
    corner = (526.6, 3523.16)
    stone_line = [(506.5,3530.9),(513.3,3527.9),(519.5,3525.65),(524.5,3523.4),corner]
    plaster_line = [corner,(528.25,3524.2),(529.6,3526.9),(530.6,3530),
                    (533.75,3541.4),(536.5,3554.9),(537.75,3558.3)]
    walls = json.loads((target/'walls.json').read_text())
    cream = next(row for row in walls if row['id']=='btouratij-municipality-approach-orchard-wall')
    cream.update(line=list(map(latlon, plaster_line)), image=paint_photo, height_m=1.37,
                 material='#c6bba2', photo_repeat_m=2.9,
                 source=f'{TOUR}&t=87s and Esri z19. Cream garden wall. Shared corner with the stone wing. Roadward face stays outside the current asphalt.')
    walls.append({'id':'btouratij-civic-fork-stone-wing', 'line':list(map(latlon, stone_line)),
                  'height_m':1.45, 'thickness_m':.28, 'material':'limestone', 'collider':True,
                  'image':stone_photo, 'photo_repeat_m':2.8, 'state':'textured',
                  'source':f'{TOUR}&t=86s and Esri z19. Pale retaining wing beyond the existing blue sign; stop at the garden access.'})
    for row in walls:
        if row['id'].startswith('btouratij-b3-low-garden-base-'):
            first_return = row['id'].endswith(('-1','-2'))
            row.update(image=uphill_base if first_return else uphill_stone,
                       photo_repeat_m=3.4, state='textured',
                       source=row['source']+'; close crops at 03:09 and 03:12 establish the two masonry finishes.')
    dump(target/'walls.json', walls)
    rings = {r['id']: np.array(orient(Polygon(r['xy']), 1).exterior.coords)
             for r in json.loads(features.read_text()) if r['id'] in {'ms-163','ms-147'}}
    buildings = json.loads((target/'buildings.json').read_text())
    a2 = next(b for b in buildings['by_point'] if b.get('name','').startswith('Pale projecting-balcony'))
    civic = next(b for b in buildings['by_point'] if b.get('name')=='Btouratij Municipality')
    a2.update(colour='#c4b8a4', facades=[{'edge':edge,'image':house_plaster,'fit':'tile'} for edge in range(6)], source=a2['source']+' Balcony, plaster parapets and aluminium frame windows modelled separately from the same footage.')
    civic['colour'] = '#d6cbb4'
    # Blank limestone on the two arcade-supporting sides. Keep the preserved plaque and right return.
    civic['facades'] = [row for row in civic['facades'] if row['edge'] != 2]
    civic['facades'] += [{'edge':edge,'image':civic_stone,'fit':'tile'} for edge in (2,3)]
    civic['source'] += f' Four pointed arcade openings, returns, cornice and balusters modelled from {TOUR}&t=94s.'
    dump(target/'buildings.json', buildings)
    landmarks = json.loads((target/'landmarks.json').read_text())
    for row in landmarks:
        if row['id'].startswith('btouratij-civic-fork-direction-stack'):
            row.update(location((527.6,3523.46)))
            if 'image' in row:
                row.update(image=sign_photo, source=f'{TOUR}&t=87s. Rectified the entire Arabic sign from the closer source view.')
    landmarks.extend([
        house_balcony(rings['ms-163']).save(target, 'btouratij-mosque-a2-balcony-detail',
            f'{TOUR}&t=163s through 02:45; builder dimensions estimated from the recorded bay and mapped shell.'),
        civic_balcony(rings['ms-147']).save(target, 'btouratij-municipal-limestone-arcade',
            f'{TOUR}&t=94s and the surveyed plan. Two pointed stone arches on each exposed return.'),
        pole_at_corner().save(target, 'btouratij-civic-fork-utility-pole',
            f'{TOUR}&t=86s through 01:28. Tall weathered pole at the masonry joint. Height estimated.'),
    ])
    dump(target/'landmarks.json', landmarks)
    details = json.loads((target/'s1_details.json').read_text())
    tree_controls = [
        ('btouratij-fork-pine', (524.5,3533.8), 'pino', 7.7, 7.8, 86),
        ('btouratij-fork-eastern-canopy', (530.5,3537.8), 'encino', 6.2, 6.2, 87),
        ('btouratij-fork-wall-shrubs', (519.4,3528.1), 'arbusto', 4.3, 2.3, 86),
        ('btouratij-b3-gate-palm', (427.1,3603.9), 'palma', 3.3, 4.0, 192),
    ]
    for identifier, centre, species, crown, height, second in tree_controls:
        details['trees'].append({'id':identifier, **location(centre), 'species':species,
                                 'crown_m':crown, 'height_m':height, 'collider':False, 'state':'shape',
                                 'source':f'{TOUR}&t={second}s and Esri z19. Canopy centre and crown size estimated.'})
    dump(target/'s1_details.json', details)
    dump(target/'frontage-photo-controls.json', controls)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--video', type=Path, default=PROJECT/'recordings/online/8gIn9XWJ_4Y.mp4')
    parser.add_argument('--features', type=Path, default=PROJECT/'out/WP9/main-street/features.json')
    args = parser.parse_args()
    update(args.base, args.target, args.video, args.features)
