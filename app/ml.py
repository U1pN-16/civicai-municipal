from pathlib import Path

import cv2
import numpy as np

_model = None
_model_path = None


def analyze_image(image_path, model_path, output_path):
    """
    Analyze waste segmentation using YOLO.

    Classes:
        0: Waste_Bin
        1: Waste_Pile

    Calculate combined segmentation coverage using binary masks.

    Return:
        status
        coverage
        confidence
        annotated
        priority
    """

    global _model, _model_path

    try:

        from ultralytics import YOLO

        # ==========================================
        # 1. VALIDATE FILE PATHS
        # ==========================================

        image_path = Path(image_path)
        model_path = Path(model_path)
        output_path = Path(output_path)

        if not model_path.is_file():
            return {
                "status": "Model weights not found",
                "coverage": 0.0,
                "confidence": 0.0,
                "annotated": None,
                "priority": "Pending"
            }

        if not image_path.is_file():
            return {
                "status": "Input image not found",
                "coverage": 0.0,
                "confidence": 0.0,
                "annotated": None,
                "priority": "Pending"
            }

        # ==========================================
        # 2. LOAD AND CACHE YOLO MODEL
        # ==========================================

        current_model_path = str(model_path.resolve())

        if _model is None or _model_path != current_model_path:

            _model = YOLO(current_model_path)
            _model_path = current_model_path

        # ==========================================
        # 3. READ INPUT IMAGE
        # ==========================================

        image = cv2.imread(str(image_path))

        if image is None:
            raise ValueError(
                "Unable to read uploaded image"
            )

        h, w = image.shape[:2]

        total_image_pixels = h * w

        if total_image_pixels == 0:
            raise ValueError("Invalid image dimensions")

        # ==========================================
        # 4. YOLO SEGMENTATION PREDICTION
        # ==========================================

        results = _model.predict(
            source=str(image_path),
            imgsz=960,
            conf=0.001,
            iou=0.9,
            retina_masks=True,
            verbose=False
        )

        if not results:
            raise ValueError("YOLO returned no prediction results")

        result = results[0]

        # ==========================================
        # 5. INITIALIZE CLASS MASKS
        # ==========================================

        class_masks = {
            "Waste_Bin": np.zeros(
                (h, w), dtype=bool
            ),

            "Waste_Pile": np.zeros(
                (h, w), dtype=bool
            )
        }

        confidences = []
        detections = []

        detection_counts = {
            "Waste_Bin": 0,
            "Waste_Pile": 0
        }

        # ==========================================
        # 6. PROCESS SEGMENTATION MASKS
        # ==========================================

        if result.masks is not None and result.boxes is not None:

            masks = result.masks.data.cpu().numpy()

            class_ids = (
                result.boxes.cls.cpu().numpy().astype(int)
            )

            scores = result.boxes.conf.cpu().numpy()

            for mask, class_id, score in zip(
                masks,
                class_ids,
                scores
            ):

                # Get predicted class name
                class_name = _model.names.get(
                    int(class_id),
                    "Unknown"
                ) if isinstance(_model.names, dict) else _model.names[int(class_id)]

                # Only process supported classes
                if class_name not in class_masks:
                    continue

                # Resize mask to original image dimensions
                if mask.shape != (h, w):

                    mask = cv2.resize(
                        mask.astype(np.float32),
                        (w, h),
                        interpolation=cv2.INTER_NEAREST
                    )

                # Convert to binary mask
                binary_mask = mask > 0.5

                # Combine masks belonging to the same class
                class_masks[class_name] |= binary_mask

                confidences.append(float(score))
                detections.append({
                    "class": class_name,
                    "confidence": round(float(score) * 100.0, 2),
                    "mask_pixels": int(np.count_nonzero(binary_mask)),
                })

                detection_counts[class_name] += 1

        # ==========================================
        # 7. COMBINE WASTE MASKS
        # ==========================================

        total_waste_mask = (
            class_masks["Waste_Bin"] |
            class_masks["Waste_Pile"]
        )

        # Calculate union area without double-counting
        total_waste_pixels = int(
            np.count_nonzero(total_waste_mask)
        )

        # ==========================================
        # 8. CALCULATE SEGMENTATION COVERAGE
        # ==========================================

        coverage = (
            total_waste_pixels /
            total_image_pixels
        ) * 100.0

        # Average detection confidence
        confidence = (
            float(np.mean(confidences) * 100)
            if confidences
            else 0.0
        )

        # ==========================================
        # 9. CREATE GREEN MASK VISUALIZATION
        # ==========================================

        visual = image.copy()

        # Green segmentation overlay (BGR)
        overlay = image.copy()

        overlay[total_waste_mask] = (70, 210, 135)

        visual = cv2.addWeighted(
            image,
            0.62,
            overlay,
            0.38,
            0
        )

        # ==========================================
        # 10. DRAW SEGMENTATION BOUNDARIES
        # ==========================================

        union = (
            total_waste_mask.astype(np.uint8) * 255
        )

        contours, _ = cv2.findContours(
            union,
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE
        )

        cv2.drawContours(
            visual,
            contours,
            -1,
            (20, 120, 65),
            2
        )

        # ==========================================
        # 11. SAVE ANNOTATED IMAGE
        # ==========================================

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        saved = cv2.imwrite(
            str(output_path),
            visual
        )

        if not saved:
            raise IOError(
                "Unable to save annotated image"
            )

        # ==========================================
        # 12. DETERMINE CLEANING PRIORITY
        # ==========================================

        if coverage >= 20:
            priority = "High"

        elif coverage >= 5:
            priority = "Medium"

        elif coverage > 0:
            priority = "Low"

        else:
            priority = "Review"

        # ==========================================
        # 13. DETERMINE ANALYSIS STATUS
        # ==========================================

        status = (
            "Completed"
            if confidences
            else "No waste region segmented"
        )

        # ==========================================
        # 14. RETURN ANALYSIS RESULT
        # ==========================================

        return {
            "status": status,

            "coverage": round(coverage, 2),
            "area_percent": round(coverage, 2),
            "mask_pixels": total_waste_pixels,
            "image_pixels": total_image_pixels,
            "detections": detections,
            "detection_counts": detection_counts,

            "confidence": round(
                confidence, 2
            ),

            "annotated": output_path.name,

            "priority": priority
        }

    except Exception as exc:

        print(
            f"[WASTE SEGMENTATION ERROR] {exc}"
        )

        return {
            "status": f"Inference error: {exc}",
            "coverage": 0.0,
            "confidence": 0.0,
            "annotated": None,
            "priority": "Review"
        }

def analyze_waste(image_path, output_path, model_path):
    """Adapter matching the Flask route's analyze_waste(image, output, model) call."""
    result = analyze_image(image_path, model_path, output_path)
    completed = result.get("status") in {"Completed", "No waste region segmented"}
    return {
        "available": completed,
        "status": result.get("status", "Unknown"),
        "area_percent": result.get("coverage", 0.0),
        "coverage": result.get("coverage", 0.0),
        "confidence": result.get("confidence", 0.0),
        "mask_pixels": result.get("mask_pixels", 0),
        "image_pixels": result.get("image_pixels", 0),
        "detections": result.get("detections", []),
        "detection_counts": result.get("detection_counts", {}),
        "annotated": result.get("annotated"),
        "priority": result.get("priority", "Review"),
        "message": result.get("status", "Analysis unavailable"),
    }
