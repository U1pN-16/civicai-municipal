import uuid
from pathlib import Path

from flask import current_app, flash, render_template, request, url_for

from . import road_bp
from .detector import detect_image, model_available
from .severity import severity, worst

ALLOWED = {"jpg", "jpeg", "png", "webp"}


@road_bp.route("/", methods=["GET", "POST"])
def index():
    result = None
    if request.method == "POST":
        f = request.files.get("image")
        name = f.filename if f and f.filename else ""
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        try:
            conf = min(max(float(request.form.get("conf", 0.25)), 0.05), 0.9)
        except ValueError:
            conf = 0.25

        if not name:
            flash("Please choose an image.")
        elif ext not in ALLOWED:
            flash("Only JPG, JPEG, PNG and WEBP images are supported.")
        elif not model_available():
            result = {"status": "model_missing", "count": 0, "detections": [],
                      "message": "Road damage model not found. Place road_best.pt in the models folder."}
        else:
            out_dir = Path(current_app.static_folder) / "uploads" / "road"
            out_dir.mkdir(parents=True, exist_ok=True)

            uid = uuid.uuid4().hex          # မြန်မာနာမည်ပါတဲ့ file အတွက် uuid ပဲသုံး
            src = out_dir / f"{uid}.{ext}"
            dst = out_dir / f"{uid}_result.jpg"
            f.save(src)

            try:
                dets = detect_image(src, dst, conf=conf)
            except Exception:
                current_app.logger.exception("road detection failed")
                result = {"status": "error", "count": 0, "detections": [],
                          "message": "Analysis failed. Please try another image."}
            else:
                for d in dets:
                    d["severity"] = severity(d["label"], d["confidence"], d["area_ratio"])
                    d["confidence_pct"] = round(d["confidence"] * 100, 1)
                result = {
                    "status": "success",
                    "message": "Analysis completed. Review the detections before taking municipal action.",
                    "detections": dets,
                    "count": len(dets),
                    "overall": worst([d["severity"] for d in dets]),
                    "image_url": url_for("static", filename=f"uploads/road/{src.name}"),
                    "result_image": url_for("static", filename=f"uploads/road/{dst.name}"),
                }

    return render_template("road_damage/index.html",
                           title="AI Road Damage Detection", result=result)