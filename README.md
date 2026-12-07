
# CivicAI — AI-Powered Municipal E-government System

A Flask prototype with three modules:
1. AI Waste Classification (YOLO object detection)
2. AI Road & Drainage Detection (YOLO object detection)
3. Business License Assistant (retrieval over a local FAQ knowledge base)

## 1. Environment
Recommended: Python 3.10–3.12. Create a virtual environment.

macOS/Linux:
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000

## 2. Model training
Place YOLO-format datasets in:
- `datasets/waste/` with `data.yaml`
- `datasets/drainage/` with `data.yaml`

Then run:
```bash
python scripts/train_waste.py
python scripts/train_drainage.py
```
Copy trained weights into:
- `models/waste_best.pt`
- `models/drainage_best.pt`

The web app runs without weights, but image analysis will report that a model is missing. This is intentional: no fake predictions are generated.

## 3. Dataset recommendations
### Waste
- TACO (Trash Annotations in Context): https://github.com/pedropro/TACO
  Real-world litter images with instance annotations. Use its toolkit / annotations and map rare classes into a manageable municipal taxonomy (plastic, paper/cardboard, metal, glass, organic, other). It is an object-detection/segmentation dataset, not a simple balanced six-class classifier.
- TrashNet: https://github.com/garythung/trashnet
  Small image-classification dataset with paper, cardboard, plastic, metal, glass, and trash. Images are mostly centered on relatively clean backgrounds; use it for a baseline classifier, not as the only real-world deployment dataset.
- RealWaste: https://archive.ics.uci.edu/dataset/908/realwaste
  Real-world landfill images; useful for robustness evaluation / classification.

### Road damage
- Official RDD2022: https://github.com/sekilab/RoadDamageDetector
  Multi-country road images with Pascal VOC XML annotations. Four commonly used categories: D00 longitudinal crack, D10 transverse crack, D20 alligator crack, D40 pothole. The official release has labeled training images; its test split may have no public labels.
- CRDDC 2022 dataset page: https://crddc2022.sekilab.global/data/

### Drainage
There is no guarantee that RDD2022 includes municipal drain blockage labels. Build a separate local dataset for:
- drain_blocked
- drain_damaged
- drain_open
- waterlogging
Collect images with permission across different townships, weather, angles, and lighting. Annotate bounding boxes or segmentation masks using CVAT or Label Studio. Keep a separate test set from different streets/townships. Do not label a drain as blocked based only on nearby litter if the opening is visibly clear.

## 4. Business license knowledge base
Edit `data/business_license_faq.json`. Replace generic FAQ text with verified, current, township-specific official information. Store source URL, authority, last-verified date, license type, fee, required documents, and escalation contact in production. Do not invent fees or promise approval. Add Burmese and English versions and retrieval by license category.

Useful Myanmar government information surfaced for reference:
- Yangon municipal online services: https://www.myanmar.gov.mm/gov-online-services/-/asset_publisher/LibyLLeBI9Zr/content/onlin-1
This page describes one category of factory/public business license documents. Requirements are not universal across all businesses or townships. Confirm current rules with the responsible municipal office.

## 5. Dataset folder format (YOLO detection)
```text
datasets/
  waste/
    data.yaml
    images/train/
    images/val/
    images/test/
    labels/train/
    labels/val/
    labels/test/
  drainage/
    data.yaml
    images/train/
    images/val/
    images/test/
    labels/train/
    labels/val/
    labels/test/
```
Example `data.yaml`:
```yaml
path: datasets/waste
train: images/train
val: images/val
test: images/test
names:
  0: plastic
  1: paper_cardboard
  2: metal
  3: glass
  4: organic
  5: other
```
YOLO label rows: `class_id x_center y_center width height` with normalized coordinates from 0 to 1.

## 6. Suggested production architecture
- Flask blueprints + SQL database (PostgreSQL) for user accounts, reports, cases, license applications, status history.
- Store uploaded images outside public static folders; validate MIME type, size, extension; randomize filenames; malware scan; configure retention.
- Add role-based access: citizen, municipal officer, admin.
- Save AI detections with model version, confidence, timestamp, GPS only with consent, and human verification status.
- Add ticket workflow: submitted → assigned → inspected → resolved / rejected.
- Business assistant should retrieve only from official, versioned documents and cite source + last updated date. Add a human handoff for uncertain questions.
- Use HTTPS, CSRF protection, secure cookies, rate limiting, audit logs, backups, and secrets from environment variables.
- Do not use AI output as the sole basis for fines, license denial, or enforcement.
