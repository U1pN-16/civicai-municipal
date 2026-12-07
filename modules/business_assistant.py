
import json
from pathlib import Path
from difflib import SequenceMatcher

DATA = Path(__file__).resolve().parents[1] / "data" / "business_license_faq.json"

def answer_question(question):
    records = json.loads(DATA.read_text(encoding="utf-8"))
    q = question.lower()
    scored = []
    for item in records:
        text = " ".join([item["question"]] + item.get("keywords", [])).lower()
        score = SequenceMatcher(None, q, text).ratio()
        overlap = len(set(q.split()) & set(text.split())) / max(1, len(set(q.split())))
        scored.append((score + overlap, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    score, best = scored[0]
    if score < 0.12:
        return ("I could not find a reliable answer in the current information base. "
                "Please contact the relevant Township Development Affairs / municipal office.")
    return best["answer"] + "\n\nNote: This is general guidance, not an official approval. "
    "Requirements vary by business type and township. Confirm the latest checklist with the responsible municipal office."
