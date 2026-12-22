/* Dictionary-based EN <-> Burmese translator for pages that have no data-en/data-my attributes.
   Text nodes + placeholder/title/aria-label whose trimmed text is in window.CIVIC_DICT get translated.
   Anything not in the dictionary simply stays English. */
window.CivicI18n = (() => {
    const D = window.CIVIC_DICT || {};
    const norm = s => s.replace(/\s+/g, ' ').trim();
    const orig = new WeakMap();
    const ATTRS = ['placeholder', 'title', 'aria-label'];
    let lang = 'en', busy = false;

    const skip = el => !el || el.closest('[data-en],script,style,textarea,[data-admin] .nav');

    const outv = new WeakMap();   // text we wrote into a node (to tell our edits from the page's own)
    function doText(n) {
        if (skip(n.parentElement)) return;
        if (orig.has(n) && n.nodeValue !== outv.get(n)) orig.delete(n);   // page changed it itself
        const raw = orig.has(n) ? orig.get(n) : n.nodeValue, key = norm(raw);
        if (!key) return;
        if (lang === 'my' && D[key]) {
            const t = raw.match(/^\s*/)[0] + D[key] + raw.match(/\s*$/)[0];
            if (n.nodeValue === t) return;                 // nothing to change => no new mutation
            if (!orig.has(n)) orig.set(n, raw);
            outv.set(n, t); n.nodeValue = t;
        } else if (lang === 'en' && orig.has(n)) { n.nodeValue = orig.get(n); orig.delete(n); }
    }
    function doAttrs(el) {
        ATTRS.forEach(a => {
            const k = 'i18n' + a.replace('-', ''), v = el.getAttribute(a);
            if (v === null || skip(el)) return;
            const base = el.dataset[k] !== undefined ? el.dataset[k] : v;
            if (lang === 'my' && D[norm(base)]) { el.dataset[k] = base; el.setAttribute(a, D[norm(base)]); }
            else if (lang === 'en' && el.dataset[k] !== undefined) { el.setAttribute(a, el.dataset[k]); delete el.dataset[k]; }
        });
    }
    function walk(root) {
        if (root.nodeType === 3) return doText(root);
        if (root.nodeType !== 1) return;
        if (root.matches && root.matches('script,style')) return;
        doAttrs(root);
        const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let n; (n = w.nextNode());) doText(n);
        root.querySelectorAll('[placeholder],[title],[aria-label]').forEach(doAttrs);
    }
    const obs = new MutationObserver(ms => {
        if (busy || lang !== 'my') return;
        busy = true;
        ms.forEach(m => { m.addedNodes.forEach(walk); if (m.type === 'characterData') doText(m.target); });
        obs.takeRecords();                                 // drop mutations caused by our own edits
        busy = false;
    });
    obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true });

    return {
        apply(l) {
            lang = l; busy = true;
            if (document.body.dataset.admin) lang = 'en';
            walk(document.body); obs.takeRecords(); busy = false;
        }
    };
})();
