
import os
from auth import init_auth
from pathlib import Path
from auth import init_auth, get_secret_key
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from werkzeug.utils import secure_filename
from modules.inference import predict_image
from modules.business_assistant import answer_question
import uuid
from road_damage import road_bp

BASE = Path(__file__).resolve().parent
UPLOAD_DIR = BASE / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = get_secret_key()
init_auth(app)
app.config["MAX_CONTENT_LENGTH"] = 110 * 1024 * 1024
ALLOWED = {"jpg", "jpeg", "png", "webp"}
app.register_blueprint(road_bp, url_prefix="/road")

@app.route("/")
def dashboard():
    return render_template("index.html")

@app.route("/waste", methods=["GET", "POST"])
def waste():
    result = None
    if request.method == "POST":
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Please choose an image.")
        elif f.filename.rsplit(".", 1)[-1].lower() not in ALLOWED:
            flash("Only JPG, JPEG, PNG and WEBP images are supported.")
        else:
            name = secure_filename(f"{uuid.uuid4().hex}_{f.filename}")
            path = UPLOAD_DIR / name
            f.save(path)
            result = predict_image(path, "waste")
            result["image_url"] = url_for("static", filename=f"uploads/{name}")
    return render_template("module.html", title="AI Waste Classification",
                           subtitle="Identify waste types to support municipal collection and recycling.",
                           endpoint="waste", result=result)

@app.route("/drainage", methods=["GET", "POST"])
def drainage():
    result = None
    if request.method == "POST":
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Please choose an image.")
        elif f.filename.rsplit(".", 1)[-1].lower() not in ALLOWED:
            flash("Only JPG, JPEG, PNG and WEBP images are supported.")
        else:
            name = secure_filename(f"{uuid.uuid4().hex}_{f.filename}")
            path = UPLOAD_DIR / name
            f.save(path)
            result = predict_image(path, "drainage")
            result["image_url"] = url_for("static", filename=f"uploads/{name}")
    return render_template("module.html", title="AI Road & Drainage Detection",
                           subtitle="Detect road damage and drainage issues from field images.",
                           endpoint="drainage", result=result)

@app.route("/business", methods=["GET", "POST"])
def business():
    answer = None
    question = ""
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        if question:
            answer = answer_question(question)
    return render_template("business.html", answer=answer, question=question)

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "Municipal E-government AI"})

if __name__ == "__main__":
    from modules.business_assistant import warmup
    warmup()
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=False)
