"""Roboflow first-stage waste verification followed by two YOLO segmentation models."""
from pathlib import Path
import os
import requests
import cv2
import numpy as np

_MODEL_CACHE = {}


def _roboflow_verify(image_path):
    """Fail closed: run the Roboflow Serverless model before either YOLO model."""
    api_key = os.getenv("ROBOFLOW_API_KEY", "").strip()
    model_id = os.getenv("ROBOFLOW_MODEL_ID", "tula/2").strip()
    threshold = float(os.getenv("ROBOFLOW_CONFIDENCE", "0.35"))
    accepted = {
        item.strip().lower()
        for item in os.getenv(
            "ROBOFLOW_ACCEPT_CLASSES",
            "waste,garbage,rubbish,trash,litter,garbage_bin,waste_bin,waste_pile,overflow"
        ).split(",") if item.strip()
    }

    if not api_key or not model_id:
        return {
            "passed": False,
            "status": "verification_not_configured",
            "message": "Roboflow Serverless is not configured. Set ROBOFLOW_API_KEY and ROBOFLOW_MODEL_ID in .env.",
            "predictions": [],
        }

    try:
        # Use Roboflow's official Inference SDK and send the API key in the
        # Authorization header (rather than exposing it in the request URL).
        from inference_sdk import InferenceHTTPClient, InferenceConfiguration

        client = InferenceHTTPClient(
            api_url="https://serverless.roboflow.com",
            api_key=api_key,
        ).configure(InferenceConfiguration(api_key_transport="header"))

        result = client.infer(str(image_path), model_id=model_id)
        predictions = result.get("predictions", []) if isinstance(result, dict) else []
        if not isinstance(predictions, list):
            raise ValueError("Roboflow response did not contain a predictions list.")

        valid = []
        for prediction in predictions:
            if not isinstance(prediction, dict):
                continue
            class_name = str(prediction.get("class", prediction.get("class_name", ""))).strip()
            confidence = float(prediction.get("confidence", 0) or 0)
            if class_name.lower() in accepted and confidence >= threshold:
                valid.append({"class": class_name, "confidence": round(confidence * 100, 2)})

        return {
            "passed": bool(valid),
            "status": "waste_confirmed" if valid else "not_waste",
            "message": "Waste detected by Roboflow Serverless." if valid else "Roboflow did not detect an accepted waste class. Segmentation was skipped.",
            "predictions": valid,
        }
    except Exception as exc:
        # An API/network/authentication error is NOT a negative prediction.
        # Fail closed so neither segmentation model runs on an unverified image.
        return {
            "passed": False,
            "status": "verification_error",
            "message": f"Roboflow Serverless verification failed; segmentation was skipped. ({type(exc).__name__}: {exc})",
            "predictions": [],
        }


def _load_model(path):
    from ultralytics import YOLO
    key = str(Path(path).resolve())
    if key not in _MODEL_CACHE:
        if not Path(key).is_file():
            raise FileNotFoundError(f"Segmentation weights not found: {key}")
        _MODEL_CACHE[key] = YOLO(key)
    return _MODEL_CACHE[key]


def _segment_model(model_path, image_path, height, width):
    model = _load_model(model_path)
    results = model.predict(
        source=str(image_path), imgsz=960,
        conf=float(os.getenv("SEGMENTATION_CONFIDENCE", "0.15")),
        iou=0.65, retina_masks=True, verbose=False,
    )
    mask_union = np.zeros((height, width), dtype=bool)
    count = 0
    scores = []
    if results and results[0].masks is not None and results[0].boxes is not None:
        masks = results[0].masks.data.cpu().numpy()
        confs = results[0].boxes.conf.cpu().numpy()
        for mask, score in zip(masks, confs):
            if float(score) < float(os.getenv("SEGMENTATION_CONFIDENCE", "0.15")):
                continue
            if mask.shape != (height, width):
                mask = cv2.resize(mask.astype(np.float32), (width, height), interpolation=cv2.INTER_NEAREST)
            binary = mask > 0.5
            if np.any(binary):
                mask_union |= binary
                count += 1
                scores.append(float(score))
    return mask_union, count, scores


def analyze_waste(image_path, output_path, bin_model_path=None, pile_model_path=None):
    """Verify with Roboflow, then segment with independent bin and pile models."""
    image_path, output_path = Path(image_path), Path(output_path)
    gate = _roboflow_verify(image_path)
    if not gate["passed"]:
        return {
            "available": False,
            "rejected": gate["status"] == "not_waste",
            "verification_status": gate["status"],
            "verification_message": gate["message"],
            "roboflow_predictions": gate["predictions"],
            "message": gate["message"],
        }

    image = cv2.imread(str(image_path))
    if image is None:
        return {"available": False, "message": "Unable to read uploaded image."}
    height, width = image.shape[:2]
    total_pixels = height * width
    if not total_pixels:
        return {"available": False, "message": "Invalid image dimensions."}

    try:
        bin_mask, bin_count, bin_scores = _segment_model(
            bin_model_path, image_path, height, width
        )
        pile_mask, pile_count, pile_scores = _segment_model(
            pile_model_path, image_path, height, width
        )
        combined = bin_mask | pile_mask
        bin_pixels = int(np.count_nonzero(bin_mask))
        pile_pixels = int(np.count_nonzero(pile_mask))
        combined_pixels = int(np.count_nonzero(combined))
        bin_area = bin_pixels / total_pixels * 100
        pile_area = pile_pixels / total_pixels * 100
        combined_area = combined_pixels / total_pixels * 100

        overlay = image.copy()
        overlay[combined] = (70, 210, 135)
        visual = cv2.addWeighted(image, 0.62, overlay, 0.38, 0)
        contours, _ = cv2.findContours(combined.astype(np.uint8) * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(visual, contours, -1, (20, 120, 65), 2)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(output_path), visual):
            raise IOError("Could not save segmentation visualization.")

        if combined_area >= 25:
            priority = "High"
        elif combined_area >= 8:
            priority = "Medium"
        elif combined_area > 0:
            priority = "Low"
        else:
            priority = "Review"

        return {
            "available": True,
            "verification_status": gate["status"],
            "verification_message": gate["message"],
            "roboflow_predictions": gate["predictions"],
            "area_percent": round(combined_area, 2),
            "waste_bin_area_percent": round(bin_area, 2),
            "waste_pile_area_percent": round(pile_area, 2),
            "mask_pixels": combined_pixels,
            "image_pixels": total_pixels,
            "bin_mask_pixels": bin_pixels,
            "pile_mask_pixels": pile_pixels,
            "detection_counts": {"Waste_Bin": bin_count, "Waste_Pile": pile_count},
            "confidence": round(float(np.mean(bin_scores + pile_scores) * 100), 2) if bin_scores + pile_scores else 0,
            "priority": priority,
            "annotated": output_path.name,
            "message": "Roboflow verified waste; both segmentation models completed.",
        }
    except Exception as exc:
        return {
            "available": False,
            "verification_status": "segmentation_error",
            "verification_message": gate["message"],
            "message": f"Segmentation failed after Roboflow verification: {exc}",
        }
