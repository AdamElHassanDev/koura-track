"""Use the street tour to preserve bare asphalt farther north of the village bend."""

import argparse
from pathlib import Path
import sys

from shapely import LineString, Point
from shapely.ops import linemerge, substring

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from koura.tools.btouratij_frontages import dump, latlon
from koura.tools.btouratij_wall_repairs import read


def place(roads, output):
    anchors = [Point(414.00, 3590.10), Point(325.60, 3868.70)]
    segments = [LineString(segment['xy']) for segment in read(roads)['segments']
                if 628054537 in segment['way_ids']]
    lane = linemerge(segments)
    if lane.geom_type != 'LineString' or any(lane.distance(anchor) > 4 for anchor in anchors):
        raise ValueError('The photographed uphill road could not be resolved to a single line')
    limits = sorted(lane.project(anchor) for anchor in anchors)
    strip = substring(lane, *limits)
    area = strip.buffer(1.45, cap_style='flat')
    rows = read(output)
    key = 'btouratij-uphill-unmarked-through-north-approach'
    if any(row['id'] == key for row in rows['unmarked_road_sections']):
        raise ValueError('The filmed northern stretch is already present')
    rows['unmarked_road_sections'].append({
        'id': key, 'ring': list(map(latlon, list(area.exterior.coords)[:-1])), 'state': 'shape',
        'source': 'https://www.youtube.com/watch?v=8gIn9XWJ_4Y&t=185s. Bare asphalt through the bend and north to 04:15.',
    })
    dump(output, rows)
    print(f'{strip.length:.1f} m of filmed unmarked road')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('roads', type=Path)
    parser.add_argument('details', type=Path)
    args = parser.parse_args()
    place(args.roads, args.details)


if __name__ == '__main__':
    main()
