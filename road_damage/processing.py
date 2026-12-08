import logging
import threading
from pathlib import Path

import cv2

from . import config, db
from .detector import detect_frame
from .geo import haversine_m
from .severity import severity, worst

log = logging.getLogger(__name__)


def start_video_job(report_id, video_path, points):
    t = threading.Thread(target=_run, args=(report_id, video_path, points), daemon=True)
    t.start()


def _run(report_id, video_path, points):
    try:
        _process(report_id, Path(video_path), points)
    except Exception as e:  # noqa: BLE001
        log.exception("video analysis failed for report %s", report_id)
        db.finish_report(report_id, "failed", error=f"{type(e).__name__}: {e}"[:300])


def _process(report_id, video_path, points):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError("Cannot open video")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    step = max(1, int(round(fps / config.VIDEO_SAMPLES_PER_SEC)))

    seen, rows = [], []                 # seen: (label, lat, lon) dedupe အတွက်
    best_score, best_frame = 0.0, None
    frame_no = samples = 0

    while samples < config.VIDEO_MAX_SAMPLES:
        if frame_no % step:             # မစစ်တဲ့ frame ကို decode မလုပ်ဘဲ ကျော်
            if not cap.grab():
                break
            frame_no += 1
            continue
        ok, frame = cap.read()
        if not ok:
            break
        pos = frame_no
        frame_no += 1
        samples += 1

        progress = pos / total if total > 0 else 0.0
        lat, lon = points[min(int(progress * len(points)), len(points) - 1)]

        dets, plotted = detect_frame(frame, config.CONF_VIDEO, config.IMGSZ)
        score = 0.0
        for d in dets:
            score += d["confidence"]
            dup = any(l == d["label"] and haversine_m(lat, lon, la, lo) < config.DEDUPE_M
                      for l, la, lo in seen)
            if dup:
                continue
            seen.append((d["label"], lat, lon))
            sev = severity(d["label"], d["confidence"], d["area_ratio"])
            rows.append((d["label"], d["confidence"], sev, lat, lon))
        if score > best_score:
            best_score, best_frame = score, plotted
    cap.release()

    result_name = None
    if best_frame is not None:
        result_name = f"{video_path.stem}_best.jpg"
        cv2.imwrite(str(config.UPLOAD_DIR / result_name), best_frame)

    db.add_detections(report_id, rows)
    db.finish_report(report_id, "new", severity=worst([r[2] for r in rows]),
                     det_count=len(rows), result_name=result_name)
