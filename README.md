# CivicAI · CivicFlow — AI-Powered Municipal E-government (merged)

Flask app (app factory) with the CivicFlow UI and three services:

| Service | Where | Notes |
|---|---|---|
| Waste report + YOLO segmentation | `app/` (`/report/waste`) | `app/models/best.pt` |
| Road damage (photo/video, GPS, YOLO, admin review, public map) | `road_damage/` (`/road`) | `models/road_best.pt` |
| Business licence assistant (RAG chat, multi-turn) | `modules/`, `app/` (`/assistant`) | Gemini or Claude, `data/business_*` |

Run: `pip install -r requirements.txt`, copy `.env.example` to `.env`, then `python run.py` → http://127.0.0.1:5000.
See `MERGE_GUIDE.md` for the merge steps (Burmese). Rebuild the assistant index with `python scripts/build_index.py`.
