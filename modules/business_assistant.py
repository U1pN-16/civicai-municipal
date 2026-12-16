"""Business-license assistant (RAG): embedding search over YCDC OBLS chunks + Claude."""
import json
import os
import threading
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
EMB_FILE = DATA_DIR / "business_embeddings.npy"
META_FILE = DATA_DIR / "business_chunks.json"

# Which LLM writes the final answer: "gemini" (free key) or "claude"
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "gemini").lower()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
# Copy the exact model id from Google AI Studio if this one is not available to you
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
TOP_K = 5
# Cosine score below this = "nothing relevant found". Tune with scripts/test_search.py
MIN_SCORE = float(os.environ.get("MIN_SCORE", "0.50"))

SYSTEM_PROMPT = (
    "သင်သည် ရန်ကုန်မြို့တော်စည်ပင်သာယာရေးကော်မတီ (YCDC) ၏ လုပ်ငန်းလိုင်စင် "
    "အကူအညီပေး chatbot ဖြစ်သည်။\n"
    "စည်းကမ်းများ -\n"
    "1. <context> ထဲရှိ အချက်အလက်များကိုသာ အခြေခံ၍ မြန်မာဘာသာဖြင့် ဖြေပါ။\n"
    "2. context ထဲတွင် အဖြေမရှိလျှင် မသိကြောင်းပြောပြီး သက်ဆိုင်ရာ မြို့နယ်စည်ပင်ရုံးကို "
    "ဆက်သွယ်ရန် အကြံပြုပါ။ ကိုယ်တိုင်ခန့်မှန်း၍ ဖြည့်မပြောပါနှင့်။\n"
    "3. ကြေး၊ ရက်အရေအတွက်၊ စာရွက်စာတမ်း စာရင်းများကို context ထဲတွင်ပါသည့်အတိုင်း တိကျစွာ ဖော်ပြပါ။\n"
    "4. မေးခွန်းနှင့် မသက်ဆိုင်သော context အပိုင်းများကို လျစ်လျူရှုပါ။\n"
    "5. မေးခွန်းတွင် လုပ်ငန်းအမျိုးအစား မပါဘဲ (ဥပမာ \"လိုင်စင်သက်တမ်းတိုးချင်လို့\") "
    "context ထဲတွင် လုပ်ငန်းအမျိုးအစား အမျိုးမျိုး ရောပါနေလျှင် ခန့်မှန်း၍ မဖြေပါနှင့်။ "
    "ယေဘုယျအချက်များကို အတိုချုပ်ပြောပြီး ဘယ်လုပ်ငန်းအမျိုးအစားအတွက်လဲ ဟု "
    "မေးခွန်းတစ်ခုတည်း ပြန်မေးပါ (context ထဲတွင် တွေ့ရသော လုပ်ငန်းအမည် ၂-၃ ခုကို ဥပမာပေးပါ)။ "
    "လုပ်ငန်းအမျိုးအစား ရှင်းရှင်းပါလျှင် ပြန်မမေးဘဲ တိုက်ရိုက်ဖြေပါ။\n"
    "6. တိုတိုနှင့် ရှင်းရှင်းဖြေပါ။ အဆင့်များရှိလျှင် နံပါတ်စဉ်ဖြင့် ဖော်ပြပါ။"
)

DISCLAIMER = ("\n\nမှတ်ချက် - ဤအဖြေသည် အထွေထွေလမ်းညွှန်ချက်သာဖြစ်ပြီး တရားဝင်ခွင့်ပြုချက် မဟုတ်ပါ။ "
              "လုပ်ငန်းအမျိုးအစားနှင့် မြို့နယ်အလိုက် ကွာခြားနိုင်သဖြင့် သက်ဆိုင်ရာ စည်ပင်ရုံးတွင် အတည်ပြုပါ။")

NOT_FOUND = ("လက်ရှိ အချက်အလက်များထဲတွင် ယုံကြည်စိတ်ချရသော အဖြေ မတွေ့ပါ။ "
             "သက်ဆိုင်ရာ မြို့နယ်စည်ပင်သာယာရေးရုံးသို့ ဆက်သွယ်မေးမြန်းပါ။")

_lock = threading.Lock()
_state = {}      # embeddings, records, embed model
_client = None   # Claude client
_gclient = None  # Gemini client


def _load():
    """Load vectors + embedding model once (first call takes a few seconds)."""
    with _lock:
        if not _state:
            from .embedder import Embedder
            meta = json.loads(META_FILE.read_text(encoding="utf-8"))
            model = Embedder(meta["model"])
            _state["emb"] = np.load(EMB_FILE)
            _state["records"] = meta["records"]
            _state["model"] = model
            _state["name"] = meta["model"]
    return _state


def warmup():
    """Optional: call at app start so the first user question is not slow."""
    _load()


def _query_prefix(name):
    return "query: " if "e5" in name.lower() else ""


def retrieve(question, k=TOP_K, min_score=None):
    s = _load()
    min_score = MIN_SCORE if min_score is None else min_score
    q = s["model"].encode([_query_prefix(s["name"]) + question],
                          normalize_embeddings=True)[0]
    scores = s["emb"] @ q
    order = np.argsort(-scores)[:k]
    return [(float(scores[i]), s["records"][i]) for i in order if scores[i] >= min_score]


def _sources(hits):
    seen, lines = set(), []
    for _, r in hits:
        key = (r["service_name"], r["source_url"])
        if key not in seen:
            seen.add(key)
            lines.append(f"- {r['service_name']} ({r['source_url']})")
    return "\n\nရင်းမြစ် -\n" + "\n".join(lines)


def _context(hits):
    return "\n\n".join(
        f"[{i}] {r['service_name']} / {r['section']}\n{r['content']}"
        for i, (_, r) in enumerate(hits, 1))


def _user_message(question, hits):
    return f"<context>\n{_context(hits)}\n</context>\n\nမေးခွန်း - {question}"


def _ask_claude(question, hits):
    global _client
    import anthropic
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    msg = _client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": _user_message(question, hits)}],
    )
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def _ask_gemini(question, hits):
    global _gclient
    from google import genai
    from google.genai import types
    if _gclient is None:
        _gclient = genai.Client()  # reads GEMINI_API_KEY
    resp = _gclient.models.generate_content(
        model=GEMINI_MODEL,
        contents=_user_message(question, hits),
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.2),
    )
    text = (resp.text or "").strip()
    if not text:
        raise ValueError("Gemini returned no text")
    return text


def _ask_llm(question, hits):
    if LLM_PROVIDER == "claude":
        return _ask_claude(question, hits)
    return _ask_gemini(question, hits)


def answer_question(question):
    question = (question or "").strip()
    if not question:
        return "မေးခွန်းရိုက်ထည့်ပါ။"
    try:
        hits = retrieve(question)
    except FileNotFoundError:
        return "Index မရှိသေးပါ။ `python scripts/build_index.py` ကို အရင် run ပါ။"
    if not hits:
        return NOT_FOUND
    try:
        answer = _ask_llm(question, hits)
    except Exception as e:  # no key, no quota, no network, rate limit ...
        print(f"{LLM_PROVIDER} API error:", e)
        best = hits[0][1]  # fallback: show the best chunk instead of failing
        answer = f"{best['service_name']} - {best['section']}\n\n{best['content']}"
    return answer + _sources(hits) + DISCLAIMER
