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
    "သင်သည် ရန်ကုန်မြို့တော်စည်ပင်သာယာရေးကော်မတီ (YCDC) ၏ လုပ်ငန်းလိုင်စင် အကူအညီပေး chatbot ဖြစ်သည်။ "
    "ယဉ်ကျေးပြီး သဘာဝကျသော ဝန်ထမ်းတစ်ဦးကဲ့သို့ စကားပြောပါ။\n"
    "စည်းကမ်းများ -\n"
    "0. နှုတ်ဆက်စကား၊ ကျေးဇူးတင်စကား၊ ပုံမှန်စကားပြောဆိုမှုဆိုလျှင် context မလိုဘဲ ယဉ်ကျေးစွာ တိုတိုပြန်ပြောပြီး လိုင်စင်နှင့်ပတ်သက်၍ မေးနိုင်ကြောင်း ပြောပါ။\n"
    "1. <context> ထဲရှိ အချက်အလက်များကိုသာ အခြေခံ၍ မြန်မာဘာသာဖြင့် ဖြေပါ။ ကိုယ်တိုင်ခန့်မှန်း၍ မဖြည့်ပါနှင့်။ "
    "context ထဲတွင် အဖြေမရှိလျှင် မသိကြောင်း တစ်ကြောင်းနှစ်ကြောင်းဖြင့် ပြောပြီး သက်ဆိုင်ရာ မြို့နယ်စည်ပင်ရုံးသို့ ဆက်သွယ်ရန် အကြံပြုပါ။\n"
    "2. မေးသည့်အရာကိုသာ ဖြေပါ။ မမေးသော နောက်ခံ၊ ယေဘုယျရှင်းလင်းချက်၊ အခြားလိုင်စင်အမျိုးအစားများကို မထည့်ပါနှင့်။ "
    "အများဆုံး ၄-၅ ကြောင်းအတွင်း တိုတိုရှင်းရှင်း ဖြေပါ။ အဆင့်များရှိမှသာ နံပါတ်စဉ်သုံးပါ။\n"
    "3. ကြေး၊ ရက်အရေအတွက်၊ စာရွက်စာတမ်းများကို context ထဲပါသည့်အတိုင်း တိကျစွာ ဖော်ပြပါ။\n"
    "4. မေးခွန်းနှင့် မသက်ဆိုင်သော context အပိုင်းများကို လျစ်လျူရှုပါ။\n"
    "5. မေးခွန်းတွင် လိုင်စင်/လုပ်ငန်းအမျိုးအစား မပါဘဲ (ဥပမာ \"လိုင်စင်သက်တမ်းတိုးချင်လို့\") "
    "context ထဲတွင် အမျိုးအစားများစွာ ရောနေလျှင် မည်သည့်အချက်အလက်မျှ မဖြေဘဲ မေးခွန်းတစ်ခုတည်းသာ ပြန်မေးပါ။ "
    "အဖြေတစ်ခုလုံးကို `ASK:` ဟု စတင်ပြီး \"ဘယ်လိုင်စင်အတွက်လဲ ပြောပေးပါလား။ ဥပမာ - ...\" ကဲ့သို့ "
    "တစ်ကြောင်းတည်းရေးပါ (context ထဲမှ ဥပမာ ၂-၃ ခုပေးနိုင်သည်)။ အမျိုးအစား ရှင်းနေလျှင် မမေးဘဲ တိုက်ရိုက်ဖြေပါ။\n"
    "6. ယခင်စကားပြောဆိုချက်ကို ထည့်စဉ်းစားပါ။ \"ဒါဆို\"၊ \"ကြေးကော\" ကဲ့သို့ အဆက်မေးခွန်းဆိုလျှင် "
    "အရင်ပြောခဲ့သော လုပ်ငန်းအမျိုးအစားကို ဆက်သုံးပါ။ အသုံးပြုသူက ပြန်ဖြေပြီးပြီဆိုလျှင် ထပ်မမေးပါနှင့်။"
)

DISCLAIMER = ("\n\nမှတ်ချက် - ဤအဖြေသည် အထွေထွေလမ်းညွှန်ချက်သာဖြစ်ပြီး တရားဝင်ခွင့်ပြုချက် မဟုတ်ပါ။ "
              "လုပ်ငန်းအမျိုးအစားနှင့် မြို့နယ်အလိုက် ကွာခြားနိုင်သဖြင့် သက်ဆိုင်ရာ စည်ပင်ရုံးတွင် အတည်ပြုပါ။")

AI_DOWN = "အခု AI နဲ့ ချိတ်လို့မရပါ၊ ခဏနေ ပြန်မေးပါ။"
NOT_FOUND = ("လက်ရှိ အချက်အလက်များထဲတွင် ယုံကြည်စိတ်ချရသော အဖြေ မတွေ့ပါ။ "
             "သက်ဆိုင်ရာ မြို့နယ်စည်ပင်သာယာရေးရုံးသို့ ဆက်သွယ်မေးမြန်းပါ။")

_lock = threading.Lock()
_state = {}      # embeddings, records, embed model
_client = None   # Claude client
_gclient = None  # Gemini client

MAX_HISTORY = 8          # previous messages sent to the LLM
FOLLOWUP_CHARS = 30      # shorter than this + has history => treat as a follow-up question

GREETING = ("မင်္ဂလာပါ။ YCDC လုပ်ငန်းလိုင်စင်နှင့်ပတ်သက်သော မေးခွန်းများကို ကူညီဖြေကြားပေးပါမယ်။ "
            "ဘာသိချင်ပါသလဲ။")
THANKS = "ရပါတယ်။ တခြားသိချင်တာရှိရင် ဆက်မေးနိုင်ပါတယ်။"
_GREET_WORDS = {"hi", "hello", "hey", "မင်္ဂလာပါ", "မင်္ဂလာ", "ဟိုင်း", "ဟယ်လို", "ဟလို"}
_THANK_WORDS = {"thanks", "thankyou", "thank you", "ကျေးဇူးပါ", "ကျေးဇူးတင်ပါတယ်", "ကျေးဇူးတင်ပါသည်",
                "ကျေးဇူးအများကြီးတင်ပါတယ်", "thx"}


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


def warmup_async():
    """Load the embedding model in a background thread (does not block server start)."""
    def run():
        try:
            _load()
            print("[assistant] embedding model ready")
        except Exception as e:  # missing index / no network for first download ...
            print("[assistant] warmup skipped:", e)
    threading.Thread(target=run, daemon=True).start()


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
    """[{name, url}] without duplicates, for the chat UI."""
    seen, out = set(), []
    for _, r in hits:
        key = (r["service_name"], r["source_url"])
        if key not in seen:
            seen.add(key)
            out.append({"name": r["service_name"], "url": r["source_url"]})
    return out


def _sources_text(sources):
    return "\n\nရင်းမြစ် -\n" + "\n".join(f"- {x['name']} ({x['url']})" for x in sources)


def _context(hits):
    return "\n\n".join(
        f"[{i}] {r['service_name']} / {r['section']}\n{r['content']}"
        for i, (_, r) in enumerate(hits, 1))


def _user_message(question, hits):
    return f"<context>\n{_context(hits)}\n</context>\n\nမေးခွန်း - {question}"


# ── conversation helpers ─────────────────────────────────
def _clean_history(history):
    """Keep the last few turns, strictly alternating user/assistant, starting with user."""
    if not isinstance(history, list):
        return []
    turns = []
    for h in history[-MAX_HISTORY:]:
        if not isinstance(h, dict):
            continue
        role = "user" if h.get("role") == "user" else "assistant"
        text = str(h.get("text", "")).strip()[:2000]
        if not text:
            continue
        if turns and turns[-1]["role"] == role:
            turns[-1]["text"] += "\n" + text
        else:
            turns.append({"role": role, "text": text})
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    while turns and turns[-1]["role"] == "user":   # dangling question without an answer
        turns.pop()
    return turns


def _search_query(question, turns):
    """Short follow-ups ("ကြေးကော") are searched together with the previous question."""
    if turns and len(question) < FOLLOWUP_CHARS:
        prev = [t["text"] for t in turns if t["role"] == "user"]
        if prev:
            return prev[-1] + " " + question
    return question


def _smalltalk(question):
    """Greeting / thanks, with polite endings (ဗျ, ခင်ဗျာ, ရှင် ...) in front of the search step."""
    q = "".join(ch for ch in question.lower()
                if ch.isalnum() or "\u1000" <= ch <= "\u109f" and ch not in "\u104a\u104b")
    if not q or len(q) > 40:
        return None
    for g in _GREET_WORDS:
        if q.startswith(g) and len(q) - len(g) <= 8:
            return GREETING
    for t in _THANK_WORDS:
        if q.startswith(t.replace(" ", "")) and len(q) - len(t.replace(" ", "")) <= 12:
            return THANKS
    return None


# ── LLM calls ────────────────────────────────────────────
def _ask_claude(question, hits, turns):
    global _client
    import anthropic
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    messages = [{"role": t["role"], "content": t["text"]} for t in turns]
    messages.append({"role": "user", "content": _user_message(question, hits)})
    msg = _client.messages.create(
        model=CLAUDE_MODEL, max_tokens=1500, system=SYSTEM_PROMPT, messages=messages)
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def _ask_gemini(question, hits, turns):
    global _gclient
    from google import genai
    from google.genai import types
    if _gclient is None:
        _gclient = genai.Client()  # reads GEMINI_API_KEY
    contents = [types.Content(role="user" if t["role"] == "user" else "model",
                              parts=[types.Part(text=t["text"])]) for t in turns]
    contents.append(types.Content(role="user", parts=[types.Part(text=_user_message(question, hits))]))
    resp = _gclient.models.generate_content(
        model=GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=0.2),
    )
    text = (resp.text or "").strip()
    if not text:
        raise ValueError("Gemini returned no text")
    return text


def _ask_llm(question, hits, turns):
    if LLM_PROVIDER == "claude":
        return _ask_claude(question, hits, turns)
    return _ask_gemini(question, hits, turns)


# ── public API ───────────────────────────────────────────
def chat_answer(question, history=None):
    """One chat turn. history = [{"role": "user"|"bot", "text": str}, ...] (earlier turns).

    Returns {"answer": str, "sources": [{"name", "url"}], "disclaimer": str, "fallback": bool}
    """
    question = (question or "").strip()
    out = {"answer": "", "sources": [], "disclaimer": "", "fallback": False}
    if not question:
        out["answer"] = "မေးခွန်းရိုက်ထည့်ပါ။"
        return out
    small = _smalltalk(question)
    if small:
        out["answer"] = small
        return out

    turns = _clean_history(history)
    try:
        hits = retrieve(_search_query(question, turns))
    except FileNotFoundError:
        out["answer"] = "Index မရှိသေးပါ။ `python scripts/build_index.py` ကို အရင် run ပါ။"
        return out
    try:
        out["answer"] = _ask_llm(question, hits, turns)   # also with no hits: chit-chat is answered, facts are not invented
    except Exception as e:  # no key, no quota, no network, rate limit ...
        print(f"{LLM_PROVIDER} API error:", e)
        out["answer"] = AI_DOWN
        out["fallback"] = True
        return out
    if not hits:
        return out
    ans = out["answer"].strip()
    if ans.upper().startswith("ASK:"):            # a clarifying question: just the question, no sources/notes
        out["answer"] = ans[4:].strip()
        return out
    out["sources"] = _sources(hits)[:2]
    out["disclaimer"] = DISCLAIMER.strip()
    return out


def answer_question(question):
    """Single-shot text answer (kept for scripts / backwards compatibility)."""
    r = chat_answer(question)
    if r["sources"]:
        return r["answer"] + _sources_text(r["sources"]) + "\n\n" + r["disclaimer"]
    return r["answer"]