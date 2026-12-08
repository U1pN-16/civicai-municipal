# road_damage (Flask Blueprint, mounted at /road)

Reporting flow
- User: uploads a photo / video + location (map pin, or GPX/CSV track for video). The user only sees "received" and a status.
- AI: YOLOv8 (models/road_best.pt) runs on the server. Photos are analysed immediately, videos in a background thread.
- Admin (/road/admin/): list + alert badge, report detail (media, AI boxes, detections), Verify / Reject, map of all reports.
- Public map (/road/map): only admin-verified reports; video tracks are split into 50 m segments and coloured by score.

Files
- routes.py      all pages and APIs, CSRF check, upload validation
- db.py          SQLite (data/road.db): reports, detections, track_points
- detector.py    loads the model once, detect_frame / detect_image
- processing.py  background video analysis (2 frames/s, 10 m dedupe)
- segments.py    50 m road segments + level (none / minor / moderate / severe)
- severity.py    low / medium / high per detection
- config.py      limits, thresholds, paths

Needs: models/road_best.pt, MAX_CONTENT_LENGTH >= 110 MB in app.py, auth package (login_required, role_required, get_current_user, csrf_token).
Uploaded media is stored in data/uploads (not under static) and served to admins only. data/ is git-ignored.
