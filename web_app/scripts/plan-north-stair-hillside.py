"""Calculate a continuous #62 hillside tied to the published roads and terraces."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import RegularGridInterpolator


X_TOP, Y_TOP = -384.85, 25.21907
X_FOOT, Y_FOOT = -319.25, 1.82904
HALF_STAIR = 6.15811
MIN_OFFSET, MAX_OFFSET = -38., 64.
LEFT = [(-38,-373.6),(-36,-375.2),(-34,-382.5),(-31,-388.1),(-28,-387.8),
        (-25,-386.1),(-23,-385.25),(23,-385.25),(25,-385.15),(29,-383.7),
        (36,-383.7),(41,-384.55),(50,-383.85),(64,-382.7)]
RIGHT = [(-38,-321.35),(-32,-320.30),(-25,-319.80),(-17,-319.26),(-13,-319.1),(-8,-319.0),
         (-6,-318.85),(22,-318.85),(25,-317.85),(29,-317.45),(32,-317.7),
         (36,-318.55),(44,-319.30),(52,-320.70),(64,-322.40)]


def checkpoint_height(data, x, offset, mode, selection):
    step = data["step"]
    j = int(round((offset - data["offset0"]) / step))
    i = int(round((x - data["x0"]) / step))
    hits = data["samples"][i][j][mode]
    names = data["names"][mode]
    for tag, height in hits:
        if selection(names[tag]):
            return height
    return None


def source_height(data, x, offset, mode=0, selection=lambda label: True):
    step = data["step"]
    x0, o0 = data["x0"], data["offset0"]
    i, j = (x-x0)/step, (offset-o0)/step
    ix, iy = int(i), int(j)
    u, v = i-ix, j-iy
    pairs = ((ix,iy,(1-u)*(1-v)), (ix+1,iy,u*(1-v)), (ix,iy+1,(1-u)*v), (ix+1,iy+1,u*v))
    valid = [(h,w) for a,b,w in pairs if w>1e-6 and (h:=checkpoint_height(data,x0+a*step,o0+b*step,mode,selection)) is not None]
    if valid:
        return sum(h*w for h,w in valid)/sum(w for _,w in valid)
    return None


def mix(a, b, t):
    return a + (b-a)*t


def transition(value, first, last):
    t = float(np.clip((value-first)/(last-first),0,1))
    return t*t*(3-2*t)


def point_at(rows, offset):
    return float(np.interp(offset, *zip(*rows)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    parser.add_argument("landmarks", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--migration", required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.samples.read_text())
    metadata = json.loads(args.landmarks.read_text())
    stair = metadata["road_rework_stage"]["north_terrace_and_stairs"]["stairs"]
    positions = {p["id"]: complex(p["position"][0], -p["position"][2]) for p in metadata["landmarks"]}
    reference = args.migration / "03_模型参考"
    with (reference / "第31版_确认定位图/地标对照.csv").open(encoding="utf-8-sig") as book:
        anchors = {r["编号"]: complex(float(r["向东米"]), float(r["向北米"])) for r in csv.DictReader(book)}
    with (reference / "地形/XYZ.csv").open(encoding="utf-8-sig") as book:
        dem = {(float(r["East_m"]),float(r["North_m"])): float(r["Elevation_m"]) for r in csv.DictReader(book)}
    east = sorted({e for e,_ in dem})
    north = sorted({n for _,n in dem})
    sample_dem = RegularGridInterpolator((east,north), np.array([[dem[e,n] for n in north] for e in east]))
    scale = (positions["yixiantang"]-positions["gate_paifang"])/(anchors["2"]-anchors["1"])
    start, end = stair["start"], stair["end"]

    def relief(x, offset):
        center = -start[2] -(end[2]-start[2])*(x-start[0])/(end[0]-start[0])
        central = (complex(x,center)-positions["gate_paifang"])/scale+anchors["1"]
        shoulder = central+1j*offset/scale
        return float(np.diff(sample_dem([(central.real,central.imag),(shoulder.real,shoulder.imag)]))[0])
    x_axis = [point[0] for point in stair["route"]]
    stair_y = [point[1] for point in stair["route"]]

    def pavement(label):
        return any(word in label for word in (
            "复核路网 · 沥青路面", "62 广场下行楼梯 · 理科楼侧接道", "62 广场下行楼梯 · 上层广场接道",
            "男三区B座 · 上层广场直路", "山地球场步道",
        ))

    def lower_road_height(x, offset):
        fallback = float(np.interp(offset,[-38,-32,-24,-17,-12,-8,-5,0,22,32,44,64],
                                  [.34,.55,1.18,1.0,.87,1.21,1.5,1.829,3.5,4.75,6.65,9.85]))
        return next((ground for shift in (0.,.35,.7,1.,1.35)
                     if (ground := source_height(data,x+shift,offset,selection=pavement)) is not None),
                    fallback) - .028

    def upper_road_height(x, offset):
        return (source_height(data, x, offset, selection=pavement)
                or source_height(data, x-.35, offset, selection=pavement)
                or source_height(data, x, offset)
                or Y_TOP) - .025

    offsets = sorted({*np.linspace(MIN_OFFSET, MAX_OFFSET, 205),
                      -HALF_STAIR-.08, -HALF_STAIR, HALF_STAIR, HALF_STAIR+.08})
    lower = [lower_road_height(point_at(RIGHT,offset), offset) for offset in offsets]
    lower = gaussian_filter1d(lower, 1.4,mode="nearest")
    upper = [upper_road_height(point_at(LEFT,offset), offset) for offset in offsets]
    upper = gaussian_filter1d(upper, 1.6,mode="nearest")
    along = np.linspace(0.,1.,154)

    def outside(offset):
        left,right = point_at(LEFT,offset),point_at(RIGHT,offset)
        return gaussian_filter1d([source_height(data, mix(left,right,frac), offset, mode=1) for frac in along],1.35,mode="nearest")

    south = outside(MIN_OFFSET)
    north = outside(MAX_OFFSET)
    rows = []
    for idx, offset in enumerate(offsets):
        left,right = point_at(LEFT,offset),point_at(RIGHT,offset)
        row = []
        for col, frac in enumerate(along):
            x = mix(left,right,frac)
            linear = mix(upper[idx],lower[idx],frac)
            correction = .18 * relief(x,offset) * np.sin(np.pi*frac)
            height = linear+correction
            if offset >= 0:
                # The broad north shoulder eases into the higher, separately graded dormitory bench.
                crown = mix(upper[idx],lower[idx],frac**3.45)
                height = mix(height,crown,transition(offset,10.,55.))
                # Move contour curvature outward where the intact basketball bench begins.
                edge_weight = transition(offset,49.,MAX_OFFSET)
                if x > -343.:
                    edge_weight = mix(edge_weight,transition(offset,59.,MAX_OFFSET),transition(x,-343.,-334.))
                height = mix(height,north[col]-.012,edge_weight)
            else:
                # Match the low sidewalk along the east margin by starting the descent
                # farther uphill. Use a short eased transition from the bank to the sidewalk.
                tie = transition(-offset,8.5,14.)
                toe_x = mix(right,-327.42,tie)
                toe_y = mix(lower[idx],.187,tie)
                footrun = right-toe_x
                if x < toe_x:
                    segment = (x-left)/(toe_x-left)
                    easing = 1.45 * tie / (toe_x-left)
                    if easing > 0.001 and segment > 1-easing:
                        u = (1-segment)/easing
                        segment = 1-easing*u*u*(2-u)
                    height = mix(upper[idx],toe_y,segment)+correction
                else:
                    feather = transition(x,max(toe_x,right-min(footrun,2.25)),right) if footrun>.001 else 1.
                    height = mix(toe_y,lower[idx],feather)
                # The intact canteen foothill supplies the outer boundary.
                height = mix(height,south[col]-.012,transition(-offset,21.,-MIN_OFFSET))
            # The built stair has a low stone wall. Keep a narrow bedding strip beneath it
            # and gradually relax the stair geometry into the independently graded hillside.
            stair_distance = abs(offset)
            if stair_distance < 11.5 and X_TOP-.40 < x < X_FOOT+.21:
                step_grade = float(np.interp(x, x_axis, stair_y))
                foundation = min(step_grade-.242, max(step_grade-.267, height))
                height = mix(foundation,height,transition(stair_distance,HALF_STAIR+.03,11.5))
            road = source_height(data,x,offset,selection=pavement)
            if road is not None and (x<X_TOP-.02 or x>X_FOOT+.03 or (offset< -10 and x> -323.5)):
                height = min(height,road-.023)
            row.append([float(x),round(float(height),5)])
        rows.append(row)
    args.output.write_text(json.dumps({"offsets":offsets,"rows":rows},separators=(",",":"),allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
