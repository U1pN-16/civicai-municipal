from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
UPLOAD_DIR = DATA_DIR / "uploads"      # static ပြင်ပ: admin ပဲ ကြည့်လို့ရ
DB_PATH = DATA_DIR / "road.db"

IMAGE_EXT = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXT = {"mp4", "mov", "avi", "mkv", "webm"}
TRACK_EXT = {"csv", "gpx"}
IMAGE_MAX_MB = 12
VIDEO_MAX_MB = 100
TRACK_MAX_MB = 2

CONF_IMAGE = 0.25            # ပုံအတွက် confidence အနည်းဆုံး
CONF_VIDEO = 0.30            # video အတွက် (false alarm လျှော့ဖို့ နည်းနည်းမြင့်)
IMGSZ = 640
VIDEO_SAMPLES_PER_SEC = 2    # video ကို တစ်စက္ကန့် ၂ frame စစ်
VIDEO_MAX_SAMPLES = 900      # video တစ်ခုအတွက် frame အများဆုံး
DEDUPE_M = 10                # class တူပြီး ၁၀ မီတာအတွင်းဆို တစ်ခုတည်း
