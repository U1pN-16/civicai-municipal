
from pathlib import Path
from ultralytics import YOLO

BASE = Path(__file__).resolve().parents[1]
MODEL_PATHS = {
    "waste": BASE / "models" / "waste_best.pt",
    "drainage": BASE / "models" / "drainage_best.pt",
}

def predict_image(image_path, task):
    model_path = MODEL_PATHS[task]
    if not model_path.exists():
        return {
            "status": "model_missing",
            "message": f"Trained {task} model not found. Train it using the scripts in the project.",
            "detections": [],
            "count": 0
        }
    model = YOLO(str(model_path))
    prediction = model.predict(source=str(image_path), conf=0.25, imgsz=640, verbose=False)[0]
    names = prediction.names
    detections = []
    if prediction.boxes is not None:
        for box in prediction.boxes:
            cls_id = int(box.cls.item())
            detections.append({
                "label": names.get(cls_id, str(cls_id)),
                "confidence": round(float(box.conf.item()) * 100, 1),
                "box": [round(float(x), 1) for x in box.xyxy[0].tolist()]
            })
    rendered = prediction.plot()
    output = Path(image_path).with_name(Path(image_path).stem + "_result.jpg")
    from PIL import Image
    Image.fromarray(rendered[..., ::-1]).save(output)
    return {
        "status": "success",
        "message": "Analysis completed. Review the detections before taking municipal action.",
        "detections": detections,
        "count": len(detections),
        "result_image": "/static/uploads/" + output.name
    }
