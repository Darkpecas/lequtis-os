'use strict';
(function () {
  var TABS = ['today', 'memory', 'evidence', 'status'];
  var TITLES = { today: 'Today', memory: 'Memory', evidence: 'Evidence', status: 'Status' };
  var ENDPOINTS = { today: '/api/today', evidence: '/api/evidence', status: '/api/status' };
  var token = safe(function () { return sessionStorage.getItem('lq_token'); });
  var current = 'today';
  var searchTimer = null;
  var $ = function (id) { return document.getElementById(id); };

  function safe(fn) { try { return fn(); } catch (e) { return null; } }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function when(iso) {
    var d = new Date(iso);
    return isNaN(d) ? String(iso || '') : d.toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  }
  function card(cls) { return el('div', 'card' + (cls ? ' ' + cls : '')); }
  function empty(msg) { return el('div', 'empty', msg); }

  // ---- network, with an in-session snapshot for dropped connections ----
  function cacheGet(path) { return safe(function () { return JSON.parse(sessionStorage.getItem('lq_c:' + path)); }); }
  function cachePut(path, data) { safe(function () { sessionStorage.setItem('lq_c:' + path, JSON.stringify({ at: Date.now(), data: data })); }); }

  function api(path) {
    return fetch(path, { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store' }).then(function (r) {
      if (r.status === 401) { lock('Session ended. Enter your PIN.'); throw new Error('auth'); }
      if (!r.ok) throw new Error('http ' + r.status);
      return r.json();
    }).then(function (data) {
      cachePut(path, data);
      setStale(false, Date.now());
      return data;
    }).catch(function (err) {
      if (err.message === 'auth') throw err;
      var c = cacheGet(path);
      if (c) { setStale(true, c.at); return c.data; }
      throw err;
    });
  }
  function setStale(stale, at) {
    $('updated').textContent = (stale ? 'Offline · ' : 'Updated ') + new Date(at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    var b = $('banner');
    b.hidden = !stale;
    b.textContent = stale ? 'Can’t reach LeQutis. Showing the last saved view.' : '';
  }

  // ---- lock screen ----
  function lock(note) {
    token = null;
    safe(function () { sessionStorage.clear(); });
    $('app').hidden = true;
    $('lock').hidden = false;
    $('lock-note').textContent = note || 'Enter your PIN';
    $('pin-input').value = '';
  }
  function unlock() {
    $('lock').hidden = true;
    $('app').hidden = false;
    show(current);
  }
  $('pin-form').addEventListener('submit', function (e) {
    e.preventDefault();
    var err = $('pin-error');
    err.hidden = true;
    fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: $('pin-input').value }) })
      .then(function (r) { return r.json().then(function (b) { return { s: r.status, b: b }; }); })
      .then(function (res) {
        if (res.s === 200) {
          token = res.b.token;
          safe(function () { sessionStorage.setItem('lq_token', token); });
          unlock();
        } else {
          err.textContent = res.s === 429 ? 'Too many tries. Wait 5 minutes.' : 'Wrong PIN.';
          err.hidden = false;
          $('pin-input').value = '';
        }
      })
      .catch(function () {
        err.textContent = 'Can’t reach LeQutis. Check your connection.';
        err.hidden = false;
      });
  });

  // ---- views ----
  function show(tab) {
    current = tab;
    $('title').textContent = TITLES[tab];
    TABS.forEach(function (t) {
      $('view-' + t).hidden = t !== tab;
      var b = document.querySelector('[data-tab="' + t + '"]');
      if (t === tab) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
    refresh();
  }
  function refresh() {
    if (current === 'memory') { return search(); }
    return api(ENDPOINTS[current]).then(function (d) { render[current](d); }).catch(failed);
  }
  function failed(err) {
    if (err && err.message === 'auth') return;
    var v = $('view-' + current);
    v.replaceChildren(empty('Can’t reach LeQutis right now. Pull down to retry.'));
  }

  var render = {
    today: function (d) {
      var v = $('view-today'); v.replaceChildren();
      if (d.next_action) {
        v.appendChild(el('h2', null, 'Next action'));
        var c = card('hero'); c.appendChild(el('div', 'title', d.next_action.title));
        c.appendChild(el('div', 'muted', 'Priority ' + d.next_action.priority)); v.appendChild(c);
      }
      v.appendChild(el('h2', null, 'Agenda'));
      if (!d.agenda.length) v.appendChild(empty('Nothing on the agenda yet.'));
      d.agenda.forEach(function (a) {
        var c = card(), r = el('div', 'row');
        r.appendChild(el('span', 'title', a.title)); r.appendChild(el('span', 'pill', a.status));
        c.appendChild(r); c.appendChild(el('div', 'muted', 'Priority ' + a.priority + ' · ' + when(a.updated)));
        v.appendChild(c);
      });
      v.appendChild(el('h2', null, 'Open gates'));
      if (!d.gates.length) v.appendChild(empty('No open gates.'));
      d.gates.forEach(function (g) {
        var c = card(), r = el('div', 'row');
        r.appendChild(el('span', 'title', g.title || g.name || g.id || 'Gate'));
        r.appendChild(el('span', 'pill warn', g.status)); c.appendChild(r); v.appendChild(c);
      });
    },
    evidence: function (d) {
      var v = $('view-evidence'); v.replaceChildren();
      var c = card(), r = el('div', 'row');
      r.appendChild(el('span', 'title', 'Audit chain'));
      var ok = d.chain && d.chain.ok;
      var badge = el('span', 'pill ' + (ok ? 'ok' : 'bad'), ok ? 'verified ✓' : 'BROKEN ✗');
      badge.id = 'chain-badge'; r.appendChild(badge); c.appendChild(r);
      c.appendChild(el('div', 'muted', d.chain.count + ' events' + (ok ? '' : ' · broken at #' + d.chain.broken_at)));
      v.appendChild(c);
      v.appendChild(el('h2', null, 'Latest events'));
      if (!d.events.length) v.appendChild(empty('No events yet.'));
      d.events.forEach(function (e) {
        var c = card(), r = el('div', 'row');
        r.appendChild(el('span', 'title', e.event_type)); r.appendChild(el('span', 'muted', when(e.ts)));
        c.appendChild(r); c.appendChild(el('div', 'mono', String(e.payload).slice(0, 140))); v.appendChild(c);
      });
    },
    status: function (d) {
      var v = $('view-status'); v.replaceChildren();
      if (!d.initialised) { v.appendChild(card()).appendChild(el('div', 'title', 'No kernel state yet. Run `python3 core/lequtis.py init`.')); return; }
      [['Memory items', d.memory], ['Open agenda', d.open_agenda], ['Events', d.events],
       ['Last heartbeat', d.last_heartbeat ? when(d.last_heartbeat) : 'none'],
       ['Last loop run', d.last_loop_run ? d.last_loop_run.status + ' · ' + when(d.last_loop_run.updated) : 'none']]
        .forEach(function (kv) {
          var c = card(), r = el('div', 'row');
          r.appendChild(el('span', null, kv[0])); r.appendChild(el('span', 'title', kv[1])); c.appendChild(r); v.appendChild(c);
        });
    }
  };

  function search() {
    var q = $('memory-q').value.trim(), box = $('memory-results');
    if (!q) { box.replaceChildren(empty('Search what LeQutis remembers.')); return Promise.resolve(); }
    return api('/api/memory?q=' + encodeURIComponent(q)).then(function (d) {
      box.replaceChildren();
      if (!d.results.length) box.appendChild(empty('Nothing found.'));
      d.results.forEach(function (m) {
        var c = card(); c.appendChild(el('div', null, m.content));
        c.appendChild(el('div', 'muted', m.kind + ' · ' + when(m.created))); box.appendChild(c);
      });
    }).catch(failed);
  }
  $('memory-q').addEventListener('input', function () {
    clearTimeout(searchTimer); searchTimer = setTimeout(search, 250);
  });

  // ---- chrome ----
  TABS.forEach(function (t) {
    document.querySelector('[data-tab="' + t + '"]').addEventListener('click', function () { show(t); });
  });
  $('refresh').addEventListener('click', refresh);
  var startY = null;
  document.addEventListener('touchstart', function (e) { startY = window.scrollY === 0 ? e.touches[0].clientY : null; }, { passive: true });
  document.addEventListener('touchend', function (e) {
    if (startY !== null && e.changedTouches[0].clientY - startY > 80) refresh();
    startY = null;
  }, { passive: true });
  setInterval(function () { if (token && !document.hidden) refresh(); }, 60000);

  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(function () {});
  if (token) unlock(); else lock();
})();
