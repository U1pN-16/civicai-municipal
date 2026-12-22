# Merge လမ်းညွှန် (CivicAI + CivicFlow UI)

## ဘာတွေပြောင်းသွားလဲ
- UI / login / waste / admin = သူငယ်ချင်း CivicFlow (`app/`)
- Road damage = သင့် `road_damage/` blueprint (`/road`) — သူငယ်ချင်းရဲ့ road form နေရာမှာ အစားထိုး
- Business assistant = သင့် RAG (`modules/`, `data/`) — chat ပုံစံ UI အသစ် (`/assistant`)
- Login စနစ် တစ်ခုတည်း (CivicFlow User) + CSRF ကာကွယ်မှု အားလုံးမှာ ထည့်ပြီး
- Drainage စာမျက်နှာ မပါတော့ (သူငယ်ချင်း UI မှာ မရှိ၊ model လည်း မရှိ)

## သင့်စက်ထဲမှာ ထည့်နည်း (repo folder = `civicai-municipal`)
```bash
cd civicai-municipal
git status                      # ရှင်းနေရမယ်
git checkout -b merge-civicflow-ui

# ၁) ဟောင်းတာတွေ ဖယ်
git rm -r app.py auth templates static modules/inference.py crash.txt

# ၂) zip ထဲက ဖိုင်အားလုံးကို repo folder ထဲ တိုက်ရိုက် ဖြေချ (overwrite)
#    (folder အပိုမဖြစ်စေရ — app/, modules/, road_damage/, run.py ... က repo root မှာ ရှိရမယ်)

# ၃) သင့်စက်ထဲက ဒီဖိုင်တွေ မထိရ / မဖျက်ရ: .env, models/road_best.pt, road_damage/data/
#    (auth/secret.py မလိုတော့ — auth folder ကျန်နေရင် ဖျက်လို့ရ)

pip install -r requirements.txt
python run.py                   # http://127.0.0.1:5000
```
Admin login: `/admin/login` — username `admin`, password က `.env` ထဲက `ADMIN_PASSWORD`
(မထည့်ထားရင် ပထမဆုံး run တဲ့အခါ terminal မှာ တစ်ကြိမ်ပဲ ပေါ်မယ်)။

`.env` ထဲမှာ အနည်းဆုံး (အရင်ကအတိုင်း ရှိပြီးသားဆိုရင် မလိုပါ):
`GEMINI_API_KEY=...` (သို့) `LLM_PROVIDER=claude` + `ANTHROPIC_API_KEY=...`

## Commit & push
```bash
git add -A
git status          # .env, *.db, models/road_best.pt မပါရ — ပါနေရင် ရပ်ပြီး .gitignore စစ်
git commit -m "Merge CivicFlow UI with road damage and business assistant chat"
git push -u origin merge-civicflow-ui
```
`app/models/best.pt` (20 MB, သူငယ်ချင်းရဲ့ waste model) က git ထဲ ပါမယ်။ မလိုချင်ရင် `.gitignore` မှာ `app/models/*.pt` ထည့်ပါ။

## သိထားရန်
- အရင် `auth.db` ထဲက user တွေ မပါလာ — အသစ် register လုပ်ရမယ်။
- `road_damage/data/road.db` ထဲက test report ဟောင်းတွေက user id မကိုက်တော့လို့ ဖျက်ပစ်လို့ရ။
- ပထမဆုံး run မှာ embedding model (bge-m3) ကို background မှာ load လုပ်တယ် — ပထမ chat အဖြေ နည်းနည်းနှေးနိုင်။
- Waste model = `app/models/best.pt`၊ Road model = `models/road_best.pt`။
