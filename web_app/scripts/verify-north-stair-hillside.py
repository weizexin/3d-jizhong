"""Check visible and collision hillside surfaces, then store stable release probes."""
import argparse
import json
from math import hypot, floor, ceil
from pathlib import Path

import numpy as np

NODE = "地形连续修补 · 三饭堂宽梯整坡"
PROTECTED = [("上层广场校道", -388., 0.), ("广场接道北端", -385., 12.),
             ("坡脚原校道", -316., 0.), ("理科楼下层步道", -324., -27.),
             ("男三B座上层直路", -388., 63.), ("北侧球场西侧校道", -389., 89.),
             ("北侧球场", -345.5, 102.)]


def names(data, mode, hits):
    return [(data["names"][mode][index].split(" ",1)[1], y) for index,y in hits]


def hit_at(data, x, offset, mode):
    idx = int(round((x-data["x0"])/data["step"]))
    jdx = int(round((offset-data["offset0"])/data["step"]))
    values = names(data, mode, data["samples"][idx][jdx][mode])
    return values[0] if values else (None, None)


def center(stair, x):
    a,b=stair["start"],stair["end"]
    return a[2]+(x-a[0])*(b[2]-a[2])/(b[0]-a[0])


def descent(course):
    return [(a[1]-b[1])/hypot(a[0]-b[0],a[2]-b[2])*100 for a,b in zip(course,course[1:])]


def crossing_rate(model, x, o, dx, do):
    a, b = hit_at(model,x,o,1), hit_at(model,x+dx,o+do,1)
    if a[0]!=NODE or b[0]!=NODE:
        return None
    return (a[1]-b[1])*100/hypot(dx,.2154268*dx-do)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old",type=Path)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("landmarks",type=Path)
    args=parser.parse_args()
    old=json.loads(args.old.read_text())
    candidate=json.loads(args.candidate.read_text())
    landmarks=json.loads(args.landmarks.read_text())
    area=landmarks["road_rework_stage"]["north_terrace_and_stairs"]
    stair=area["stairs"]
    section_profiles=[]
    for offset in [-18.,-14.,-10.,10.,12.,18.,24.]:
        course=[]
        for x in np.arange(-382.,-327.99,3.):
            coll, vis=(hit_at(candidate,x,offset,mode) for mode in range(2))
            assert coll[0]==vis[0]==NODE, (offset,x,coll,vis)
            assert abs(coll[1]-vis[1])<=.002, (offset,x,coll,vis)
            course.append([float(x),coll[1],round(center(stair,x)-offset,5)])
        spread=descent(course)
        assert min(spread)>0 and max(spread)<62,(offset,spread)
        bounds=[max(0,floor(min(spread))-1),ceil(max(spread))+1]
        section_profiles.append({"offset_m":offset,"course":course,"grade_range_percent":bounds})
        print(f"断面横偏 {offset:+5.1f} 米，{len(course)} 点，顺坡 {min(spread):.2f}%–{max(spread):.2f}%")
    protected=[]
    for name,x,offset in PROTECTED:
        for mode in range(2):
            original, current = hit_at(old,x,offset,mode),hit_at(candidate,x,offset,mode)
            assert original[0]==current[0] and abs(original[1]-current[1])<=.008,(name,mode,original,current)
        collision=hit_at(candidate,x,offset,0)
        point=[x,collision[1],round(center(stair,x)-offset,5)]
        protected.append({"name":name,"position":point})
        print("保护点",name,point,collision[0])
    protected.append({"name":"男三上层广场","position":[-416.8006,25.2,-370.872]})
    protected.append({"name":"男三B座门槛","position":[-396.042362,25.229,-445.3]})

    matched = 0
    max_fit = 0.
    mask = {1: 0, 0: 0}
    for i,row in enumerate(candidate["samples"]):
        for point in row:
            coll,vis=[names(candidate,mode,h) for mode,h in enumerate(point)]
            ctop = coll and coll[0][0]==NODE
            vtop = vis and vis[0][0]==NODE
            if ctop:
                mask[0]+=1
            if vtop:
                mask[1]+=1
            if ctop and vtop:
                matched+=1
                max_fit=max(max_fit,abs(coll[0][1]-vis[0][1]))
    assert matched>20_000 and max_fit<=.002,(matched,max_fit)
    print(f"同一点可见和碰撞首击均为新坡面 {matched} 点，最大差 {max_fit:.3f} 米，两模型新坡首击分别 {mask}")

    x_samples = np.arange(-381.,-329.,.5)
    for low,high in [(-18.,-12.),(12.,24.)]:
        longitudinal=[v for x in x_samples for o in np.arange(low,high+.1,.5)
                       if (v:=crossing_rate(candidate,x,o,.5,0)) is not None]
        lateral=[v for x in x_samples for o in np.arange(low,high,.5)
                 if (v:=crossing_rate(candidate,x,o,0,.5)) is not None]
        count_reverse=sum(grade< -2 for grade in longitudinal)
        print(f"坡向与横向复测 {low:+.0f}…{high:+.0f} 米：纵向 {len(longitudinal)} 段，"
              f"反坡超过2% {count_reverse} 段，P05～P95 {np.percentile(longitudinal,[5,95]).tolist()}，"
              f"横向最大绝对坡 {max(map(abs,lateral)):.1f}%")
        assert count_reverse==0 and max(longitudinal)<80
    area["hillside"].update({"section_profiles":section_profiles,"protected_points":protected})
    args.landmarks.write_text(json.dumps(landmarks,ensure_ascii=False,indent=2)+"\n")


if __name__=="__main__":
    main()
