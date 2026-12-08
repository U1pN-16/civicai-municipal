import threading
from pathlib import Path

import cv2
from ultralytics import YOLO

BASE = Path(__file__).resolve().parents[1]
WEIGHTS = BASE / "models" / "road_best.pt"

_model = None
_lock = threading.RLock()


def model_available():
    return WEIGHTS.exists()


def _get_model():
    global _model
    with _lock:
        if _model is None:          # တစ်ခါပဲ load
            _model = YOLO(str(WEIGHTS))
        return _model


def clean_name(name):
    # "D40_pothole" -> "pothole"
    if len(name) > 4 and name[0] == "D" and name[1:3].isdigit() and name[3] == "_":
        return name[4:]
    return name


def detect_frame(frame, conf, imgsz=640):
    """BGR numpy frame -> (detections, box ဆွဲထားတဲ့ frame)"""
    model = _get_model()
    with _lock:
        result = model.predict(source=frame, conf=conf, imgsz=imgsz, verbose=False)[0]

    h, w = result.orig_shape
    dets = []
    for b in result.boxes:
        x1, y1, x2, y2 = b.xyxy[0].tolist()
        dets.append({
            "label": clean_name(result.names[int(b.cls[0])]),
            "confidence": round(float(b.conf[0]), 2),
            "area_ratio": ((x2 - x1) * (y2 - y1)) / (w * h),
        })
    return dets, result.plot()


def detect_image(image_path, out_path, conf, imgsz=640):
    frame = cv2.imread(str(image_path))
    if frame is None:
        raise ValueError("Unreadable image")
    dets, plotted = detect_frame(frame, conf, imgsz)
    cv2.imwrite(str(out_path), plotted)
    return dets
