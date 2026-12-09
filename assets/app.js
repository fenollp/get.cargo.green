(function () {
  'use strict';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- Nav: glass on scroll ---------- */
  const nav = document.getElementById('nav');
  const onScroll = () => nav.classList.toggle('nav-scrolled', window.scrollY > 12);
  onScroll();
  window.addEventListener('scroll', onScroll, { passive: true });

  /* ---------- Theme toggle (initial theme is set by the inline script in <head>) ---------- */
  const root = document.documentElement;
  document.getElementById('theme-toggle').addEventListener('click', () => {
    const next = root.dataset.theme === 'light' ? 'dark' : 'light';
    root.dataset.theme = next;
    try { localStorage.setItem('theme', next); } catch (e) { /* private mode: session-only */ }
  });

  /* ---------- Search: the docs' own (Material for MkDocs' worker and index, see build.py) ---------- */
  // The index (search/search_index.json, written by docs.py) holds the docs and this page; the
  // worker is the one the docs pages run, so both rank and highlight the same way. Its protocol:
  // {type: 0, data: index} sets up, answered by {type: 1}; {type: 2, data: query} searches,
  // answered by {type: 3, data: {items: [[page, ...its sections], ...]}}, best first.
  const search = document.getElementById('search');
  if (search) {
    const openBtn = document.getElementById('search-open');
    const box = document.getElementById('search-box');
    const input = document.getElementById('search-input');
    const meta = document.getElementById('search-meta');
    const list = document.getElementById('search-results');
    const hint = meta.textContent;
    const site = new URL('./', location.href);   // this page sits at the site's root, as the index's locations assume
    let worker = null, ready = false;

    const start = () => {
      if (worker) return;
      worker = new Worker(search.dataset.worker);
      worker.addEventListener('message', ({ data }) => {
        if (data.type === 1) { ready = true; query(); }
        else if (data.type === 3) show(data.data.items);
      });
      fetch(new URL(search.dataset.index, site))
        .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(({ config, docs }) => worker.postMessage({ type: 0, data: { config, docs, options: { suggest: false } } }))
        .catch(() => { meta.textContent = search.dataset.none; });
    };

    const query = () => {
      if (!input.value.trim()) { list.replaceChildren(); meta.textContent = hint; return; }
      if (ready) worker.postMessage({ type: 2, data: input.value });
    };

    const link = (item, cls) => {
      const url = new URL(item.location, site);
      const a = document.createElement('a');
      if (url.pathname === location.pathname) {
        a.href = url.hash || '#';   // here: just scroll, and close
      } else {
        // As the docs do with search.highlight: the page marks the words that matched.
        const terms = Object.keys(item.terms || {}).filter(t => item.terms[t]).join(' ');
        if (terms) url.searchParams.set('h', terms);
        a.href = url.href;
      }
      a.className = cls;
      a.innerHTML = '<span class="r-title"></span>' + (item.text && Object.keys(item.terms || {}).length ? '<span class="r-text"></span>' : '');
      // The index's titles and texts are HTML (mkdocs escapes the docs, docs.py this page) with <mark>s from the worker.
      a.firstChild.innerHTML = item.title;
      if (a.children[1]) a.children[1].innerHTML = item.text;
      return a;
    };

    const show = (groups) => {
      if (!input.value.trim()) return;
      const n = groups.length;
      meta.textContent = n === 0 ? search.dataset.none : n === 1 ? search.dataset.one : search.dataset.many.replace('#', n);
      list.replaceChildren(...groups.map(group => {
        const li = document.createElement('li');
        const page = group.find(item => !item.location.includes('#')) || group[0];
        li.appendChild(link(page, 'r-page'));
        group.filter(item => item !== page).slice(0, 3).forEach(item => li.appendChild(link(item, 'r-section')));
        return li;
      }));
    };

    const isOpen = () => !box.hidden;
    const open = (value) => {
      start();
      box.hidden = false;
      openBtn.setAttribute('aria-expanded', 'true');
      if (typeof value === 'string') input.value = value;
      input.focus();
      input.select();
      query();
    };
    const close = (refocus) => {
      if (!isOpen()) return;
      box.hidden = true;
      openBtn.setAttribute('aria-expanded', 'false');
      if (refocus) openBtn.focus();
    };

    openBtn.addEventListener('click', () => open());
    // Warm the worker up as soon as someone heads for the lens.
    openBtn.addEventListener('pointerenter', start, { once: true });
    openBtn.addEventListener('focus', start, { once: true });
    input.addEventListener('input', query);

    const links = () => Array.from(list.querySelectorAll('a'));
    box.addEventListener('keydown', (e) => {
      const all = links(), at = all.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); close(true); }
      else if (e.key === 'Enter' && e.target === input && all.length) { e.preventDefault(); all[0].click(); }
      else if (e.key === 'ArrowDown' && all.length) { e.preventDefault(); all[Math.min(at + 1, all.length - 1)].focus(); }
      else if (e.key === 'ArrowUp' && at >= 0) { e.preventDefault(); (at === 0 ? input : all[at - 1]).focus(); }
    });
    list.addEventListener('click', (e) => { if (e.target.closest('a[href^="#"]')) close(false); });
    document.addEventListener('pointerdown', (e) => { if (isOpen() && !search.contains(e.target)) close(false); });
    search.addEventListener('focusout', (e) => { if (e.relatedTarget && !search.contains(e.relatedTarget)) close(false); });

    // The docs' shortcuts: f, s or / opens search, wherever the focus isn't already typing.
    document.addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || isOpen()) return;
      if (e.target.closest && e.target.closest('input, textarea, select, [contenteditable]')) return;
      if (e.key === 'f' || e.key === 's' || e.key === '/') { e.preventDefault(); open(); }
    });

    // Shared search links (the docs' search.share): ?q=words opens the search on them.
    const params = new URLSearchParams(location.search);
    if (params.has('q')) {
      open(params.get('q'));
      params.delete('q');
      history.replaceState(history.state, '', location.pathname + (params.size ? '?' + params : '') + location.hash);
    }
  }

  /* ---------- Language picker (the inline scripts pick the stored or OS language on load) ---------- */
  // The other language has different heights, so a reload restoring the same pixel offset lands
  // elsewhere. Remember the section on screen and how far into it the reader is instead.
  const langSelect = document.getElementById('lang-select');
  const landmarks = () => Array.from(document.querySelectorAll('main > section, footer'));
  langSelect.addEventListener('change', () => {
    try { localStorage.setItem('lang', langSelect.value); } catch (e) { /* private mode: session-only */ }
    const top = nav.offsetHeight;
    const marks = landmarks();
    const at = marks.find(el => el.getBoundingClientRect().bottom > top);
    if (at) {
      const r = at.getBoundingClientRect();
      try { sessionStorage.setItem('lang-at', JSON.stringify([marks.indexOf(at), (top - r.top) / r.height])); } catch (e) {}
      history.scrollRestoration = 'manual';
    }
    location.reload();   // same URL, same #anchor: only the words change
  });

  let langAt = null;
  try { langAt = JSON.parse(sessionStorage.getItem('lang-at')); sessionStorage.removeItem('lang-at'); } catch (e) {}
  if (langAt) {
    window.addEventListener('load', () => { history.scrollRestoration = 'auto'; });
    const at = landmarks()[langAt[0]];
    const restore = () => window.scrollTo(0, at.getBoundingClientRect().top + window.scrollY
                                             - nav.offsetHeight + langAt[1] * at.offsetHeight);
    if (at) {
      restore();
      // The web fonts change line heights once they arrive.
      if (document.fonts) document.fonts.ready.then(restore);
    }
  }

  /* ---------- Scroll reveal ---------- */
  const items = document.querySelectorAll('.reveal');
  if (reduced || !('IntersectionObserver' in window)) {
    items.forEach(el => el.classList.add('shown'));
  } else {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e, i) => {
        if (!e.isIntersecting) return;
        setTimeout(() => e.target.classList.add('shown'), Math.min(i * 70, 280));
        io.unobserve(e.target);
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    items.forEach(el => io.observe(el));
  }

  /* ---------- Code tabs (each tab has an anchor at the section top: #use-remote & co) ---------- */
  const tabs = Array.from(document.querySelectorAll('.tab'));
  const panels = Array.from(document.querySelectorAll('.panel'));

  const activate = (id, updateHash) => {
    const tab = tabs.find(t => t.dataset.anchor === id);
    if (!tab) return false;
    tabs.forEach(t => {
      const on = t === tab;
      t.classList.toggle('active', on);
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.setAttribute('tabindex', on ? '0' : '-1');
    });
    panels.forEach(p => p.classList.toggle('hidden', p.id !== tab.dataset.panel));
    if (updateHash && history.replaceState) {
      // replaceState, not location.hash: no scroll jump and no history spam per tab click.
      history.replaceState(null, '', '#' + tab.dataset.anchor);
    }
    return true;
  };

  tabs.forEach(t => t.addEventListener('click', () => activate(t.dataset.anchor, true)));

  // Arrow keys move between tabs, per the ARIA tabs pattern.
  tabs.forEach((t, i) => t.addEventListener('keydown', (e) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = tabs[(i + step + tabs.length) % tabs.length];
    activate(next.dataset.anchor, true);
    next.focus();
  }));

  // Scrolling to the section is the browser's own anchor jump; this only opens it.
  const openFromHash = () => {
    let id = '';
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { return false; }
    return activate(id);
  };

  if (!openFromHash()) {
    const initial = tabs.find(t => t.classList.contains('active')) || tabs[0];
    if (initial) activate(initial.dataset.anchor);
  }
  window.addEventListener('hashchange', openFromHash);

  /* ---------- Copy buttons ---------- */
  const flash = (btn, label) => {
    const span = btn.querySelector('span');
    const icon = btn.querySelector('[data-lucide], svg');
    if (span) { const old = span.textContent; span.textContent = label; setTimeout(() => span.textContent = old, 1600); }
    if (icon) { icon.classList.add('flash'); setTimeout(() => icon.classList.remove('flash'), 1600); }
  };
  document.querySelectorAll('.copy').forEach(btn => {
    btn.addEventListener('click', () => {
      const panel = btn.parentElement.querySelector('.panel:not(.hidden)');
      if (!panel) return;
      navigator.clipboard.writeText(panel.innerText.trim()).then(() => flash(btn, btn.dataset.copied));
    });
  });
  document.querySelectorAll('.copy-inline').forEach(btn => {
    btn.addEventListener('click', () => {
      navigator.clipboard.writeText(btn.dataset.copy).then(() => flash(btn, btn.dataset.copied));
    });
  });

  /* ---------- Pricing: billing toggle ---------- */
  const toggle = document.getElementById('billing-toggle');
  const notes = document.querySelectorAll('.annual-note');
  const prices = document.querySelectorAll('[data-price-monthly]');
  const lblM = document.getElementById('lbl-monthly');
  const lblA = document.getElementById('lbl-annual');
  let annual = false;
  if (toggle) toggle.addEventListener('click', () => {
    annual = !annual;
    toggle.setAttribute('aria-checked', annual ? 'true' : 'false');
    toggle.classList.toggle('on', annual);
    prices.forEach(el => { el.textContent = annual ? el.dataset.priceAnnual : el.dataset.priceMonthly; });
    notes.forEach(n => n.classList.toggle('hidden', !annual));
    lblM.classList.toggle('dim', annual);
    lblA.classList.toggle('dim', !annual);
  });

  /* ---------- Hero: build log replay ---------- */
  const term = document.getElementById('term');
  const hits = document.getElementById('stat-hits');
  const rate = document.getElementById('stat-rate');
  const time = document.getElementById('stat-time');

  // Every entry is [seconds after launch, kind, text], straight out of a recorded
  // `cargo green install` (see record.py). The replay is scheduled against a wall
  // clock rather than a per-line delay, so what you watch is the speed it really ran:
  // the long pause while cargo resolves, then 332 crates landing in bursts.
  const CG = window.CG || { lines: [], crates: 0, wall: 0 };
  const L = CG.lines;

  const span = (cls, text) => {
    const s = document.createElement('span');
    if (cls) s.className = cls;
    s.textContent = text;
    return s;
  };

  // "cargo green" shows its green in green, as everywhere on the page (build.py's green_words()).
  const GREEN = /(^|[^\w-])(cargo\s+)(green)(?![\w-])/g;
  const greenText = (el, text) => {
    el.replaceChildren();
    let last = 0;
    for (const m of text.matchAll(GREEN)) {
      const at = m.index + m[1].length + m[2].length;
      el.append(text.slice(last, at), span('cg', 'green'));
      last = at + 5;
    }
    el.append(text.slice(last));
    return el;
  };

  // Once the replay is over, the prompt comes back and the same command is typed
  // again, key by key, as if someone were about to run it a second time. The fresh
  // target dir only mattered for the recording, so it isn't retyped.
  const command = ((L.find(([, k]) => k === 'cmd') || [])[2] || '')
    .replace(/^\$ /, '').replace('CARGO_TARGET_DIR=$(mktemp -d) ', '');
  const prompt = document.createElement('div');
  prompt.className = 'term-line whitespace-pre in';
  const typed = document.createElement('span');
  prompt.append(span('ansi-dim', '$ '), typed, span('caret', ''));

  // Cargo prints its status verb in bold green and the rest of the line in the
  // terminal's default foreground; the replay reproduces exactly that, so the
  // panel reads like the output people already know.
  const STATUS = /^(\s*)([A-Z][A-Za-z-]*)([\s\S]*)$/;

  const lineNode = (kind, text, shown) => {
    const d = document.createElement('div');
    d.className = 'term-line whitespace-pre' + (kind === 'dim' ? ' ansi-dim' : '') + (shown ? ' in' : '');
    if (!text) { d.textContent = '\u00A0'; return d; }
    if (kind === 'cmd') {
      d.appendChild(span('ansi-dim', '$ '));
      d.appendChild(greenText(span('', ''), text.replace(/^\$ /, '')));
      return d;
    }
    const m = (kind === 'hit' || kind === 'ok' || kind === 'run') && STATUS.exec(text);
    if (!m) { d.textContent = text; return d; }
    d.appendChild(span('', m[1]));
    d.appendChild(span('ansi-green', m[2]));
    d.appendChild(span('', m[3]));
    return d;
  };

  // One decimal, with the page language's decimal separator (12.5 or 12,5).
  const oneDecimal = new Intl.NumberFormat(document.documentElement.lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const setStats = (crates, elapsed) => {
    hits.textContent = String(crates);
    rate.textContent = oneDecimal.format(CG.crates > 0 ? crates / CG.crates * 100 : 0);
    time.textContent = oneDecimal.format(elapsed);
  };
  setStats(0, 0);

  // Hand the panel over to the visitor: scrollable, like a terminal's scrollback.
  function finish() {
    term.classList.add('done');
    term.appendChild(prompt);
    term.scrollTop = term.scrollHeight;
  }

  function typeCommand() {
    let n = 0;
    const key = () => {
      greenText(typed, command.slice(0, ++n));
      if (n < command.length) setTimeout(key, 45 + Math.random() * 90);
    };
    setTimeout(key, 700);
  }

  function renderAll() {
    term.innerHTML = '';
    L.forEach(([, k, t]) => term.appendChild(lineNode(k, t, true)));
    setStats(CG.crates, CG.wall);
    greenText(typed, command);
    finish();
  }

  // The replay's clock only runs on frames the visitor can see. Browsers throttle
  // hidden tabs (Firefox keeps firing frames there, just slower), so measuring from a
  // start time would have a background tab play the whole build unseen, and show it
  // already over, scrolled to the end, once looked at. Each frame advances the clock by
  // at most MAX_STEP: a hidden tab or a stalled frame pauses the replay instead.
  const MAX_STEP = 0.5;

  function play() {
    term.innerHTML = '';
    let last = null, elapsed = 0;
    let i = 0, crates = 0;

    const frame = (now) => {
      if (document.hidden) { last = null; requestAnimationFrame(frame); return; }
      if (last !== null) elapsed += Math.min((now - last) / 1000, MAX_STEP);
      last = now;

      // Several crates can share a timestamp; emit every line that is now due.
      while (i < L.length && L[i][0] <= elapsed) {
        const [, k, t] = L[i];
        const d = lineNode(k, t, false);
        term.appendChild(d);
        requestAnimationFrame(() => d.classList.add('in'));
        if (k === 'hit') crates += 1;
        i += 1;
      }

      setStats(crates, Math.min(elapsed, CG.wall));
      term.scrollTop = term.scrollHeight;   // stay pinned to the newest line

      if (i < L.length || elapsed < CG.wall) {
        requestAnimationFrame(frame);
      } else {
        finish();
        typeCommand();
      }
    };
    requestAnimationFrame(frame);
  }

  if (reduced) {
    renderAll();
  } else {
    // Start the replay once, when the hero is on screen in a tab that is being looked at.
    let played = false, onScreen = false;
    const start = () => {
      if (played || !onScreen || document.hidden) return;
      played = true;
      setTimeout(play, 350);
    };
    const heroObs = new IntersectionObserver((entries) => {
      entries.forEach(e => { onScreen = e.isIntersecting; });
      start();
    }, { threshold: 0.25 });
    heroObs.observe(term);
    document.addEventListener('visibilitychange', start);
  }
})();
