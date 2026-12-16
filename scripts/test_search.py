"""Check retrieval quality and tune MIN_SCORE (does NOT call Claude, costs nothing).

    python scripts/test_search.py
    python scripts/test_search.py "ကိုယ်ပိုင်ကျောင်းတည်ထောင်ရင် ဘာတွေလိုလဲ"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.business_assistant import retrieve  # noqa: E402

SAMPLES = [
    "ကိုယ်ပိုင်ကျောင်းတစ်ခုတည်ထောင်မယ်ဆို ဘာတွေလိုအပ်မလဲ",
    "တည်းခိုခန်းလိုင်စင် လျှောက်ချင်လို့ ဘာတွေလိုလဲ",
    "စက်သုံးဆီရောင်းဆိုင်ဖွင့်ချင်တယ်",
    "လိုင်စင်သက်တမ်းတိုးချင်ရင် ဘယ်လိုလုပ်ရမလဲ",
    "လျှောက်လွှာ အခြေအနေ ဘယ်လိုကြည့်ရမလဲ",
    # irrelevant questions: their scores show where MIN_SCORE should be
    "ဒီနေ့ ရာသီဥတု ဘယ်လိုလဲ",
    "what is the best football team",
]

for q in (sys.argv[1:] or SAMPLES):
    print("\nQ:", q)
    hits = retrieve(q, k=5, min_score=0.0)
    for score, r in hits:
        print(f"   {score:.3f}  {r['service_name'][:45]} | {r['section'][:35]}")
