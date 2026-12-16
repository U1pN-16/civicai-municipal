"""Show, step by step, how one question becomes tokens -> ids -> vector -> scores.
Run after build_index.py (needs no API key, costs nothing):

    python scripts/explain_demo.py
    python scripts/explain_demo.py "တည်းခိုခန်းလိုင်စင် လျှောက်ချင်လို့ ဘာတွေလိုလဲ"
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.embedder import Embedder  # noqa: E402

DATA = ROOT / "data"
question = " ".join(sys.argv[1:]) or "ကိုယ်ပိုင်ကျောင်းတစ်ခုတည်ထောင်မယ်ဆို ဘာတွေလိုအပ်မလဲ"

meta = json.loads((DATA / "business_chunks.json").read_text(encoding="utf-8"))
chunk_vecs = np.load(DATA / "business_embeddings.npy")
model = Embedder(meta["model"])
tok = model.tokenizer

print("\n=== 1. မေးခွန်း ===")
print(question)

print("\n=== 2. Token ခွဲခြင်း ===")
tokens = tok.tokenize(question)
print(len(tokens), "tokens:", tokens)

print("\n=== 3. Token ID (integer) ===")
ids = tok(question)["input_ids"]  # includes start/end special tokens
print(ids)
print("(ပထမနဲ့ နောက်ဆုံး ID က <s> နဲ့ </s> အထူး token များ)")

print("\n=== 4. Vector ===")
q = model.encode([question], normalize_embeddings=True)[0]
print("shape:", q.shape)
print("ပထမဂဏန်း ၈ လုံး:", np.round(q[:8], 4))
print("အရှည် (norm):", round(float(np.linalg.norm(q)), 4), "<- normalize လုပ်ထားလို့ 1")

print("\n=== 5. Chunk matrix ===")
print("chunk vectors shape:", chunk_vecs.shape, "(chunk အရေအတွက် x 1024)")

print("\n=== 6. Cosine score ===")
scores = chunk_vecs @ q  # (123x1024) @ (1024,) -> 123 scores
top = np.argsort(-scores)[:3]
for rank, i in enumerate(top, 1):
    r = meta["records"][i]
    print(f"#{rank}  score={scores[i]:.4f}  {r['service_name'][:40]} | {r['section'][:30]}")

best = top[0]
terms = q[:5] * chunk_vecs[best][:5]
print("\nအမှတ်အမြင့်ဆုံး chunk နဲ့ dot product ကို လက်နဲ့ဖြန့်တွက်ကြည့်ရင်:")
print("ပထမ ၅ လုံးရဲ့ မြှောက်လဒ်:", np.round(terms, 5))
print("ဂဏန်း ၁,၀၂၄ လုံးလုံးကို ပေါင်းရင်:", round(float((q * chunk_vecs[best]).sum()), 4))
