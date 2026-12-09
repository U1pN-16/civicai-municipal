import math

from .geo import haversine_m

SEGMENT_M = 50      # လမ်းကို ဘယ်နှမီတာစီ ခွဲမလဲ
MATCH_M = 30        # detection ကို ဒီအကွာအဝေးအတွင်း အပိုင်းနဲ့ ချိတ်
JUMP_M = 300        # GPS ဒီထက်ခုန်ရင် လမ်းပြတ်သွားတယ်လို့ သတ်မှတ်
WEIGHT = {"pothole": 3, "alligator_crack": 2,
          "longitudinal_crack": 1, "transverse_crack": 1}

LEVEL_RANK = {"none": 0, "minor": 1, "moderate": 2, "severe": 3}
MERGE_DIST_M = 15.0
MERGE_SAMPLE_M = 10.0
MERGE_MIN_SHARED_M = 20.0
DIR_DOT_MIN = 0.5          # |cos| ≥ 0.5 → similar / anti-parallel (not a crossing)
DAMAGE_OVERRIDE = frozenset({"minor", "moderate", "severe"})


def level_of(score):
    if score <= 0:
        return "none"
    if score < 3:
        return "minor"
    if score < 6:
        return "moderate"
    return "severe"


def worse_level(a, b):
    return a if LEVEL_RANK.get(a, 0) >= LEVEL_RANK.get(b, 0) else b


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


def project_dets_onto_track(dets, track_latlon):
    """Move each detection lat/lon onto the nearest point of track [(lat, lon), ...]."""
    if not dets or not track_latlon:
        return list(dets or [])
    from .osm_snap import nearest_on_latlon_line
    out = []
    for d in dets:
        nd = dict(d)
        plat, plon = nearest_on_latlon_line(d["lat"], d["lon"], track_latlon)
        nd["lat"], nd["lon"] = plat, plon
        out.append(nd)
    return out


def point_feature(lat, lon, level, count):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {"level": level, "count": count},
    }


def road_segment_feature(lat, lon, level, count, half_m=45):
    """Photo / pin-only report ကို အနီးဆုံး OSM လမ်းပေါ် လမ်းအတိုင်း ~90 m LineString။
    ပထမ local asset (road_damage/assets/yangon_highways.json)၊ မရမှ Overpass။
    နှစ်ခုလုံး မရ / အနီးမှာ လမ်းမရှိမှသာ အရှေ့-အနောက် stub ကို fallback သုံး"""
    try:
        from .osm_snap import snap_to_road
        coords = snap_to_road(lat, lon, half_m=half_m)
    except Exception:
        coords = None
    if not coords or len(coords) < 2:
        return short_segment_feature(lat, lon, level, count)
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coords},
        "properties": {"level": level, "count": count},
    }


def short_segment_feature(lat, lon, level, count, half_m=25):
    """Photo / pin-only report ကို အရှေ့-အနောက် ~50 m (half_m နှစ်ဖက်) LineString အဖြစ် ပြန်ပေး"""
    m_per_deg_lon = 111320.0 * max(abs(math.cos(math.radians(lat))), 1e-6)
    dlon = half_m / m_per_deg_lon
    return {
        "type": "Feature",
        "geometry": {"type": "LineString",
                     "coordinates": [[lon - dlon, lat], [lon + dlon, lat]]},
        "properties": {"level": level, "count": count},
    }


# ───────────── geometry helpers for merge / trim ─────────────
def _m_per_deg_lon(lat):
    return 111320.0 * max(abs(math.cos(math.radians(lat))), 1e-6)


def _line_length_m(coords):
    """GeoJSON [[lon, lat], ...] length in metres."""
    if not coords or len(coords) < 2:
        return 0.0
    total = 0.0
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        total += haversine_m(la1, lo1, la2, lo2)
    return total


def _sample_line(coords, step_m=MERGE_SAMPLE_M):
    """Densify GeoJSON line to ~step_m samples. Returns [(lon, lat), ...]."""
    if not coords:
        return []
    if len(coords) == 1:
        return [tuple(coords[0])]
    out = [tuple(coords[0])]
    carry = 0.0
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        seg = haversine_m(la1, lo1, la2, lo2)
        if seg < 1e-6:
            continue
        # walk along segment
        pos = step_m - carry
        while pos < seg:
            u = pos / seg
            out.append((lo1 + u * (lo2 - lo1), la1 + u * (la2 - la1)))
            pos += step_m
        carry = (carry + seg) % step_m
    last = tuple(coords[-1])
    if abs(out[-1][0] - last[0]) > 1e-7 or abs(out[-1][1] - last[1]) > 1e-7:
        out.append(last)
    return out


def _dist_point_to_line(lon, lat, coords):
    """Metres from point to nearest place on GeoJSON line."""
    if not coords:
        return float("inf")
    if len(coords) == 1:
        return haversine_m(lat, lon, coords[0][1], coords[0][0])
    lat0, lon0 = lat, lon
    mx = _m_per_deg_lon(lat0)
    px, py = 0.0, 0.0
    best = float("inf")
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        ax, ay = (lo1 - lon0) * mx, (la1 - lat0) * 111320.0
        bx, by = (lo2 - lon0) * mx, (la2 - lat0) * 111320.0
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        if l2 == 0:
            d = math.hypot(px - ax, py - ay)
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            qx, qy = ax + t * dx, ay + t * dy
            d = math.hypot(px - qx, py - qy)
        if d < best:
            best = d
    return best


def _tangent_at(coords, idx, lat0):
    """Unit tangent (east_m, north_m) near sample index on densified coords."""
    n = len(coords)
    if n < 2:
        return (1.0, 0.0)
    i0 = max(0, min(idx, n - 2))
    i1 = i0 + 1
    mx = _m_per_deg_lon(lat0)
    lo0, la0 = coords[i0]
    lo1, la1 = coords[i1]
    dx = (lo1 - lo0) * mx
    dy = (la1 - la0) * 111320.0
    L = math.hypot(dx, dy) or 1.0
    return (dx / L, dy / L)


def _directions_similar(coords_a, coords_b, close_pairs, lat0):
    """close_pairs: list of (ia, ib) sample indices that are near each other."""
    if not close_pairs:
        return False
    ok = 0
    for ia, ib in close_pairs[:12]:
        ta = _tangent_at(coords_a, ia, lat0)
        tb = _tangent_at(coords_b, ib, lat0)
        if abs(ta[0] * tb[0] + ta[1] * tb[1]) >= DIR_DOT_MIN:
            ok += 1
    return ok >= max(1, len(close_pairs[:12]) // 2)


def lines_overlap(coords_a, coords_b, dist_m=MERGE_DIST_M, sample_m=MERGE_SAMPLE_M):
    """True if lines share substantial length within dist_m and similar direction.
    Right-angle crossings do not count as overlap."""
    if not coords_a or not coords_b or len(coords_a) < 2 or len(coords_b) < 2:
        return False
    sa = _sample_line(coords_a, sample_m)
    sb = _sample_line(coords_b, sample_m)
    if len(sa) < 2 or len(sb) < 2:
        return False
    lat0 = sa[0][1]
    close_a = []
    pairs = []
    for ia, (lo, la) in enumerate(sa):
        best_d, best_ib = dist_m + 1, None
        for ib, (lo2, la2) in enumerate(sb):
            d = haversine_m(la, lo, la2, lo2)
            if d < best_d:
                best_d, best_ib = d, ib
        if best_d <= dist_m:
            close_a.append(ia)
            pairs.append((ia, best_ib))
    close_b = 0
    for lo, la in sb:
        if _dist_point_to_line(lo, la, coords_a) <= dist_m:
            close_b += 1
    shared_m = min(len(close_a), close_b) * sample_m
    frac_a = len(close_a) / len(sa)
    substantial = shared_m >= MERGE_MIN_SHARED_M or (frac_a >= 0.4 and len(close_a) >= 2)
    if not substantial:
        return False
    return _directions_similar(sa, sb, pairs, lat0)


def _project_param(lon, lat, coords):
    """Arc-length (m) along coords of the nearest projection of point."""
    if not coords:
        return 0.0
    lat0, lon0 = coords[0][1], coords[0][0]
    mx = _m_per_deg_lon(lat0)
    px, py = (lon - lon0) * mx, (lat - lat0) * 111320.0
    best_d, best_s = float("inf"), 0.0
    s_at = 0.0
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        ax, ay = (lo1 - lon0) * mx, (la1 - lat0) * 111320.0
        bx, by = (lo2 - lon0) * mx, (la2 - lat0) * 111320.0
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        seg_len = math.sqrt(l2) if l2 else 0.0
        if l2 == 0:
            d = math.hypot(px - ax, py - ay)
            t = 0.0
        else:
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            qx, qy = ax + t * dx, ay + t * dy
            d = math.hypot(px - qx, py - qy)
        if d < best_d:
            best_d = d
            best_s = s_at + t * seg_len
        s_at += seg_len
    return best_s


def _point_at_length(coords, s_target):
    """Point [[lon,lat] point] at arc-length s_target along coords."""
    if not coords:
        return None
    if s_target <= 0:
        return list(coords[0])
    walked = 0.0
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        seg = haversine_m(la1, lo1, la2, lo2)
        if walked + seg >= s_target:
            u = 0.0 if seg < 1e-9 else (s_target - walked) / seg
            return [lo1 + u * (lo2 - lo1), la1 + u * (la2 - la1)]
        walked += seg
    return list(coords[-1])


def _subline(coords, s0, s1):
    """Extract open sub-line between arc-lengths s0..s1 (inclusive), keeping vertices."""
    if not coords or len(coords) < 2 or s1 <= s0:
        return []
    out = [_point_at_length(coords, s0)]
    walked = 0.0
    for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
        seg = haversine_m(la1, lo1, la2, lo2)
        next_w = walked + seg
        # vertex at end of this segment (coords point lo2,la2) sits at next_w
        if s0 < next_w < s1 and seg > 1e-9:
            out.append([lo2, la2])
        walked = next_w
    end = _point_at_length(coords, s1)
    if abs(out[-1][0] - end[0]) > 1e-7 or abs(out[-1][1] - end[1]) > 1e-7:
        out.append(end)
    dedup = [out[0]]
    for c in out[1:]:
        if abs(c[0] - dedup[-1][0]) > 1e-7 or abs(c[1] - dedup[-1][1]) > 1e-7:
            dedup.append(c)
    return dedup if len(dedup) >= 2 else []


def _extend_line(base, other, dist_m=MERGE_DIST_M):
    """Union along the road: keep base (longer) shape, extend by other's overhangs."""
    if not other or len(other) < 2:
        return [list(c) for c in base]
    if not base or len(base) < 2:
        return [list(c) for c in other]

    near = [_dist_point_to_line(lo, la, base) <= dist_m for lo, la in other]
    # prefix overhang (start of other not on base)
    i = 0
    while i < len(near) and not near[i]:
        i += 1
    prefix = other[:i] if i > 0 else []
    # suffix overhang
    j = len(near) - 1
    while j >= 0 and not near[j]:
        j -= 1
    suffix = other[j + 1:] if j < len(near) - 1 else []

    out = []
    # Attach prefix so it ends near base start
    if prefix:
        # Orient prefix to end at the vertex closest to base[0]
        if haversine_m(prefix[0][1], prefix[0][0], base[0][1], base[0][0]) < \
           haversine_m(prefix[-1][1], prefix[-1][0], base[0][1], base[0][0]):
            prefix = list(reversed(prefix))
        out.extend(list(c) for c in prefix)
    out.extend(list(c) for c in base)
    if suffix:
        if haversine_m(suffix[-1][1], suffix[-1][0], base[-1][1], base[-1][0]) < \
           haversine_m(suffix[0][1], suffix[0][0], base[-1][1], base[-1][0]):
            suffix = list(reversed(suffix))
        for c in suffix:
            out.append(list(c))

    dedup = [out[0]]
    for c in out[1:]:
        if abs(c[0] - dedup[-1][0]) > 1e-7 or abs(c[1] - dedup[-1][1]) > 1e-7:
            dedup.append(c)
    return dedup if len(dedup) >= 2 else [list(c) for c in base]


def merge_damage_features(feats):
    """Merge overlapping verified-damage LineStrings on the same road.

    Keeps worst level (none < minor < moderate < severe), sums detection counts,
    and sets report_count = number of distinct report_id values.
    Right-angle crossings are not merged.
    """
    if not feats:
        return []

    items = []
    for f in feats:
        geom = f.get("geometry") or {}
        if geom.get("type") != "LineString":
            continue
        coords = geom.get("coordinates") or []
        if len(coords) < 2:
            continue
        props = dict(f.get("properties") or {})
        rid = props.get("report_id")
        rids = set()
        if rid is not None:
            rids.add(rid)
        # already-merged features may carry report_ids
        for x in props.get("report_ids") or []:
            rids.add(x)
        items.append({
            "coords": [list(c) for c in coords],
            "level": props.get("level") or "none",
            "count": int(props.get("count") or 0),
            "report_ids": rids,
        })

    changed = True
    while changed:
        changed = False
        n = len(items)
        used = [False] * n
        nxt = []
        for i in range(n):
            if used[i]:
                continue
            acc = {
                "coords": items[i]["coords"],
                "level": items[i]["level"],
                "count": items[i]["count"],
                "report_ids": set(items[i]["report_ids"]),
            }
            for j in range(i + 1, n):
                if used[j]:
                    continue
                if lines_overlap(acc["coords"], items[j]["coords"]):
                    a_len = _line_length_m(acc["coords"])
                    b_len = _line_length_m(items[j]["coords"])
                    if a_len >= b_len:
                        acc["coords"] = _extend_line(acc["coords"], items[j]["coords"])
                    else:
                        acc["coords"] = _extend_line(items[j]["coords"], acc["coords"])
                    acc["level"] = worse_level(acc["level"], items[j]["level"])
                    acc["count"] += items[j]["count"]
                    acc["report_ids"] |= items[j]["report_ids"]
                    used[j] = True
                    changed = True
            nxt.append(acc)
        items = nxt

    out = []
    for it in items:
        rc = len(it["report_ids"]) if it["report_ids"] else 1
        out.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": it["coords"]},
            "properties": {
                "level": it["level"],
                "count": it["count"],
                "report_count": rc,
            },
        })
    return out


def _sample_covered_flags(coords, damage_coords_list, dist_m=MERGE_DIST_M,
                          sample_m=MERGE_SAMPLE_M):
    """For densified samples of coords, True if near a damaging line with similar dir."""
    samples = _sample_line(coords, sample_m)
    if not samples:
        return [], []
    lat0 = samples[0][1]
    flags = []
    for i, (lo, la) in enumerate(samples):
        covered = False
        ta = _tangent_at(samples, i, lat0)
        for dcoords in damage_coords_list:
            if _dist_point_to_line(lo, la, dcoords) > dist_m:
                continue
            # direction vs damage line at nearest sample
            ds = _sample_line(dcoords, sample_m)
            if len(ds) < 2:
                continue
            best_ib, best_d = 0, float("inf")
            for ib, (lo2, la2) in enumerate(ds):
                dd = haversine_m(la, lo, la2, lo2)
                if dd < best_d:
                    best_d, best_ib = dd, ib
            tb = _tangent_at(ds, best_ib, lat0)
            if abs(ta[0] * tb[0] + ta[1] * tb[1]) >= DIR_DOT_MIN:
                covered = True
                break
        flags.append(covered)
    return samples, flags


def subtract_line_by_damage(coords, damage_coords_list, dist_m=MERGE_DIST_M,
                            sample_m=MERGE_SAMPLE_M):
    """Return remaining open pieces of coords after removing stretches overlapping damage."""
    if not coords or len(coords) < 2:
        return []
    if not damage_coords_list:
        return [[list(c) for c in coords]]

    samples, flags = _sample_covered_flags(coords, damage_coords_list, dist_m, sample_m)
    if not samples:
        return [[list(c) for c in coords]]
    if all(flags):
        return []
    if not any(flags):
        return [[list(c) for c in coords]]

    # Build contiguous uncovered sample runs → map to arc-length on original coords
    pieces = []
    run_start = None
    for i, cov in enumerate(flags):
        if not cov and run_start is None:
            run_start = i
        if (cov or i == len(flags) - 1) and run_start is not None:
            end_i = i - 1 if cov else i
            if end_i >= run_start:
                s0 = _project_param(samples[run_start][0], samples[run_start][1], coords)
                s1 = _project_param(samples[end_i][0], samples[end_i][1], coords)
                if s1 < s0:
                    s0, s1 = s1, s0
                # pad slightly so short remnants keep ≥2 points
                if s1 - s0 < 5.0:
                    s1 = s0 + 5.0
                part = _subline(coords, s0, s1)
                if len(part) >= 2:
                    pieces.append(part)
            run_start = None
    return pieces


def trim_good_by_damage(good_feats, damage_feats):
    """Public-map only: remove / trim officer-good lines where verified damage overlaps.

    Levels minor/moderate/severe remove green. Level ``none`` (gray) does not.
    Does not mutate DB rows — geometry filter only.
    """
    damaging = []
    for f in damage_feats or []:
        props = f.get("properties") or {}
        if props.get("level") not in DAMAGE_OVERRIDE:
            continue
        geom = f.get("geometry") or {}
        coords = geom.get("coordinates") or []
        if geom.get("type") == "LineString" and len(coords) >= 2:
            damaging.append(coords)

    out = []
    for g in good_feats or []:
        props = dict(g.get("properties") or {})
        geom = g.get("geometry") or {}
        coords = geom.get("coordinates") or []
        if geom.get("type") != "LineString" or len(coords) < 2:
            continue
        if not damaging:
            out.append(g)
            continue
        pieces = subtract_line_by_damage(coords, damaging)
        for piece in pieces:
            out.append({
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": piece},
                "properties": props,
            })
    return out
