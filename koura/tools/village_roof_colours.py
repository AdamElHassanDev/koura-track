"""Sample clear roof interiors and write a small shared colour palette into the village overrides."""

import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image, ImageDraw
import shapely

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'openlaps'), str(ROOT / 'koura')]
os.environ.setdefault('OPENLAPS_CACHE', str(ROOT / 'cache'))
from koura.stages import read_wgs84_area
from koura.tools.btouratij_frontages import PROJECTION, dump, location
from koura.tools.village_audit import panels, read, read_core, skeleton
from openlaps.sources.rasters import XYZRaster

COLOURS = ('#e4ae88', '#f0b482', '#c98d74', '#b78062', '#9c6253',
           '#cbb39b', '#d9c4ae', '#c0ae97', '#ac9d88', '#9c8e7a', '#8e8270',
           '#cbc9bb', '#b5b4a8', '#a19d91', '#89887c')
PALETTE = np.array([[int(colour[i:i+2], 16) for i in (1, 3, 5)] for colour in COLOURS])


def crop(poly, raster):
    x0, y0, x1, y1 = poly.bounds
    px, py = np.meshgrid(np.arange(x0-1, x1+1, .3), np.arange(y1+1, y0-1, -.3))
    return px, py, raster.sample(PROJECTION, px, py).clip(0, 255)


def measure(poly, raster):
    interior = poly.buffer(-1.25)
    if interior.area < 19:
        return None
    x, y, picture = crop(poly, raster)
    pixels = picture[shapely.contains_xy(interior, x, y)]
    r, g, b = pixels.T
    valid = (pixels.mean(1) > 64) & (pixels.mean(1) < 235) & ~((g > r+6) & (g > b+10))
    if valid.sum() < 110 or valid.mean() < .87:
        return None
    pixels = pixels[valid]
    r, g, b = pixels.T
    tile = (r-g > 13) & (g-b > 10) & (r-b > 29)
    neutral = np.ptp(pixels, axis=1) < 31
    colour = np.median(pixels, axis=0)
    deviation = np.median(np.abs(pixels-colour), axis=0).max()
    if tile.mean() > .82 and deviation < 24:
        material = 'terracotta colour'
        pixels = pixels[tile]
        options = slice(0, 6)
    elif neutral.mean() > .90 and deviation < 15 and 103 < colour.mean() < 220:
        material = 'neutral colour'
        pixels = pixels[neutral]
        options = slice(5, len(PALETTE))
    else:
        return None
    colour = np.median(pixels, axis=0)
    nearest = np.linalg.norm(PALETTE[options] - colour, axis=1)
    if nearest.min() > 31:
        return None
    assigned = COLOURS[options][int(np.argmin(nearest))]
    return material, assigned, colour.round().astype(int).tolist(), picture.astype(np.uint8)


def reserve(parts, entries, landmarks, osm):
    # Resolve addresses in the same order as the generator. Protect hand-authored
    # faces/roofs, exact additions and the larger terrain-anchored hero models.
    tree = shapely.STRtree(parts)
    saved = set()
    for record in entries['by_point'] + entries['remove'] + landmarks:
        if not isinstance(record, dict) or 'lat' not in record:
            continue
        if 'model' in record and max(record['size_m'][:2]) < 8:
            continue
        x, y = PROJECTION.to_local(record['lon'], record['lat'])
        point = shapely.Point(float(x), float(y))
        found = tree.query(point, predicate='dwithin', distance=3)
        if len(found):
            saved.add(int(min(found, key=lambda i: (parts[i].distance(point), parts[i].area))))
    for record in entries['add']:
        coords = [PROJECTION.to_local(lon, lat) for lat, lon in record['ring']]
        saved.update(map(int, tree.query(shapely.Polygon(coords), predicate='intersects')))
    for record in osm['elements']:
        key = f"{record['type'][0]}{record['id']}"
        if key not in entries['by_osm_id'] or not record.get('geometry'):
            continue
        area = shapely.Polygon([PROJECTION.to_local(p['lon'], p['lat']) for p in record['geometry']])
        saved.update(map(int, tree.query(area, predicate='intersects')))
    return saved


def write_sheet(samples, output):
    page = Image.new('RGB', (800, 4*130), '#172532')
    draw = ImageDraw.Draw(page)
    picks = []
    for label in sorted({a[0]['class'] for a in samples}):
        group = [a for a in samples if a[0]['class'] == label]
        picks.extend(group[i] for i in np.linspace(0, len(group)-1, min(10, len(group))).round().astype(int))
    for i, (record, photo) in enumerate(picks):
        x, y = i%5*160, i//5*130
        tile = Image.fromarray(photo)
        tile.thumbnail((152, 102))
        page.paste(tile, (x+4, y+4))
        draw.rectangle((x+6, y+109, x+27, y+123), fill=record['roof_colour'])
        draw.text((x+32, y+109), record['roof_colour'], fill='white')
    page.save(output, quality=90)


def author(base, output, boundary, glb, osm, approval=None):
    scope = read_wgs84_area(boundary, PROJECTION)
    parts = [p for p in skeleton(panels(read_core(glb, scope)['building'], 1.6))
             if scope.covers(p.representative_point())]
    entries = read(base / 'buildings.json')
    saved = reserve(parts, entries, read(base / 'landmarks.json'), read(osm))
    raster = XYZRaster('lb_xyz', zoom=19)
    observations = []
    for i, poly in enumerate(parts):
        if i in saved:
            continue
        result = measure(poly, raster)
        if result is None:
            continue
        material, colour, sampled, photo = result
        record = location(poly.representative_point().coords[0]) | {'roof_colour': colour}
        observations.append((record | {'class': material, 'sample_rgb': sampled,
                                       'footprint_area_m2': poly.area}, photo))
    selected = observations
    if approval is not None:
        reviewed = read(approval)
        if not isinstance(reviewed, list) or any(not isinstance(p, list) or len(p) != 2 for p in reviewed):
            raise ValueError('Roof review must contain latitude/longitude pairs')
        accepted = set(map(tuple, reviewed))
        selected = [item for item in observations if (item[0]['lat'], item[0]['lon']) in accepted]
        if len(selected) != len(accepted):
            raise ValueError('One or more approved points no longer match the sampled footprints')
    for record, _ in selected:
        entries['by_point'].append({key: record[key] for key in ('lat', 'lon', 'roof_colour')} | {
            'source': 'Esri World Imagery zoom 19. Interior colour sample inside the existing roof outline.',
            'state': 'shape',
        })
    shutil.copytree(base, output)
    dump(output / 'buildings.json', entries)
    write_sheet(selected, output.parent / 'roof-colour-evidence.jpg')
    counts = Counter(row['class'] for row, _ in selected)
    dump(output.parent / 'roof-colour-observations.json', {'sampled': len(parts), 'protected': len(saved),
          'counts': dict(counts), 'selected': [row for row, _ in observations]})
    print(f'{len(selected)} applied from {len(observations)} aerial colour candidates in {len(parts)} footprints')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('base', 'output', 'boundary', 'glb', 'osm'):
        parser.add_argument(field, type=Path)
    parser.add_argument('--approval', type=Path, help='JSON list of reviewed latitude/longitude pairs')
    args = parser.parse_args()
    author(args.base, args.output, args.boundary, args.glb, args.osm, args.approval)


if __name__ == '__main__':
    main()
