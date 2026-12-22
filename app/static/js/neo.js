(() => {
  document.querySelectorAll('input[type=password]').forEach(inp => {      // show / hide password
    const w = document.createElement('div'); w.className = 'pw-wrap';
    inp.parentNode.insertBefore(w, inp); w.appendChild(inp);
    const b = document.createElement('button'); b.type = 'button'; b.className = 'pw-eye'; b.setAttribute('aria-label', 'Show / hide password'); b.textContent = '👁';
    b.onclick = () => { const s = inp.type === 'password'; inp.type = s ? 'text' : 'password'; b.classList.toggle('on', s); b.textContent = s ? '🙈' : '👁'; };
    w.appendChild(b);
  });
  document.querySelectorAll('table').forEach(t => {                          // phone layouts for tables
    const rows = [...t.rows]; if (!rows.length) return;
    if (rows.every(r => r.cells.length >= 2 && r.cells[0].tagName === 'TH' && r.cells[1].tagName === 'TD')) { t.classList.add('kv'); return; }
    const hr = rows.find(r => [...r.cells].every(c => c.tagName === 'TH')); if (!hr) return;
    const h = [...hr.cells].map(c => c.textContent.trim());
    hr.classList.add('thead-row'); t.classList.add('cards');
    rows.forEach(r => { if (r !== hr) [...r.cells].forEach((c, i) => { if (h[i]) c.dataset.label = h[i]; }); });
  });
  document.querySelectorAll('.status-pill').forEach(p => {                   // status colours
    const s = p.textContent.toLowerCase();
    p.classList.add(/complet|done|verif/.test(s) ? 'ok' : /progress|review/.test(s) ? 'mid' : 'wait');
  });
})();