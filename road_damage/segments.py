from .geo import haversine_m

SEGMENT_M = 50      # လမ်းကို ဘယ်နှမီတာစီ ခွဲမလဲ
MATCH_M = 30        # detection ကို ဒီအကွာအဝေးအတွင်း အပိုင်းနဲ့ ချိတ်
JUMP_M = 300        # GPS ဒီထက်ခုန်ရင် လမ်းပြတ်သွားတယ်လို့ သတ်မှတ်
WEIGHT = {"pothole": 3, "alligator_crack": 2,
          "longitudinal_crack": 1, "transverse_crack": 1}


def level_of(score):
    if score <= 0:
        return "none"
    if score < 3:
        return "minor"
    if score < 6:
        return "moderate"
    return "severe"


def build_segments(points):
    segs, cur, dist = [], [], 0.0

    def flush():
        if len(cur) > 1:
            segs.append({"coords": list(cur), "score": 0.0, "count": 0})

    for p in points:
        if cur:
            step = haversine_m(cur[-1][0], cur[-1][1], p[0], p[1])
            if step > JUMP_M:
                flush()
                cur.clear()
                dist = 0.0
            else:
                dist += step
        cur.append(p)
        if dist >= SEGMENT_M:
            flush()
            cur[:] = [p]
            dist = 0.0
    flush()
    return segs


def assign(segs, dets):
    for d in dets:
        best, best_d = None, MATCH_M
        for s in segs:
            for lat, lon in s["coords"]:
                dd = haversine_m(d["lat"], d["lon"], lat, lon)
                if dd < best_d:
                    best, best_d = s, dd
        if best:
            best["score"] += WEIGHT.get(d["label"], 1) * d["confidence"]
            best["count"] += 1


def report_features(points, dets):
    """GPS track တစ်ခုကို အပိုင်းခွဲပြီး level အလိုက် LineString feature တွေ ပြန်ပေး"""
    segs = build_segments(points)
    assign(segs, dets)
    return [{
        "type": "Feature",
        "geometry": {"type": "LineString",
                     "coordinates": [[lon, lat] for lat, lon in s["coords"]]},
        "properties": {"level": level_of(s["score"]), "count": s["count"]},
    } for s in segs]


def point_feature(lat, lon, level, count):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"level": level, "count": count},
    }
