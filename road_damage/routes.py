import csv
import hmac
import json
import io
import uuid
import xml.etree.ElementTree as ET

from flask import (abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_from_directory, session,
                   url_for)

from auth import get_current_user, login_required, role_required

from . import config, db, osm_snap, processing, road_bp, segments
from .detector import detect_image, model_available
from .severity import severity, worst

admin_required = role_required("admin")

PUBLIC_STATUS = {
    "processing": "Processing",
    "new": "Pending review",
    "verified": "Verified",
    "rejected": "Closed",
    "failed": "Could not be processed",
}
SEV_TO_LEVEL = {"high": "severe", "medium": "moderate", "low": "minor"}
TABS = ("new", "verified", "rejected", "processing", "failed", "all")


# ── CSRF: road module ရဲ့ POST အားလုံးကို စစ် ─────────────
@road_bp.before_request
def _csrf_check():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "").encode()
        real = session.get("csrf", "").encode()
        if not sent or not hmac.compare_digest(sent, real):
            abort(400)


# ── helpers ──────────────────────────────────────────────
def _ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _float(value, lo, hi):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if lo <= x <= hi else None       # nan / inf ကို ဒီမှာ ပယ်


def _read_track(storage):
    """GPX သို့မဟုတ် CSV(lat,lon) ကို [(lat, lon), ...] အဖြစ် ဖတ်"""
    limit = config.TRACK_MAX_MB * 1024 * 1024
    raw = storage.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("GPS file is too large.")

    pts = []
    try:
        if _ext(storage.filename) == "gpx":
            up = raw.upper()
            if b"<!DOCTYPE" in up or b"<!ENTITY" in up:
                raise ValueError("Unsupported GPX file.")
            root = ET.fromstring(raw)
            for el in root.iter():
                if isinstance(el.tag, str) and el.tag.endswith("trkpt"):
                    pts.append((float(el.attrib["lat"]), float(el.attrib["lon"])))
        else:
            text = raw.decode("utf-8-sig", errors="replace")
            for row in csv.DictReader(io.StringIO(text)):
                r = {(k or "").strip().lower(): v for k, v in row.items()}
                pts.append((float(r["lat"]), float(r["lon"])))
    except (ET.ParseError, KeyError, ValueError, TypeError):
        raise ValueError("Could not read the GPS file. Use GPX, or CSV with header lat,lon.")

    clean = [(la, lo) for la, lo in pts if -90 <= la <= 90 and -180 <= lo <= 180]
    if len(clean) < 2:
        raise ValueError("The GPS file needs at least 2 valid points.")
    return clean[:20000]


def _back():
    return redirect(url_for("road.index"))


# ══════════════ USER SIDE ══════════════
@road_bp.route("/")
@login_required
def index():
    user = get_current_user()
    # Admins review reports; citizen submit form is for public users only.
    if user.get("role") == "admin":
        return redirect(url_for("road.admin_index"))
    mine = db.user_reports(user["id"])
    for r in mine:
        r["public_status"] = PUBLIC_STATUS.get(r["status"], "Pending review")
    return render_template("road_damage/index.html", title="Report Road Damage",
                           reports=mine, model_ok=model_available())


@road_bp.route("/submit", methods=["POST"])
@login_required
def submit():
    user = get_current_user()
    if user.get("role") == "admin":
        flash("Admins review reports and do not submit citizen reports.")
        return redirect(url_for("road.admin_index"))
    mode = (request.form.get("capture_mode") or "").strip()
    allowed_modes = {"take_photo", "gallery_photo", "record_video"}
    if mode not in allowed_modes:
        flash("Please choose how you want to report (photo or video).")
        return _back()

    media = request.files.get("media")
    name = media.filename if media and media.filename else ""
    ext = _ext(name)

    if ext in config.IMAGE_EXT:
        kind, limit_mb = "image", config.IMAGE_MAX_MB
    elif ext in config.VIDEO_EXT:
        kind, limit_mb = "video", config.VIDEO_MAX_MB
    else:
        flash("Please choose a JPG, PNG or WEBP photo, or record an in-app video.")
        return _back()

    # Photos: in-app capture or gallery + map. Videos: in-app record + GPS track only.
    if mode in ("take_photo", "gallery_photo") and kind != "image":
        flash("This option only accepts a photo. For video, use Record video here.")
        return _back()
    if mode == "record_video" and kind != "video":
        flash("Record video here only accepts a video recorded in the app.")
        return _back()

    if not model_available():
        flash("The AI model is not installed on this server yet.")
        return _back()

    lat = _float(request.form.get("lat"), -90, 90)
    lon = _float(request.form.get("lon"), -180, 180)
    points = None
    track = request.files.get("track")

    if kind == "video":
        # Gallery / pin-only video is not allowed — need a real track for the route.
        if not track or not track.filename:
            flash("Video reports need a GPS track from in-app recording.")
            return _back()
        if _ext(track.filename) not in config.TRACK_EXT:
            flash("The GPS track must be a .gpx or .csv file.")
            return _back()
        try:
            points = _read_track(track)
        except ValueError as e:
            flash(str(e))
            return _back()
        lat, lon = points[0]
    else:
        # Ignore any accidental track on photo uploads.
        if lat is None or lon is None:
            if mode == "gallery_photo":
                flash("Please mark the location on the map.")
            else:
                flash("Photo location is missing. Take the photo again with location on.")
            return _back()

    if lat is None or lon is None:
        flash("Location is required.")
        return _back()

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}.{ext}"          # မူရင်းနာမည်ကို မသုံး
    src = config.UPLOAD_DIR / stored
    media.save(src)
    if src.stat().st_size > limit_mb * 1024 * 1024:
        src.unlink(missing_ok=True)
        flash(f"The file is too large (maximum {limit_mb} MB).")
        return _back()

    rid = db.create_report(user["id"], user["username"], kind, stored, lat, lon, "processing")

    if kind == "image":
        result_name = f"{src.stem}_result.jpg"
        try:
            dets = detect_image(src, config.UPLOAD_DIR / result_name,
                                config.CONF_IMAGE, config.IMGSZ)
        except Exception:  # noqa: BLE001
            current_app.logger.exception("road detection failed")
            db.finish_report(rid, "failed", error="Analysis failed")
            src.unlink(missing_ok=True)
            flash("We could not analyse this photo. Please try another one.")
            return _back()
        rows = [(d["label"], d["confidence"],
                 severity(d["label"], d["confidence"], d["area_ratio"]), lat, lon)
                for d in dets]
        db.add_detections(rid, rows)
        db.finish_report(rid, "new", severity=worst([r[2] for r in rows]),
                         det_count=len(rows), result_name=result_name)
    else:
        db.add_track(rid, points)
        processing.start_video_job(rid, src, points)

    flash(f"Report #{rid} received. Thank you, an officer will review it.")
    return _back()


@road_bp.route("/map")
@login_required
def public_map():
    return render_template("road_damage/map.html", title="Road Condition Map")


@road_bp.route("/api/map")
@login_required
def api_map():
    """Admin အတည်ပြုပြီးသား report တွေကိုပဲ ပေး။ ပုံ၊ user နာမည် မပါ။

    Video tracks are snapped to local OSM roads before colouring. Overlapping
    damage lines are merged (worst level + report_count). Officer-good green is
    trimmed where verified minor/moderate/severe damage overlaps — DB rows stay.
    """
    reps, tracks, dets = db.verified_data()
    tracks_by, dets_by = {}, {}
    for t in tracks:
        tracks_by.setdefault(t["report_id"], []).append((t["lat"], t["lon"]))
    for d in dets:
        dets_by.setdefault(d["report_id"], []).append(d)

    damage = []
    for r in reps:
        pts = tracks_by.get(r["id"], [])
        ds = dets_by.get(r["id"], [])
        part = []
        if len(pts) > 1:
            part = _video_map_features(pts, ds)
        if not part:
            feat = segments.road_segment_feature(
                r["lat"], r["lon"],
                SEV_TO_LEVEL.get(r["severity"], "none"), len(ds))
            part = [feat]
        for f in part:
            f.setdefault("properties", {})["report_id"] = r["id"]
        damage.extend(part)

    damage = segments.merge_damage_features(damage)
    # Officer-marked good roads first; trim green where verified damage overlaps.
    good = segments.trim_good_by_damage(good_road_features(), damage)
    feats = good + damage

    resp = jsonify({"type": "FeatureCollection", "features": feats})
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _video_map_features(pts, ds):
    """Snap video GPS track to roads, project detections, then colour segments.
    Falls back to the raw track if snapping yields nothing usable."""
    try:
        polylines = osm_snap.snap_track_to_roads(pts)
    except Exception:  # noqa: BLE001
        current_app.logger.exception("video track snap failed")
        polylines = None

    usable = []
    if polylines:
        for pl in polylines:
            if isinstance(pl, list) and len(pl) >= 2:
                usable.append(pl)

    if not usable:
        return segments.report_features(pts, ds)

    # Keep broken snap parts separate. Joining them would draw a straight line
    # across a gap when the gap is under JUMP_M (300 m).
    feats = []
    for pl in usable:
        track_ll = [(c[1], c[0]) for c in pl]
        if len(track_ll) < 2:
            continue
        proj = segments.project_dets_onto_track(ds, track_ll)
        feats.extend(segments.report_features(track_ll, proj))
    if not feats:
        return segments.report_features(pts, ds)
    return feats


def good_road_features():
    """good_roads table → GeoJSON LineString features (properties.level = "good").

    Stored closed rings (old oval snaps) are displayed as an open local snap from
    the saved lat/lon when possible. DB coords_json is not rewritten.
    """
    feats = []
    for g in db.list_good_roads():
        try:
            coords = json.loads(g["coords_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(coords, list) or len(coords) < 2:
            continue
        if osm_snap.is_closed_geojson_line(coords):
            try:
                snapped = osm_snap.snap_to_road(
                    g["lat"], g["lon"], half_m=45, allow_overpass=False)
            except Exception:  # noqa: BLE001
                current_app.logger.exception("good road closed-ring resnap failed")
                snapped = None
            if (snapped and len(snapped) >= 2
                    and not osm_snap.is_closed_geojson_line(snapped)):
                coords = snapped
        feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {"level": "good", "good_id": g["id"], "count": 0},
        })
    return feats


# ══════════════ ADMIN SIDE (/road/admin/...) ══════════════
@road_bp.route("/admin/")
@admin_required
def admin_index():
    status = request.args.get("status", "new")
    if status not in TABS:
        status = "new"
    reports = db.list_reports(None if status == "all" else status)
    return render_template("road_damage/admin_list.html", title="Road Reports",
                           reports=reports, status=status, tabs=TABS,
                           counts=db.status_counts())


@road_bp.route("/admin/report/<int:report_id>")
@admin_required
def admin_report(report_id):
    r = db.get_report(report_id)
    if not r:
        abort(404)
    track = [[p["lat"], p["lon"]] for p in db.report_track(report_id)]
    return render_template("road_damage/admin_detail.html", title=f"Report #{r['id']}",
                           r=r, dets=db.report_detections(report_id), track=track)


@road_bp.route("/admin/report/<int:report_id>/review", methods=["POST"])
@admin_required
def admin_review(report_id):
    action = request.form.get("action")
    if action not in ("verify", "reject"):
        abort(400)
    r = db.get_report(report_id)
    if not r:
        abort(404)
    if r["status"] not in ("new", "verified", "rejected"):
        flash("This report cannot be reviewed yet.")
        return redirect(url_for("road.admin_report", report_id=report_id))
    db.review_report(report_id, "verified" if action == "verify" else "rejected",
                     get_current_user()["username"])
    flash(f"Report #{report_id} {'verified' if action == 'verify' else 'rejected'}.")
    return redirect(url_for("road.admin_index"))


@road_bp.route("/admin/map")
@admin_required
def admin_map():
    return render_template("road_damage/admin_map.html", title="Reports Map")


@road_bp.route("/admin/api/summary")
@admin_required
def admin_summary():
    resp = jsonify(db.status_counts())
    resp.headers["Cache-Control"] = "no-store"
    return resp


@road_bp.route("/admin/api/reports")
@admin_required
def admin_reports_api():
    rows = db.list_reports(None, limit=1000)
    resp = jsonify([{
        "id": r["id"], "lat": r["lat"], "lon": r["lon"], "type": r["media_type"],
        "status": r["status"], "severity": r["severity"], "count": r["det_count"],
    } for r in rows if r["status"] != "failed"])
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ── Admin: mark good roads (green on public map) ─────────
@road_bp.route("/admin/api/good-roads")
@admin_required
def admin_good_roads():
    resp = jsonify({"type": "FeatureCollection", "features": good_road_features()})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@road_bp.route("/admin/api/good-roads", methods=["POST"])
@admin_required
def admin_good_road_add():
    lat = _float(request.form.get("lat"), -90, 90)
    lon = _float(request.form.get("lon"), -180, 180)
    if lat is None or lon is None:
        return jsonify({"ok": False, "error": "Invalid location."}), 400

    # Local Yangon extract only: an admin click should not wait on Overpass.
    try:
        coords = osm_snap.snap_to_road(lat, lon, half_m=45, allow_overpass=False)
    except Exception:  # noqa: BLE001
        current_app.logger.exception("good road snap failed")
        coords = None
    if not coords or len(coords) < 2:
        return jsonify({"ok": False,
                        "error": "No road found nearby. Click closer to a road."}), 422

    for f in good_road_features():
        if f["geometry"]["coordinates"] == coords:
            return jsonify({"ok": True, "duplicate": True, "feature": f})

    gid = db.add_good_road(lat, lon, coords, get_current_user()["username"])
    feat = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coords},
        "properties": {"level": "good", "good_id": gid, "count": 0},
    }
    return jsonify({"ok": True, "feature": feat})


@road_bp.route("/admin/api/good-roads/<int:good_id>/delete", methods=["POST"])
@admin_required
def admin_good_road_delete(good_id):
    if not db.get_good_road(good_id):
        return jsonify({"ok": False, "error": "This good road was already removed."}), 404
    db.delete_good_road(good_id)
    return jsonify({"ok": True, "good_id": good_id})


@road_bp.route("/admin/media/<name>")
@admin_required
def admin_media(name):
    return send_from_directory(config.UPLOAD_DIR, name)
