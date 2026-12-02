"""Place the limestone wall opposite the pale house from video feature tracks."""

import argparse
from pathlib import Path
import sys

from shapely import LineString
from shapely.affinity import translate

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'openlaps'), str(ROOT / 'koura')]
from koura.ride import road_tris
from koura.tools.btouratij_frontages import dump, latlon
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import local_asphalt, read


def place(output, stills, glb):
    measured = LineString([(424.40, 3661.00), (426.90, 3662.45), (427.38, 3663.22), (427.35, 3664.30)])
    triangles = road_tris(glb, ('1ROAD_calzada_', '1LOOSE_calzada_'))[:, :, ::2].copy()
    triangles[:, :, 1] *= -1
    asphalt = local_asphalt(triangles, measured)
    # The SfM registration has a lateral uncertainty at this bend. Move the
    # entire traced wall towards its plot by the minimum that clears asphalt.
    thickness = .28
    for step in range(41):
        line = translate(measured, xoff=-.05 * step)
        if line.buffer(thickness / 2, cap_style='flat').distance(asphalt) >= .18:
            break
    else:
        raise ValueError('The source wall cannot be placed clear of the road within its registration uncertainty')
    path = output / 'walls.json'
    rows = read(path)
    identifier = 'btouratij-pale-house-opposite-limestone'
    if any(row['id'] == identifier for row in rows):
        raise ValueError(f'{identifier} is already present')
    texture, _ = patch(stills, output, 'btouratij_opposite_pale_house', 207,
                       [[36, 486], [420, 462], [427, 762], [34, 778]], (432, 300))
    rows.append({'id': identifier, 'line': list(map(latlon, line.coords)), 'height_m': 2.0,
                 'thickness_m': thickness, 'material': 'limestone', 'collider': True, 'state': 'textured',
                 'image': texture, 'photo_repeat_m': 3.4,
                 'source': 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y&t=206s. Plan shape from SfM tracks, height estimated.'})
    pending = path.with_suffix('.json.pending')
    dump(pending, rows)
    pending.replace(path)
    print(f'{line.length:.2f} m wall, shifted {step * .05:.2f} m toward its plot')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('output', 'stills', 'glb'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    place(args.output, args.stills, args.glb)


if __name__ == '__main__':
    main()
