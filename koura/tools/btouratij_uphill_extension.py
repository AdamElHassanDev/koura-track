"""Restore two uphill frontages located from the reconstructed street tour."""

import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import linemerge, substring
from shapely.geometry.polygon import orient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"openlaps"), str(ROOT/"koura")]
from koura.ride import road_tris
from koura.tools.btouratij_frontages import FacadeMesh, dump, frontage_window, latlon, location
from koura.tools.btouratij_uphill_properties import patch
from koura.tools.btouratij_wall_repairs import local_asphalt

TOUR = "https://www.youtube.com/watch?v=8gIn9XWJ_4Y"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def add_house(name, footprint, levels, skin, roof_colour, source):
    outline = orient(footprint, 1).exterior.coords
    return {
        "name": name, "ring": [latlon(p) for p in list(outline)[:-1]], "levels": levels,
        "roof": "flat", "roof_colour": roof_colour, "colour": "#c4b9a8",
        "facades": [{"edge": i, "image": skin, "fit": "tile"} for i in range(len(outline)-1)],
        "source": source, "state": "textured",
    }


def house_details(outline):
    mesh = FacadeMesh()
    long_wall = mesh.wall(outline[0], outline[1])
    return_wall = mesh.wall(outline[1], outline[2])
    # The road-side wall has discrete shuttered windows, raised plaster
    # trim, a barred entrance and one AC unit under the centre window.
    for x, z, width in [(3.4,3.5,1.1), (7.5,3.65,1.0), (12.3,3.61,1.12),
                         (5.6,6.36,.94), (15.05,6.39,.92), (13.4,1.05,1.2)]:
        frontage_window(long_wall,x,z,width,.93)
    for z in (3.18,4.77):
        long_wall.box(1.65,17.9,.01,.105,z,z+.075,"trim")
    long_wall.box(7.9,8.47,.02,.25,3.0,3.40,"trim")
    long_wall.rectangle(7.95,8.42,.253,3.06,3.34,"rail")
    for z in np.linspace(3.1,3.3,4):
        long_wall.box(7.95,8.41,.254,.269,z,z+.012,"trim")
    long_wall.rectangle(17.65,18.93,.037,.27,2.26,"door")
    for x in np.linspace(17.72,18.85,11):
        long_wall.box(x-.013,x+.013,.045,.102,.30,2.21,"rail")
    long_wall.box(17.61,18.97,.015,.115,2.23,2.31,"trim")
    # The projecting porch wraps the near corner, including the slab,
    # rectangular post and the short balustrade seen in the approach.
    for wall, start, end in ((long_wall,18.1,long_wall.length),
                             (return_wall,0.0,5.65)):
        wall.box(start,end,-.07,1.06,3.06,3.34,"plaster")
        wall.box(start,end,.87,1.06,3.34,3.72,"plaster")
        wall.box(start,end,-.06,1.04,5.66,5.93,"plaster")
        wall.box(end-.33,end-.10,.78,1.015,3.7,5.67,"trim")
        wall.box(start+.08,end-.25,.92,1.00,4.18,4.24,"rail")
        for x in np.arange(start+.19,end-.27,.155):
            wall.box(x-.013,x+.013,.936,.982,3.72,4.19,"rail")
    return mesh


def unmarked_bend(roads):
    # Follow the mapped uphill road through the junction visible at 03:37.
    # A narrow mask keeps the intersecting road outside the footage extent.
    first = Point(437.0, 3650.2)
    last = Point(402.9, 3706.7)
    halves = []
    for segment in roads["segments"]:
        if 628054537 not in segment["way_ids"] or "node:5929131676" not in segment["nodes"]:
            continue
        line = LineString(segment["xy"])
        endpoint = first if line.distance(first) < line.distance(last) else last
        junction = line.length if segment["nodes"][-1] == "node:5929131676" else 0.0
        halves.append(substring(line, line.project(endpoint), junction))
    line = linemerge(halves)
    if len(halves) != 2 or line.geom_type != "LineString" or line.length < 40:
        raise ValueError("The two filmed approaches to the uphill bend were not found")
    area = line.buffer(1.45, cap_style="flat")
    return [latlon(p) for p in list(area.exterior.coords)[:-1]]


def prepare(base, output, stills, features, glb):
    polygons = {row["id"]: orient(Polygon(row["xy"]),1) for row in read(features)
                if row["id"] in {"ms-149", "ms-158"}}
    villa = polygons["ms-158"]
    pale = polygons["ms-149"]
    outline = np.asarray(villa.exterior.coords)
    end, start = outline[8:10]
    direction = (end-start)/np.linalg.norm(end-start)
    normal = direction[[1,0]] * [-1,1]
    # The terrace and the lower garage share one Microsoft roof polygon.
    # Retain the villa trace and cut the photographed lower wing at its
    # wall return. The depth behind the visible shutter is an estimate.
    garage = Polygon([start,end,end-normal*6.15,start-normal*6.15]).intersection(villa)
    main = villa.difference(garage)
    if (garage.geom_type != "Polygon" or main.geom_type != "Polygon"
            or garage.area < 18 or main.area < 75):
        raise ValueError("The split did not preserve the two filmed building volumes")
    triangles = road_tris(glb, ("1ROAD_calzada_", "1LOOSE_calzada_"))[:,:,::2].copy()
    triangles[:,:,1] *= -1
    asphalt = local_asphalt(triangles, LineString([start,end]))
    if garage.distance(asphalt) < .25:
        raise ValueError("The traced garage wall is too close to driving asphalt")
    pale_outline = np.asarray(pale.exterior.coords)
    edge = LineString(pale_outline[:2])
    parking_start = np.asarray(edge.interpolate(edge.length - 10.5).coords[0])
    parking_end = pale_outline[1]
    along = (parking_end-parking_start)/10.5
    outward = along[[1,0]] * [1,-1]
    parking = Polygon([parking_start,parking_end,parking_end+outward*2.1,parking_start+outward*2.1])
    parking = parking.difference(local_asphalt(triangles, edge))
    parts = [part for part in getattr(parking,"geoms",[parking]) if part.geom_type=="Polygon"]
    parking = max(parts,key=lambda part:part.area)
    if parking.area < 6 or parking.interiors:
        raise ValueError("The filmed parking strip has insufficient clear ground")
    shutil.copytree(base, output)
    door, door_ctrl = patch(stills,output,"btouratij_garage_dark_shutter",188,
                           [[1293,430],[1618,245],[1635,781],[1302,824]],(480,315))
    block, block_ctrl = patch(stills,output,"btouratij_garage_blockwork",187,
                             [[1300,510],[1510,504],[1513,625],[1300,641]],(360,240))
    pale_skin, pale_ctrl = patch(stills,output,"btouratij_pale_uphill_plaster",212,
                                [[1008,377],[1058,363],[1060,400],[1009,417]],(278,219))
    data = read(output/"buildings.json")
    previous = next(row for row in data["by_point"] if row["name"].startswith("B3 villa uphill"))
    data["by_point"].remove(previous)
    prior = next(row for row in data["by_point"] if row["name"].startswith("B5 pale block"))
    data["by_point"].remove(prior)
    data["remove"].append({"lat": previous["lat"], "lon": previous["lon"],
                           "source": "Split the combined Microsoft roof outline at the filmed lower garage."})
    main_record = add_house(previous["name"], main, 2, previous["facades"][0]["image"],
                            previous["roof_colour"], previous["source"])
    garage_record = add_house("Low garage by the uphill villa gate", garage, 1, block, "#8c8678",
                              f"{TOUR}&t=188s, Esri z19 and reconstructed camera approach.")
    garage_edges = list(orient(garage,1).exterior.coords)
    front = LineString([start,end])
    edge_scores = [LineString([a,b]).intersection(front.buffer(.02)).length
                   for a,b in zip(garage_edges[:-1],garage_edges[1:],strict=True)]
    best = int(np.argmax(edge_scores))
    if edge_scores[best] < front.length-.15:
        raise ValueError("The mapped garage no longer has the correct road-facing edge")
    garage_record["facades"][best].update(image=door,fit="stretch")
    pale_record = add_house("Pale three-tier house on the uphill bend", pale, 3, pale_skin,
                            "#acaaa0",f"{TOUR}&t=212s, Esri z19 and SfM viewing direction.")
    pale_record.pop("ring")
    data["by_point"].append(pale_record | location(pale.centroid.coords[0]))
    data["add"].extend([main_record, garage_record])
    dump(output/"buildings.json",data)

    details = read(output/"s1_details.json")
    details["paved_surfaces"] = [row for row in details["paved_surfaces"] if row["id"] != "btouratij-b5-uphill-apron"]
    details["unmarked_road_sections"].append({
        "id":"btouratij-uphill-pale-house-unmarked", "ring":unmarked_bend(read(glb.with_suffix(".roads.json"))),
        "state":"shape", "source":f"{TOUR}&t=206s. Bare asphalt on both approaches to the bend through 03:41.",
    })
    details["paved_surfaces"].append({
        "id":"btouratij-uphill-pale-house-parking-edge",
        "ring":[latlon(p) for p in list(parking.exterior.coords)[:-1]],"surface":"asphalt",
        "state":"shape","source":f"{TOUR}&t=212s and Esri z19. Roadside apron at the house located by the camera direction.",
    })
    dump(output/"s1_details.json",details)
    # This former fence section cut across the doorway and is absent from
    # the matching view. Preserve the iron garden gate higher up the lane.
    walls = read(output/"walls.json")
    walls = [row for row in walls if row["id"] != "btouratij-b3-low-garden-base-1"]
    dump(output/"walls.json",walls)
    landmarks = [row for row in read(output/"landmarks.json") if row["id"] != "btouratij-b3-roadside-rails-1"]
    pale_asset = house_details(pale_outline).save(
        output, "btouratij-pale-uphill-house-relief",
        f"{TOUR}&t=212s. Projecting porch, distinct openings and wall-mounted AC from the confirmed ms-149 façade.")
    landmarks.append(pale_asset)
    dump(output/"landmarks.json",landmarks)
    dump(output/"uphill-extension-controls.json",{
        "door":door_ctrl,"block":block_ctrl,"pale_plaster":pale_ctrl,
        "garage_road_clearance_m":garage.distance(asphalt),
        "garage_area_m2":garage.area,"pale_house_source_id":"ms-149","pale_house_apron_m2":parking.area,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base","output","stills","features","glb"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.base,args.output,args.stills,args.features,args.glb)


if __name__ == "__main__":
    main()
