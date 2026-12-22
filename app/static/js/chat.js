(() => {
    const root = document.getElementById('chatApp');
    if (!root) return;

    const log = document.getElementById('chatLog');
    const form = document.getElementById('chatForm');
    const input = document.getElementById('chatInput');
    const sendBtn = document.getElementById('chatSend');
    const newBtn = document.getElementById('chatNew');
    const endpoint = root.dataset.endpoint;
    const csrf = root.dataset.csrf;
    const STORE = 'civic-chat-v1-' + (root.dataset.user || '0');
    const WELCOME = 'မင်္ဂလာပါ။ YCDC လုပ်ငန်းလိုင်စင်နှင့်ပတ်သက်သော မေးခွန်းများကို မေးနိုင်ပါတယ်။ ဥပမာ - လိုအပ်သောစာရွက်စာတမ်း၊ လျှောက်ထားပုံ၊ သက်တမ်းတိုးခြင်း။';

    let messages = [];          // {role: 'user'|'bot', text, sources?, disclaimer?, error?}
    let pending = false;

    // ── storage (per browser tab) ──
    function save() { try { sessionStorage.setItem(STORE, JSON.stringify(messages)); } catch (e) { } }
    function load() { try { return JSON.parse(sessionStorage.getItem(STORE) || '[]'); } catch (e) { return []; } }

    // ── rendering ──
    function richText(el, text) {
        // plain text + **bold**, new lines kept (white-space: pre-wrap in CSS). No innerHTML => safe.
        text.split(/(\*\*[^*]+\*\*)/g).forEach(part => {
            if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
                const b = document.createElement('strong'); b.textContent = part.slice(2, -2); el.appendChild(b);
            } else if (part) {
                el.appendChild(document.createTextNode(part));
            }
        });
    }

    function row(role) {
        const r = document.createElement('div');
        r.className = 'msg-row ' + (role === 'user' ? 'user' : 'bot');
        if (role !== 'user') {
            const av = document.createElement('span'); av.className = 'msg-avatar'; av.textContent = 'C'; r.appendChild(av);
        }
        return r;
    }

    function addMessage(m, animate) {
        const r = row(m.role);
        const bubble = document.createElement('div');
        bubble.className = 'msg-bubble' + (m.error ? ' error' : '');
        const body = document.createElement('div'); body.className = 'msg-text';
        richText(body, m.text);
        bubble.appendChild(body);

        if (m.sources && m.sources.length) {
            const box = document.createElement('div'); box.className = 'msg-sources';
            const t = document.createElement('span'); t.textContent = 'ရင်းမြစ်'; box.appendChild(t);
            m.sources.forEach(s => {
                if (!/^https?:\/\//i.test(s.url || '')) return;
                const a = document.createElement('a');
                a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = s.name;
                box.appendChild(a);
            });
            bubble.appendChild(box);
        }
        if (m.disclaimer) {
            const d = document.createElement('div'); d.className = 'msg-note'; d.textContent = m.disclaimer; bubble.appendChild(d);
        }
        r.appendChild(bubble);
        if (animate) r.classList.add('enter');
        log.appendChild(r);
        scroll();
        return r;
    }

    function addTyping() {
        const r = row('bot'); r.classList.add('typing-row');
        const b = document.createElement('div'); b.className = 'msg-bubble typing';
        b.innerHTML = '<i></i><i></i><i></i>';
        r.appendChild(b); log.appendChild(r); scroll();
        return r;
    }

    function scroll() { log.scrollTo({ top: log.scrollHeight, behavior: 'smooth' }); }

    function renderAll() {
        log.innerHTML = '';
        addMessage({ role: 'bot', text: WELCOME }, false);
        messages.forEach(m => addMessage(m, false));
        log.scrollTop = log.scrollHeight;
    }

    // ── input behaviour ──
    function autoGrow() {
        input.style.height = 'auto';
        input.style.height = Math.min(input.scrollHeight, 150) + 'px';
    }
    input.addEventListener('input', autoGrow);
    input.addEventListener('keydown', e => {
        // Enter sends, Shift+Enter = new line. isComposing: don't send while a Burmese IME is composing.
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
            e.preventDefault();
            form.requestSubmit();
        }
    });

    // ── sending ──
    async function send(text) {
        text = (text || '').trim();
        if (!text || pending) return;

        // history = completed turns only (before this message)
        const history = messages.filter(m => !m.error).slice(-8).map(m => ({ role: m.role, text: m.text }));
        const userMsg = { role: 'user', text };
        messages.push(userMsg); addMessage(userMsg, true);
        input.value = ''; autoGrow();
        pending = true; sendBtn.disabled = true;
        const typing = addTyping();

        let botMsg;
        try {
            const res = await fetch(endpoint, {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
                body: JSON.stringify({ message: text, history })
            });
            if (res.status === 429) { throw new Error('rate'); }
            const data = await res.json().catch(() => ({}));
            if (!res.ok || data.error) throw new Error(data.error || ('HTTP ' + res.status));
            botMsg = { role: 'bot', text: data.answer || '', sources: data.sources || [], disclaimer: messages.some(x => x.disclaimer) ? '' : (data.disclaimer || '') };   // note only once per chat
        } catch (err) {
            botMsg = { role: 'bot', error: true, text: (err && err.message === 'rate') ? 'မေးခွန်းများ မြန်လွန်းနေပါတယ်။ တစ်မိနစ်ခန့် စောင့်ပြီး ထပ်မေးပါ။' : 'ဆာဗာနှင့် ဆက်သွယ်မရပါ။ ခဏနေပြီး ပြန်ကြိုးစားပါ။' };
            // a failed turn must not stay in the history, otherwise roles stop alternating
            messages = messages.filter(m => m !== userMsg);
        }
        typing.remove();
        if (!botMsg.error) messages.push(botMsg);
        addMessage(botMsg, true);
        save();
        pending = false; sendBtn.disabled = false; input.focus();
    }

    form.addEventListener('submit', e => { e.preventDefault(); send(input.value); });
    document.querySelectorAll('.prompt-card [data-prompt]').forEach(btn =>
        btn.addEventListener('click', () => send(btn.dataset.prompt)));
    newBtn.addEventListener('click', () => {
        if (pending) return;
        messages = []; save(); renderAll(); input.focus();
    });

    messages = load();
    renderAll();
})();