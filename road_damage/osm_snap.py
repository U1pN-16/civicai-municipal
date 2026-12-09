"""Pin / photo report ကို အနီးဆုံး OSM လမ်းပေါ် တင်ပြီး လမ်းအတိုင်း LineString ပြန်ပေး (stdlib သာ)

၁) ပထမဦးစွာ local asset `assets/yangon_highways.json` (OSM highway extract, Yangon) ကို သုံး —
   offline အပြည့်အလုပ်လုပ်၊ network မလို။
၂) local data မရှိ / point က local bbox အပြင် / အနီးမှာ local လမ်းမတွေ့ မှသာ Overpass ကို
   timeout တိုတိုနဲ့ မေး။
"""
import json
import math
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

LOCAL_ASSET = Path(__file__).resolve().parent / "assets" / "yangon_highways.json"
CELL_DEG = 0.001          # grid cell ~100 m
LOCAL_BBOX_MARGIN_DEG = 0.01

OVERPASS_URLS = [
    # try public mirrors in order; failing ones are skipped for DOWN_COOLDOWN_S
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
TIMEOUT_S = 3             # mirror တစ်ခုစီအတွက် — map ကို ကြာကြာမပိတ်စေရန် တိုထား
OVERPASS_BUDGET_S = 5      # mirror အားလုံးပေါင်း အများဆုံး ဒီအချိန်
DOWN_COOLDOWN_S = 300     # endpoint တစ်ခု fail ရင် ဒီအချိန်အတွင်း ကျော်သွား
FAIL_CACHE_S = 120        # snap မရတဲ့ နေရာကို ပြန်မမေးခင် စောင့်ချိန်
USER_AGENT = "CivicAI-road-snap/1.0"

HIGHWAY_RE = ("^(motorway|trunk|primary|secondary|tertiary|unclassified|"
              "residential|living_street|service)$")

_cache = {}          # key -> (coords or None, expires_at or None)
_down_until = {}     # url -> time
_lock = threading.Lock()

_local = None        # _LocalRoads or None
_local_tried = False
_local_lock = threading.Lock()


# ───────────── geometry helpers (local flat-earth metres) ─────────────
def _m_per_deg_lon(lat):
    return 111320.0 * max(abs(math.cos(math.radians(lat))), 1e-6)


def _to_xy(lat, lon, lat0, lon0):
    return ((lon - lon0) * _m_per_deg_lon(lat0), (lat - lat0) * 111320.0)


def _to_lonlat(x, y, lat0, lon0):
    return [lon0 + x / _m_per_deg_lon(lat0), lat0 + y / 111320.0]


def project_on_segment(p, a, b):
    """p ကို segment a-b ပေါ် အနီးဆုံး projection (clamped) နဲ့ t (0..1) ပြန်ပေး"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return a, 0.0
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    t = max(0.0, min(1.0, t))
    return (a[0] + t * dx, a[1] + t * dy), t


def closest_on_ways(p, ways_xy):
    """ways_xy: list of [(x, y), ...]. အနီးဆုံး projection (dist, way_idx, seg_idx, t) ပြန်ပေး"""
    best = None
    for wi, pts in enumerate(ways_xy):
        for si in range(len(pts) - 1):
            q, t = project_on_segment(p, pts[si], pts[si + 1])
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            if best is None or d < best[0]:
                best = (d, wi, si, t)
    return best


def _cum_lengths(pts):
    cum = [0.0]
    for i in range(len(pts) - 1):
        cum.append(cum[-1] + math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]))
    return cum


def _point_at(pts, cum, s):
    if s <= 0:
        return pts[0]
    if s >= cum[-1]:
        return pts[-1]
    for i in range(len(cum) - 1):
        if cum[i] <= s <= cum[i + 1]:
            seg = cum[i + 1] - cum[i]
            u = 0.0 if seg == 0 else (s - cum[i]) / seg
            return (pts[i][0] + u * (pts[i + 1][0] - pts[i][0]),
                    pts[i][1] + u * (pts[i + 1][1] - pts[i][1]))
    return pts[-1]


CLOSED_TOL_M = 0.5        # xy (metres): start≈end → closed ring (roundabout / loop)
CLOSED_TOL_DEG = 1e-5     # lat/lon degrees (~1 m)
CLOSED_MIN_HALF_M = 15.0  # closed ring ပေါ် အနည်းဆုံး half length
CLOSED_MAX_FRAC = 0.25    # closed ring ပေါ် half_m ≤ 0.25*ring → arc ≤ ring တစ်ဝက်


def _is_closed_xy(pts, tol_m=CLOSED_TOL_M):
    """metres xy points: start≈end ဖြစ်ရင် closed"""
    return (len(pts) >= 2
            and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= tol_m)


def _is_closed_latlon(pts):
    """(lat, lon) points: first≈last (within ~1e-5 deg) ဖြစ်ရင် closed"""
    return (len(pts) >= 2
            and abs(pts[0][0] - pts[-1][0]) <= CLOSED_TOL_DEG
            and abs(pts[0][1] - pts[-1][1]) <= CLOSED_TOL_DEG)


def walk_along_way(pts, seg_idx, t, half_m):
    """way vertex chain ပေါ် (seg_idx, t) နေရာကနေ နှစ်ဖက် half_m စီ လျှောက်ပြီး sub-line ပြန်ပေး
    Closed ring (start≈end) ဖြစ်ရင် half_m ကို လျှော့ပြီး တိုတဲ့ open arc ပဲ ပြန်ပေး
    (roundabout သေးသေးကို အပြည့် ပိတ်ကွင်းအဖြစ် မဆွဲမိစေရန်)"""
    if len(pts) < 2:
        return []
    cum = _cum_lengths(pts)
    total = cum[-1]
    if total > 0 and _is_closed_xy(pts):
        half_m = min(half_m, max(CLOSED_MIN_HALF_M, CLOSED_MAX_FRAC * total))
    s = cum[seg_idx] + t * (cum[seg_idx + 1] - cum[seg_idx])
    s0, s1 = max(0.0, s - half_m), min(cum[-1], s + half_m)
    out = [_point_at(pts, cum, s0)]
    for j in range(len(pts)):
        if s0 + 1e-6 < cum[j] < s1 - 1e-6:
            out.append(pts[j])
    out.append(_point_at(pts, cum, s1))
    dedup = [out[0]]
    for q in out[1:]:
        if math.hypot(q[0] - dedup[-1][0], q[1] - dedup[-1][1]) > 0.01:
            dedup.append(q)
    return dedup


def snap_ways(lat, lon, ways, half_m=45, search_m=80):
    """ways: list of {"pts": [(lat,lon),...], "highway": str} (or bare pts list).
    Prefer non-service roads when one is within search_m; else any road.
    Prefer open (not closed) ways over closed rings/loops when one is within search_m.
    Returns [[lon, lat], ...] or None."""
    norm = []
    for w in ways:
        if isinstance(w, dict):
            pts, hw = w.get("pts") or [], w.get("highway") or ""
        else:
            pts, hw = w, ""
        if len(pts) >= 2:
            norm.append({"pts": pts, "highway": hw})
    if not norm:
        return None

    def _snap(subset):
        ways_xy = [[_to_xy(la, lo, lat, lon) for la, lo in w["pts"]] for w in subset]
        best = closest_on_ways((0.0, 0.0), ways_xy)
        if best is None or best[0] > search_m:
            return None
        _, wi, si, t = best
        sub = walk_along_way(ways_xy[wi], si, t, half_m)
        if len(sub) < 2:
            return None
        return [_to_lonlat(x, y, lat, lon) for x, y in sub]

    # Preference order (first subset that is non-empty AND yields a snap wins):
    #   1. non-service AND not closed
    #   2. any not closed
    #   3. non-service (may include closed)
    #   4. all ways
    # → open roads beat closed loops/roundabouts; non-service beats service (as before).
    non_service = [w for w in norm if w["highway"] != "service"]
    open_ways = [w for w in norm if not _is_closed_latlon(w["pts"])]
    open_non_service = [w for w in non_service if not _is_closed_latlon(w["pts"])]
    for subset in (open_non_service, open_ways, non_service, norm):
        if not subset:
            continue
        coords = _snap(subset)
        if coords is not None:
            return coords
    return None


# ───────────── Local Yangon road extract ─────────────
class _LocalRoads:
    """assets/yangon_highways.json + lat/lon grid index (cell -> way indices)"""

    def __init__(self, bbox, ways):
        self.bbox = bbox            # [min_lon, min_lat, max_lon, max_lat]
        self.ways = ways            # [{"pts": [(lat, lon), ...], "highway": str}]
        self.grid = {}
        for wi, w in enumerate(ways):
            for cell in self._cells_for_way(w["pts"]):
                self.grid.setdefault(cell, []).append(wi)

    @staticmethod
    def _cell(lat, lon):
        return (math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))

    @classmethod
    def _cells_for_segment(cls, la1, lo1, la2, lo2):
        """segment ဖြတ်သွားတဲ့ grid cell အားလုံး (exact grid traversal)"""
        iy, ix = cls._cell(la1, lo1)
        ey, ex = cls._cell(la2, lo2)
        cells = {(iy, ix)}
        dy, dx = la2 - la1, lo2 - lo1
        step_y = 1 if dy > 0 else -1
        step_x = 1 if dx > 0 else -1
        inf = float("inf")
        t_dy = abs(CELL_DEG / dy) if dy else inf
        t_dx = abs(CELL_DEG / dx) if dx else inf
        if dy:
            nb = (iy + (1 if dy > 0 else 0)) * CELL_DEG
            t_y = (nb - la1) / dy
        else:
            t_y = inf
        if dx:
            nb = (ix + (1 if dx > 0 else 0)) * CELL_DEG
            t_x = (nb - lo1) / dx
        else:
            t_x = inf
        guard = 0
        while (iy, ix) != (ey, ex) and guard < 100000:
            guard += 1
            if t_x < t_y:
                ix += step_x
                t_x += t_dx
            elif t_y < t_x:
                iy += step_y
                t_y += t_dy
            else:                      # corner ကို အတိအကျဖြတ် → ဘေးနှစ်ဖက် cell ပါ ထည့်
                cells.add((iy + step_y, ix))
                cells.add((iy, ix + step_x))
                ix += step_x
                iy += step_y
                t_x += t_dx
                t_y += t_dy
            cells.add((iy, ix))
        return cells

    @classmethod
    def _cells_for_way(cls, pts):
        cells = set()
        for (la1, lo1), (la2, lo2) in zip(pts, pts[1:]):
            cells |= cls._cells_for_segment(la1, lo1, la2, lo2)
        if len(pts) == 1:
            cells.add(cls._cell(*pts[0]))
        return cells

    def contains(self, lat, lon, margin=LOCAL_BBOX_MARGIN_DEG):
        min_lon, min_lat, max_lon, max_lat = self.bbox
        return (min_lat - margin <= lat <= max_lat + margin
                and min_lon - margin <= lon <= max_lon + margin)

    def nearby_ways(self, lat, lon, radius_m):
        dlat = radius_m / 111320.0
        dlon = radius_m / _m_per_deg_lon(lat)
        iy0, ix0 = self._cell(lat - dlat, lon - dlon)
        iy1, ix1 = self._cell(lat + dlat, lon + dlon)
        idx = set()
        for iy in range(iy0 - 1, iy1 + 2):
            for ix in range(ix0 - 1, ix1 + 2):
                idx.update(self.grid.get((iy, ix), ()))
        return [self.ways[i] for i in idx]


def _load_local():
    global _local, _local_tried
    with _local_lock:
        if _local_tried:
            return _local
        _local_tried = True
        try:
            with open(LOCAL_ASSET, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            ways = []
            for w in data.get("ways", []):
                # file stores [lon, lat] → convert to (lat, lon)
                pts = [(float(c[1]), float(c[0])) for c in (w.get("c") or []) if len(c) >= 2]
                if len(pts) >= 2:
                    ways.append({"pts": pts, "highway": w.get("h") or ""})
            bbox = [float(v) for v in data["bbox"]]
            if ways and len(bbox) == 4:
                _local = _LocalRoads(bbox, ways)
        except Exception:
            _local = None
        return _local


def local_available():
    return _load_local() is not None


def snap_local(lat, lon, half_m=45, search_m=80):
    """Local extract ထဲကနေ snap။ (coords or None, inside_local_bbox: bool) ပြန်ပေး"""
    local = _load_local()
    if local is None:
        return None, False
    inside = local.contains(lat, lon)
    if not inside:
        return None, False
    ways = local.nearby_ways(lat, lon, search_m + half_m)
    return snap_ways(lat, lon, ways, half_m, search_m), True


# ───────────── Overpass (fallback only) ─────────────
def fetch_ways(lat, lon, search_m=80):
    """Overpass ကနေ အနီးနားက highway way တွေ [{"pts": [(lat, lon)...], "highway"}] ပြန်ပေး။ fail ရင် None"""
    query = (f"[out:json][timeout:{TIMEOUT_S}];"
             f"way(around:{search_m},{lat:.6f},{lon:.6f})[\"highway\"~\"{HIGHWAY_RE}\"];"
             "out geom;")
    body = urllib.parse.urlencode({"data": query}).encode()
    now = time.time()
    deadline = now + OVERPASS_BUDGET_S
    for url in OVERPASS_URLS:
        remaining = deadline - time.time()
        if _down_until.get(url, 0) > time.time() or remaining <= 0.5:
            continue
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=min(TIMEOUT_S, remaining)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not isinstance(data, dict) or "elements" not in data or data.get("remark"):
                raise ValueError("Overpass error response")
            ways = []
            for el in data.get("elements", []):
                geom = el.get("geometry") or []
                pts = [(g["lat"], g["lon"]) for g in geom if "lat" in g and "lon" in g]
                if len(pts) >= 2:
                    hw = (el.get("tags") or {}).get("highway", "")
                    ways.append({"pts": pts, "highway": hw})
            return ways
        except Exception:
            _down_until[url] = time.time() + DOWN_COOLDOWN_S
    return None


def snap_to_road(lat, lon, half_m=45, search_m=80, allow_overpass=True):
    """Report pin ကို အနီးဆုံး OSM လမ်းပေါ်တင်ပြီး လမ်းအတိုင်း ~2*half_m LineString [[lon,lat],...]
    Local Yangon extract ကို အရင်သုံး၊ မရမှ Overpass။ နှစ်ခုလုံး မရရင် None
    (caller က stub ကို fallback သုံး)"""
    key = (round(lat, 4), round(lon, 4), round(half_m, 1), round(search_m, 1))
    with _lock:
        hit = _cache.get(key)
        if hit and (hit[1] is None or hit[1] > time.time()):
            return hit[0]

    coords, _inside = snap_local(lat, lon, half_m, search_m)
    if coords is not None:
        with _lock:
            _cache[key] = (coords, None)
        return coords

    if not allow_overpass:
        return None

    ways = fetch_ways(lat, lon, search_m)
    if ways is None:                      # network / Overpass fail → ခဏပဲ မှတ်ထား
        with _lock:
            _cache[key] = (None, time.time() + FAIL_CACHE_S)
        return None
    coords = snap_ways(lat, lon, ways, half_m, search_m)
    with _lock:
        _cache[key] = (coords, None)      # အောင်မြင် / လမ်းမရှိ → အမြဲ cache
    return coords


# ───────────── Track snap (video GPS → roads) ─────────────
TRACK_JUMP_M = 300.0       # same idea as segments.JUMP_M — break polyline
TRACK_GAP_CONNECT_M = 40.0  # unconnected ways: straight join if this close
TRACK_NODE_M = 8.0          # ways share a node / endpoints within this
TRACK_CONT_SLACK_M = 15.0   # stay on previous way if still this close beyond search_m


def is_closed_geojson_line(coords, tol=CLOSED_TOL_DEG):
    """GeoJSON [[lon, lat], ...] — first≈last → closed ring."""
    return (isinstance(coords, list) and len(coords) >= 2
            and abs(coords[0][0] - coords[-1][0]) <= tol
            and abs(coords[0][1] - coords[-1][1]) <= tol)


def _haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


def _closest_on_one_way(lat, lon, way):
    """Project (lat,lon) onto one way. (dist_m, seg_idx, t, proj_lat, proj_lon) or None."""
    pts = way.get("pts") or []
    if len(pts) < 2:
        return None
    ways_xy = [[_to_xy(la, lo, lat, lon) for la, lo in pts]]
    best = closest_on_ways((0.0, 0.0), ways_xy)
    if best is None:
        return None
    d, _wi, si, t = best
    q, _ = project_on_segment((0.0, 0.0), ways_xy[0][si], ways_xy[0][si + 1])
    # re-evaluate exact projection point
    q, t = project_on_segment((0.0, 0.0), ways_xy[0][si], ways_xy[0][si + 1])
    lonlat = _to_lonlat(q[0], q[1], lat, lon)
    return (d, si, t, lonlat[1], lonlat[0])  # dist, si, t, lat, lon


def _prefer_way_subsets(ways):
    """Preference order like snap_ways: open non-service → open → non-service → all."""
    non_service = [w for w in ways if (w.get("highway") or "") != "service"]
    open_ways = [w for w in ways if not _is_closed_latlon(w["pts"])]
    open_non_service = [w for w in non_service if not _is_closed_latlon(w["pts"])]
    out = []
    for subset in (open_non_service, open_ways, non_service, ways):
        if subset and subset not in out:
            out.append(subset)
    return out


def _way_tangent_xy(way, seg_idx, lat0, lon0):
    """Unit tangent (east_m, north_m) of way at seg_idx."""
    pts = way["pts"]
    if len(pts) < 2:
        return (1.0, 0.0)
    i = max(0, min(seg_idx, len(pts) - 2))
    a = _to_xy(pts[i][0], pts[i][1], lat0, lon0)
    b = _to_xy(pts[i + 1][0], pts[i + 1][1], lat0, lon0)
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy) or 1.0
    return (dx / L, dy / L)


def _pick_way_for_point(lat, lon, ways, search_m, prev_way=None, gps_bearing_xy=None):
    """Choose a way + projection for one GPS point.

    Continuity: prefer prev_way if still within search_m + slack.
    Else prefer open non-service (same order as snap_ways). Among candidates
    within 15 m of the nearest hit, prefer the way whose tangent aligns with
    recent GPS motion (helps parallel roads).
    """
    if prev_way is not None:
        hit = _closest_on_one_way(lat, lon, prev_way)
        if hit is not None and hit[0] <= search_m + TRACK_CONT_SLACK_M:
            return prev_way, hit

    if not ways:
        return None, None

    for subset in _prefer_way_subsets(ways):
        cands = []
        for w in subset:
            hit = _closest_on_one_way(lat, lon, w)
            if hit is None or hit[0] > search_m:
                continue
            cands.append((hit[0], w, hit))
        if not cands:
            continue
        cands.sort(key=lambda x: x[0])
        nearest_d = cands[0][0]
        band = [c for c in cands if c[0] <= nearest_d + TRACK_CONT_SLACK_M]
        if gps_bearing_xy is not None and len(band) > 1:
            bx, by = gps_bearing_xy
            bL = math.hypot(bx, by) or 1.0
            bx, by = bx / bL, by / bL

            def score(item):
                _d, w, hit = item
                tx, ty = _way_tangent_xy(w, hit[1], lat, lon)
                align = abs(tx * bx + ty * by)
                return (-align, _d)  # higher |dot| first, then nearer

            band.sort(key=score)
            return band[0][1], band[0][2]
        return cands[0][1], cands[0][2]
    return None, None


def _s_along(pts_xy, cum, seg_idx, t):
    return cum[seg_idx] + t * (cum[seg_idx + 1] - cum[seg_idx])


def _walk_s_range(pts_xy, cum, s0, s1):
    """Walk from arc-length s0 to s1 (either direction). Open chain of xy points."""
    if abs(s1 - s0) < 1e-6:
        return [_point_at(pts_xy, cum, s0)]
    lo, hi = (s0, s1) if s0 <= s1 else (s1, s0)
    out = [_point_at(pts_xy, cum, lo)]
    for j in range(len(pts_xy)):
        if lo + 1e-6 < cum[j] < hi - 1e-6:
            out.append(pts_xy[j])
    out.append(_point_at(pts_xy, cum, hi))
    if s1 < s0:
        out.reverse()
    dedup = [out[0]]
    for q in out[1:]:
        if math.hypot(q[0] - dedup[-1][0], q[1] - dedup[-1][1]) > 0.01:
            dedup.append(q)
    return dedup


def _stitch_same_way(way, hit0, hit1, lat0, lon0):
    """Intermediate road vertices between two projections on the same way.
    hit = (dist, si, t, plat, plon). Returns [[lon,lat], ...] (open)."""
    pts = way["pts"]
    pts_xy = [_to_xy(la, lo, lat0, lon0) for la, lo in pts]
    cum = _cum_lengths(pts_xy)
    total = cum[-1]
    if total <= 0:
        return [[hit0[4], hit0[3]], [hit1[4], hit1[3]]]

    s0 = _s_along(pts_xy, cum, hit0[1], hit0[2])
    s1 = _s_along(pts_xy, cum, hit1[1], hit1[2])
    closed = _is_closed_xy(pts_xy)

    if closed and total > 0:
        # Two arcs on the ring; pick the one matching travel (sign of s1-s0 via shorter
        # unless the longer better matches forward GPS without wrapping full ring).
        direct = s1 - s0
        # unwrap options: direct path, and path the other way
        if direct >= 0:
            len_a = direct
            len_b = total - direct
            # a: s0→s1 forward; b: s0→0/total→s1 the other way
            if len_a <= len_b:
                xy = _walk_s_range(pts_xy, cum, s0, s1)
            else:
                # go s0 → total/0 → s1 without emitting full ring: two walks joined
                xy = _walk_s_range(pts_xy, cum, s0, total)
                xy2 = _walk_s_range(pts_xy, cum, 0.0, s1)
                xy = xy + xy2[1:]
        else:
            len_a = -direct
            len_b = total + direct  # other way
            if len_a <= len_b:
                xy = _walk_s_range(pts_xy, cum, s0, s1)
            else:
                xy = _walk_s_range(pts_xy, cum, s0, 0.0)
                xy2 = _walk_s_range(pts_xy, cum, total, s1)
                xy = xy + xy2[1:]
        # Never keep a full closed ring for one step
        if len(xy) >= 2 and math.hypot(xy[0][0] - xy[-1][0], xy[0][1] - xy[-1][1]) <= CLOSED_TOL_M:
            # drop last point to open it
            xy = xy[:-1] if len(xy) > 2 else xy
    else:
        xy = _walk_s_range(pts_xy, cum, s0, s1)

    if len(xy) < 2:
        return [[hit0[4], hit0[3]], [hit1[4], hit1[3]]]
    return [_to_lonlat(x, y, lat0, lon0) for x, y in xy]


def _endpoints_latlon(way):
    pts = way["pts"]
    return [pts[0], pts[-1]]


def _find_shared_node(way_a, way_b, tol_m=TRACK_NODE_M):
    """If any vertex of A is within tol_m of any vertex of B (check ends + all if short)."""
    pa, pb = way_a["pts"], way_b["pts"]
    # Prefer endpoints first (fast), then sample vertices
    cands_a = [pa[0], pa[-1]]
    cands_b = [pb[0], pb[-1]]
    if len(pa) <= 30:
        cands_a = pa
    if len(pb) <= 30:
        cands_b = pb
    best = None
    for la, loa in cands_a:
        for lb, lob in cands_b:
            d = _haversine_m(la, loa, lb, lob)
            if d <= tol_m and (best is None or d < best[0]):
                best = (d, (la, loa))
    return None if best is None else best[1]


def _stitch_diff_ways(hit0, way0, hit1, way1):
    """Connect two projections on different ways.
    Returns [[lon,lat], ...] or None to signal a hard break (> TRACK_JUMP_M)."""
    lat0, lon0 = hit0[3], hit0[4]
    lat1, lon1 = hit1[3], hit1[4]
    gap = _haversine_m(lat0, lon0, lat1, lon1)
    if gap > TRACK_JUMP_M:
        return None

    node = _find_shared_node(way0, way1, TRACK_NODE_M)
    out = [[lon0, lat0]]
    if node is not None:
        nlat, nlon = node
        # only insert if it sits roughly between the projections
        if (_haversine_m(lat0, lon0, nlat, nlon) > 0.5
                and _haversine_m(nlat, nlon, lat1, lon1) > 0.5):
            out.append([nlon, nlat])
    out.append([lon1, lat1])
    # Dedup
    dedup = [out[0]]
    for q in out[1:]:
        if abs(q[0] - dedup[-1][0]) > 1e-7 or abs(q[1] - dedup[-1][1]) > 1e-7:
            dedup.append(q)
    if gap > TRACK_GAP_CONNECT_M and node is None:
        # Still join with straight segment when both ends are on roads and gap ≤ JUMP
        # (spec: explicit straight join for ≤40 m; for 40–300 keep continuity).
        pass
    return dedup if len(dedup) >= 2 else [[lon0, lat0], [lon1, lat1]]




def snap_track_to_roads(points, search_m=60):
    """Snap a GPS track onto local Yangon roads (offline extract only).

    Parameters
    ----------
    points : list of (lat, lon)
    search_m : max distance from a GPS point to a road

    Returns
    -------
    list of polylines
        Each polyline is [[lon, lat], ...] (GeoJSON order). Multiple polylines
        mean the track was broken (gap > TRACK_JUMP_M / 300 m with no connection).

    If the local extract is missing, or no point could be snapped, returns one
    polyline built from the original points (unchanged lat/lon → lon/lat).
    """
    if not points:
        return []

    def _raw():
        return [[[lon, lat] for lat, lon in points]]

    local = _load_local()
    if local is None:
        return _raw()

    # Snap each point
    snapped = []  # list of (way|None, hit|None, orig_lat, orig_lon)
    prev_way = None
    any_ok = False
    for idx, (lat, lon) in enumerate(points):
        if not local.contains(lat, lon):
            snapped.append((None, None, lat, lon))
            prev_way = None
            continue
        bearing = None
        if idx > 0:
            plat, plon = points[idx - 1]
            bearing = _to_xy(lat, lon, plat, plon)
            if math.hypot(bearing[0], bearing[1]) < 1.0 and idx > 1:
                plat, plon = points[idx - 2]
                bearing = _to_xy(lat, lon, plat, plon)
        elif idx + 1 < len(points):
            # First point: look ahead so parallel-road choice matches travel
            nlat, nlon = points[idx + 1]
            bearing = _to_xy(nlat, nlon, lat, lon)
        if bearing is not None and math.hypot(bearing[0], bearing[1]) < 0.5:
            bearing = None
        ways = local.nearby_ways(lat, lon, search_m + TRACK_CONT_SLACK_M + 20)
        way, hit = _pick_way_for_point(
            lat, lon, ways, search_m, prev_way=prev_way, gps_bearing_xy=bearing)
        if way is None or hit is None:
            snapped.append((None, None, lat, lon))
            prev_way = None
            continue
        snapped.append((way, hit, lat, lon))
        prev_way = way
        any_ok = True

    if not any_ok:
        return _raw()

    # Stitch consecutive successful snaps; unsapped / huge gaps break parts
    parts = []
    cur = []

    def flush():
        nonlocal cur
        if len(cur) >= 2:
            parts.append(cur)
        elif len(cur) == 1 and parts:
            # orphan single point — drop
            pass
        cur = []

    i = 0
    n = len(snapped)
    # Advance to first successful snap to seed
    while i < n and snapped[i][0] is None:
        i += 1
    if i >= n:
        return _raw()

    way0, hit0, _, _ = snapped[i]
    cur = [[hit0[4], hit0[3]]]  # lon, lat
    i += 1

    while i < n:
        way1, hit1, olat, olon = snapped[i]
        if way1 is None or hit1 is None:
            flush()
            # skip ahead to next good point
            i += 1
            while i < n and snapped[i][0] is None:
                i += 1
            if i < n:
                way0, hit0 = snapped[i][0], snapped[i][1]
                cur = [[hit0[4], hit0[3]]]
                i += 1
                continue
            break

        lat0, lon0 = hit0[3], hit0[4]
        if way1 is way0:
            piece = _stitch_same_way(way0, hit0, hit1, lat0, lon0)
            if piece and len(piece) >= 2:
                for c in piece[1:]:
                    cur.append(c)
            else:
                cur.append([hit1[4], hit1[3]])
        else:
            piece = _stitch_diff_ways(hit0, way0, hit1, way1)
            if piece is None:
                flush()
                cur = [[hit1[4], hit1[3]]]
            else:
                for c in piece[1:]:
                    cur.append(c)

        way0, hit0 = way1, hit1
        i += 1

    flush()

    # Clean: drop closed rings that slipped through (open last==first)
    cleaned = []
    for pl in parts:
        if len(pl) < 2:
            continue
        if is_closed_geojson_line(pl) and len(pl) > 2:
            pl = pl[:-1]
        # Dedup consecutive
        dedup = [pl[0]]
        for c in pl[1:]:
            if abs(c[0] - dedup[-1][0]) > 1e-7 or abs(c[1] - dedup[-1][1]) > 1e-7:
                dedup.append(c)
        if len(dedup) >= 2:
            cleaned.append(dedup)

    return cleaned if cleaned else _raw()


def nearest_on_latlon_line(lat, lon, track_latlon):
    """Nearest point on track [(lat, lon), ...] → (lat, lon). If empty, return input."""
    if not track_latlon:
        return lat, lon
    if len(track_latlon) == 1:
        return track_latlon[0][0], track_latlon[0][1]
    pts_xy = [_to_xy(la, lo, lat, lon) for la, lo in track_latlon]
    best = closest_on_ways((0.0, 0.0), [pts_xy])
    if best is None:
        return lat, lon
    _d, _wi, si, _t = best
    q, _t2 = project_on_segment((0.0, 0.0), pts_xy[si], pts_xy[si + 1])
    ll = _to_lonlat(q[0], q[1], lat, lon)  # [lon, lat]
    return ll[1], ll[0]
