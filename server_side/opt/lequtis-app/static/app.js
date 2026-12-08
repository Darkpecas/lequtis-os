const $ = (id) => document.getElementById(id);

const AUTOPLAY_KEY = "lequtis-voice-autoplay";
const ORB_POS_KEY = "lequtis-orb-position";
const POLL_IDLE_MS = 3000;
const POLL_HOT_MS = 1500;
const CHAT_TIMEOUT_MS = 120000;

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { hour12: false });
}

function fmtClock(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hour12: false });
}

function setBadge(ok, text) {
  const b = $("healthBadge");
  b.classList.remove("ok", "bad", "loading");
  b.classList.add(ok === true ? "ok" : ok === false ? "bad" : "loading");
  b.textContent = text;
  b.title = ok === true ? "healthy" : ok === false ? "unhealthy" : "loading";
}

/* ---------- Presence state (kernel + speaking) ---------- */
let lastHealthy = null;
let lastPending = 0;
let lastEventSeq = null;
let flareTimer = null;
let speaking = false;

function updatePresence() {
  const p = $("presence");
  const st = $("presenceState");
  if (!p || !st) return;
  const pending = lastPending || 0;
  const unhealthy = lastHealthy === false;
  const calm = lastHealthy === true && pending === 0;
  const urgent = unhealthy && pending > 0;
  const thinkingNow = typeof thinking !== "undefined" && thinking && !speaking;
  const recNow = typeof micState !== "undefined" && micState === "recording";
  const sttNow = typeof micState !== "undefined" && micState === "transcribing";
  p.classList.toggle("is-recording", recNow);
  p.classList.toggle("is-transcribing", sttNow);
  p.classList.toggle("is-calm", !speaking && !thinkingNow && calm);
  p.classList.toggle("is-alert", !speaking && !thinkingNow && lastHealthy !== null && !calm);
  p.classList.toggle("is-urgent", !speaking && !thinkingNow && urgent);
  p.classList.toggle("is-speaking", speaking);
  p.classList.toggle("is-thinking", thinkingNow);
  let label;
  let cls;
  let detail;
  if (recNow) {
    label = "listening… tap to send";
    detail = "listening. Tap again to send";
    cls = "recording";
  } else if (sttNow) {
    label = "transcribing…";
    detail = "transcribing your voice";
    cls = "speaking";
  } else if (micNoteText) {
    label = micNoteText;
    detail = micNoteText;
    cls = "alert";
  } else if (speaking) {
    label = "speaking…";
    detail = "speaking";
    cls = "speaking";
  } else if (thinkingNow) {
    label = "thinking…";
    detail = "thinking";
    cls = "speaking";
  } else if (lastHealthy === null) {
    label = "connecting…";
    detail = "connecting";
    cls = "loading";
  } else if (calm) {
    label = "calm";
    detail = "calm · healthy, nothing pending";
    cls = "calm";
  } else if (urgent) {
    label = "action needed";
    detail = "action needed · unhealthy + " + pending + " pending";
    cls = "urgent";
  } else if (unhealthy) {
    label = "unhealthy";
    detail = "attention · kernel unhealthy";
    cls = "alert";
  } else {
    label = pending + " pending";
    detail = "attention · " + pending + " pending approval" + (pending === 1 ? "" : "s");
    cls = "alert";
  }
  st.textContent = label;
  st.className = "hero-state " + cls;
  p.setAttribute("aria-label", "LeQutis: " + detail + ". Tap to talk; long-press to turn voice replies on or off.");
}

function flarePresence() {
  const p = $("presence");
  if (!p) return;
  p.classList.remove("is-flare");
  void p.offsetWidth;
  p.classList.add("is-flare");
  if (flareTimer) clearTimeout(flareTimer);
  flareTimer = setTimeout(() => p.classList.remove("is-flare"), 1400);
}

function setSpeaking(on) {
  speaking = !!on;
  updatePresence();
}

async function fetchJson(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(res.status + " " + res.statusText);
  return res.json();
}

async function loadStatus() {
  try {
    const s = await fetchJson("/api/status");
    $("k-commit").textContent = s.kernel_commit || "—";
    $("k-chain").textContent = s.chain_ok ? "verified" : "FAILED";
    $("k-chain").className = s.chain_ok ? "ok" : "bad";
    $("k-tip").textContent = s.status?.event_chain?.tip?.slice(0, 16) + "…" || "—";
    $("k-events").textContent = s.status?.events ?? s.status?.event_chain?.count ?? "—";
    $("k-written").textContent = fmtTime(s.written_utc);
    $("k-dirty").textContent = s.checkout_dirty ? "dirty" : "clean";
    $("k-dirty").className = s.checkout_dirty ? "bad" : "ok";
    $("k-healthy").textContent = s.healthy ? "healthy" : "unhealthy";
    $("k-healthy").className = s.healthy ? "ok" : "bad";
    setBadge(s.healthy, s.healthy ? "✓" : "✗");
    $("statusNote").textContent =
      "Source: status.json written " + fmtTime(s.written_utc) +
      " · chain " + (s.chain_ok ? "ok" : "broken") +
      " · checkout " + (s.checkout_dirty ? "dirty (canonical_approval.py untracked)" : "clean");
    lastHealthy = s.healthy;
    updatePresence();
  } catch (e) {
    $("statusNote").textContent = "Status read failed: " + e.message;
    setBadge(null, "?");
    lastHealthy = null;
    updatePresence();
  }
}

async function loadPending() {
  try {
    const p = await fetchJson("/api/pending");
    const list = $("pendingList");
    list.innerHTML = "";
    if (!p.pending || p.pending.length === 0) {
      list.innerHTML = '<li class="muted">No items awaiting approval</li>';
    } else {
      for (const item of p.pending) {
        const li = document.createElement("li");
        li.innerHTML =
          '<span class="title">' + escapeHtml(item.title || item.id) + "</span>" +
          '<span class="tag awaiting">awaiting</span>' +
          '<span class="meta">' + item.id.slice(0, 8) + " · " + fmtTime(item.created) + "</span>";
        list.appendChild(li);
      }
    }
    $("pendingNote").textContent =
      p.count + " pending · approvals stay on phone /lq_approve /lq_reject";
    lastPending = p.count || 0;
    updatePresence();
  } catch (e) {
    $("pendingNote").textContent = "Pending read failed: " + e.message;
  }
}

async function loadEvents() {
  try {
    const e = await fetchJson("/api/events?limit=20");
    const seq = e.events && e.events.length ? e.events[0].seq : null;
    if (seq !== null && lastEventSeq !== null && seq !== lastEventSeq) {
      flarePresence();
    }
    if (seq !== null) lastEventSeq = seq;
    const list = $("eventsList");
    list.innerHTML = "";
    for (const ev of e.events) {
      const li = document.createElement("li");
      li.innerHTML =
        '<span class="title">#' + ev.seq + " " + escapeHtml(ev.event_type) + "</span>" +
        '<span class="meta">' + fmtTime(ev.ts) + " · " + escapeHtml(ev.payload_summary) + "</span>";
      list.appendChild(li);
    }
    $("eventsNote").textContent =
      e.count + " of latest events · chain tip " + (e.events[0]?.seq ?? "—");
  } catch (err) {
    $("eventsNote").textContent = "Events read failed: " + err.message;
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

function safeMdUrl(url) {
  const u = String(url || "").trim();
  if (!u || /[\s<>"'`]/.test(u)) return null;
  if (!/^https?:\/\//i.test(u)) return null;
  try {
    const parsed = new URL(u);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.href;
  } catch (e) {
    return null;
  }
}

function renderMarkdown(raw) {
  const holds = [];
  const hold = (html, block) => {
    const key = "@@LQMD" + (block ? "B" : "I") + holds.length + "@@";
    holds.push(html);
    return key;
  };

  let s = String(raw ?? "");

  s = s.replace(/```[^\n`]*\n?([\s\S]*?)```/g, (_, code) =>
    hold("<pre class=\"md-pre\"><code>" + escapeHtml(String(code).replace(/\n$/, "")) + "</code></pre>", true)
  );

  s = s.replace(/`([^`\n]+)`/g, (_, code) =>
    hold("<code>" + escapeHtml(code) + "</code>", false)
  );

  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, url) => {
    const href = safeMdUrl(url);
    if (!href) return m;
    return hold(
      "<a href=\"" + escapeHtml(href) + "\" rel=\"noopener noreferrer\" target=\"_blank\">" +
        escapeHtml(label) + "</a>",
      false
    );
  });

  s = escapeHtml(s);

  s = s.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  s = s.replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
  s = s.replace(/(^|[\s(])_([^_\n]+)_(?=[\s).,!?;:]|$)/g, "$1<em>$2</em>");

  const lines = s.split("\n");
  const html = [];
  let i = 0;
  const isBlockHold = (line) => /^@@LQMDB\d+@@$/.test(line.trim());
  const isHeading = (line) => /^(#{1,6})[ \t]+(.+)$/.test(line);
  const isUl = (line) => /^(?:[-*])[ \t]+/.test(line);
  const isOl = (line) => /^\d+\.[ \t]+/.test(line);

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === "") { i++; continue; }
    if (isBlockHold(line)) {
      html.push(line.trim());
      i++;
      continue;
    }
    const hm = /^(#{1,6})[ \t]+(.+)$/.exec(line);
    if (hm) {
      const n = Math.min(hm[1].length, 6);
      html.push("<h" + n + ">" + hm[2] + "</h" + n + ">");
      i++;
      continue;
    }
    if (isUl(line)) {
      const items = [];
      while (i < lines.length) {
        const m = /^(?:[-*])[ \t]+(.+)$/.exec(lines[i]);
        if (!m) break;
        items.push("<li>" + m[1] + "</li>");
        i++;
      }
      html.push("<ul>" + items.join("") + "</ul>");
      continue;
    }
    if (isOl(line)) {
      const items = [];
      while (i < lines.length) {
        const m = /^\d+\.[ \t]+(.+)$/.exec(lines[i]);
        if (!m) break;
        items.push("<li>" + m[1] + "</li>");
        i++;
      }
      html.push("<ol>" + items.join("") + "</ol>");
      continue;
    }
    const buf = [line];
    i++;
    while (i < lines.length) {
      const nxt = lines[i];
      if (nxt.trim() === "" || isBlockHold(nxt) || isHeading(nxt) || isUl(nxt) || isOl(nxt)) break;
      buf.push(nxt);
      i++;
    }
    html.push("<p>" + buf.join("<br>") + "</p>");
  }

  return html.join("").replace(/@@LQMD[BI](\d+)@@/g, (_, n) => holds[Number(n)] || "");
}

/* ---------- Channels + voice ---------- */
const platformLabel = { app: "App", whatsapp: "WhatsApp", telegram: "Telegram" };

let conversations = [];
let activePlatform = null;
let feeds = {}; // platform -> { sessionId, messages, latestId, oldestId }
let pollTimer = null;
let player = null;
let playingId = null;
let audioUnlocked = false;
let autoplayOn = true;
let lastAutoPlayedId = null;
let knownAssistantIds = new Set();
let firstFeedLoaded = false;
let expandedMessageIds = new Set();
let thinking = false;
let pendingUserText = null;

function loadAutoplayPref() {
  const v = localStorage.getItem(AUTOPLAY_KEY);
  autoplayOn = v === null ? true : v === "1";
  const el = $("autoplayToggle");
  if (el) el.checked = autoplayOn;
}

function saveAutoplayPref() {
  localStorage.setItem(AUTOPLAY_KEY, autoplayOn ? "1" : "0");
}

function showUnlockBanner(show) {
  const el = $("audioUnlock");
  if (!el) return;
  el.hidden = !show;
}

function unlockAudio() {
  if (audioUnlocked) return true;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx) {
      const ctx = new Ctx();
      const buf = ctx.createBuffer(1, 1, 22050);
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.connect(ctx.destination);
      src.start(0);
      ctx.resume();
    }
    if (!player) player = new Audio();
    player.muted = true;
    const p = player.play();
    if (p && p.catch) p.catch(() => {});
    player.pause();
    player.muted = false;
    audioUnlocked = true;
    // Hide the banner after the tap finishes, so the layout shift cannot steal the tap.
    setTimeout(() => { if (audioUnlocked) showUnlockBanner(false); }, 450);
    return true;
  } catch (e) {
    showUnlockBanner(autoplayOn);
    return false;
  }
}

function bindUnlockGestures() {
  const once = () => {
    unlockAudio();
    if (autoplayOn) maybeAutoplay();
  };
  document.addEventListener("pointerdown", once, { once: true, passive: true });
  document.addEventListener("touchend", once, { once: true, passive: true });
  document.addEventListener("click", once, { once: true });
  const banner = $("audioUnlock");
  if (banner) {
    banner.addEventListener("click", (e) => {
      e.preventDefault();
      unlockAudio();
      playLatest({ force: true });
    });
  }
}

function connectionNote(c) {
  if (!c) return "unknown";
  const st = c.state || "unknown";
  if (st === "connected") return "connected";
  if (c.detail) return st + " · " + c.detail;
  return st;
}

let tabsHtmlCache = "";
let tabsBound = false;

function selectTab(platform) {
  activePlatform = platform;
  renderTabs();
  renderFeed();
  if (platform === "activity") {
    const f = $("channelFeed");
    if (f) f.scrollTop = 0;
    loadActivity().then(() => { const f2 = $("channelFeed"); if (f2) f2.scrollTop = 0; });
  }
}

function renderTabs() {
  const tabs = $("channelTabs");
  if (!tabsBound) {
    tabsBound = true;
    // One delegated listener; buttons are only rebuilt when their content changes,
    // so a tap is never lost to a background re-render.
    tabs.addEventListener("click", (e) => {
      const btn = e.target.closest && e.target.closest("button[data-platform]");
      if (btn) selectTab(btn.dataset.platform);
    });
  }
  let html = "";
  for (const conv of conversations) {
    const on = conv.platform === activePlatform;
    const conn = (conv.connection && conv.connection.state) || "unknown";
    html += '<button type="button" role="tab" data-platform="' + escapeHtml(conv.platform) + '" class="channel-tab' + (on ? " is-active" : "") +
      '" aria-selected="' + (on ? "true" : "false") + '"><span class="channel-tab__name">' +
      escapeHtml(platformLabel[conv.platform] || conv.platform) + '</span><span class="channel-tab__state ' +
      ((conn === "connected" || conn === "ready") ? "ok" : "warn") + '">' + escapeHtml(conn) + "</span></button>";
  }
  const onA = activePlatform === "activity";
  const ideasTxt = activity && activity.ideas ? (activity.ideas.sent_today + "/" + activity.ideas.cap + " ideas") : "her own work";
  html += '<button type="button" role="tab" data-platform="activity" class="channel-tab is-activity' + (onA ? " is-active" : "") +
    '" aria-selected="' + (onA ? "true" : "false") + '"><span class="channel-tab__name">Activity</span><span class="channel-tab__state">' +
    escapeHtml(ideasTxt) + "</span></button>";
  if (html !== tabsHtmlCache) {
    tabsHtmlCache = html;
    tabs.innerHTML = html;
  }
}

function renderFeed() {
  const feed = $("channelFeed");
  const note = $("channelNote");
  if (activePlatform === "activity") {
    renderActivity(feed, note);
    return;
  }
  const conv = conversations.find((c) => c.platform === activePlatform);
  if (!conv) {
    feed.innerHTML = "";
    note.textContent = "No channels yet.";
    return;
  }
  const data = feeds[conv.platform];
  feed.innerHTML = "";
  if (!conv.id) {
    note.textContent = platformLabel[conv.platform] + " has no session yet · " + connectionNote(conv.connection);
    return;
  }
  const msgs = (data && data.messages) || [];
  if (data && data.oldestId && msgs.length >= 40) {
    const more = document.createElement("button");
    more.type = "button";
    more.className = "load-earlier";
    more.textContent = "Load earlier";
    more.addEventListener("click", () => loadEarlier(conv));
    feed.appendChild(more);
  }
  for (const m of msgs) {
    feed.appendChild(bubbleEl(m, conv.platform));
  }
  if (conv.platform === "app" && pendingUserText) {
    const already = msgs.some((m) => m.role === "user" && m.text === pendingUserText);
    if (!already) {
      feed.appendChild(bubbleEl({
        id: "pending-user",
        role: "user",
        text: pendingUserText,
        ts: null,
        has_audio: false
      }, "app"));
    }
  }
  if (conv.platform === "app" && thinking) {
    const think = document.createElement("div");
    think.className = "bubble bubble--thinking";
    think.id = "thinkingBubble";
    think.innerHTML = '<div class="bubble-meta">LeQutis</div><div class="bubble-text">thinking…</div>';
    feed.appendChild(think);
  }
  clampLongBubbles(feed);
  const name = conv.name ? " · " + conv.name : "";
  note.textContent =
    platformLabel[conv.platform] + name +
    " · " + connectionNote(conv.connection) +
    " · " + msgs.length + " shown" +
    (conv.open ? "" : " · session ended");
  // keep the latest message in view on first paint / new arrivals
  if (msgs.length) {
    const last = feed.lastElementChild;
    if (last) last.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}

function bubbleEl(m, platform) {
  const div = document.createElement("div");
  const failed = m.kind === "failed_turn";
  div.className = "bubble bubble--" + (failed ? "failed" : m.role) + (playingId === m.id ? " is-playing" : "");
  div.dataset.id = String(m.id);
  const who = m.role === "user" ? "You" : "LeQutis";
  const row = document.createElement("div");
  row.className = "bubble-meta-row";
  const meta = document.createElement("div");
  meta.className = "bubble-meta";
  meta.textContent = who + " · " + (fmtClock(m.ts) || "") + (failed ? " · did not complete" : "");
  row.appendChild(meta);
  if (m.has_audio) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "play-btn";
    btn.setAttribute("aria-label", playingId === m.id ? "Stop voice" : "Play voice");
    btn.textContent = playingId === m.id ? "■" : "▶";
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      unlockAudio();
      if (playingId === m.id) stopAudio();
      else playMessage(m.id, { fromTap: true });
    });
    row.appendChild(btn);
  }
  const text = document.createElement("div");
  text.className = "bubble-text";
  const raw = m.text || (failed ? "This turn did not complete." : "");
  text.innerHTML = renderMarkdown(raw);
  div.appendChild(row);
  div.appendChild(text);
  return div;
}

function clampLongBubbles(feed) {
  feed.querySelectorAll(".bubble-text").forEach((el) => {
    const bubble = el.closest(".bubble");
    const id = bubble && bubble.dataset.id;
    const lineH = parseFloat(getComputedStyle(el).lineHeight) || 22;
    const maxH = lineH * 8;
    if (el.scrollHeight <= maxH + 8) return;
    let more = bubble.querySelector(".bubble-more");
    if (!more) {
      more = document.createElement("button");
      more.type = "button";
      more.className = "bubble-more";
      more.addEventListener("click", (e) => {
        e.stopPropagation();
        const open = expandedMessageIds.has(id);
        if (open) expandedMessageIds.delete(id);
        else expandedMessageIds.add(id);
        const nowOpen = expandedMessageIds.has(id);
        el.classList.toggle("is-clamped", !nowOpen);
        if (bubble) bubble.classList.toggle("has-clamp", !nowOpen);
        more.textContent = nowOpen ? "Less" : "More";
        more.setAttribute("aria-expanded", nowOpen ? "true" : "false");
      });
      bubble.appendChild(more);
    }
    const expanded = expandedMessageIds.has(id);
    el.classList.toggle("is-clamped", !expanded);
    if (bubble) bubble.classList.toggle("has-clamp", !expanded);
    more.textContent = expanded ? "Less" : "More";
    more.setAttribute("aria-expanded", expanded ? "true" : "false");
  });
}

function stopAudio() {
  if (player) {
    try { player.pause(); } catch (e) {}
    player.removeAttribute("src");
    try { player.load(); } catch (e) {}
  }
  playingId = null;
  setSpeaking(false);
  document.querySelectorAll(".bubble.is-playing").forEach((el) => el.classList.remove("is-playing"));
  document.querySelectorAll(".play-btn").forEach((el) => {
    el.textContent = "▶";
    el.setAttribute("aria-label", "Play voice");
  });
}

async function playMessage(id, opts) {
  const fromTap = opts && opts.fromTap;
  if (!fromTap && !audioUnlocked) {
    showUnlockBanner(true);
    return;
  }
  if (fromTap) unlockAudio();
  if (!fromTap && playingId === id) return; // already loading/playing this one
  stopAudio();
  lastAutoPlayedId = id; // claim it now so a second poll cannot restart (and abort) it
  if (!player) player = new Audio();
  player.preload = "auto";
  player.src = "/api/audio/" + id;
  playingId = id;
  const bubble = document.querySelector('.bubble[data-id="' + id + '"]');
  if (bubble) {
    bubble.classList.add("is-playing");
    const btn = bubble.querySelector(".play-btn");
    if (btn) {
      btn.textContent = "…";
      btn.setAttribute("aria-label", "Loading voice");
    }
  }
  player.onplaying = () => {
    setSpeaking(true);
    flarePresence();
    const b = document.querySelector('.bubble[data-id="' + id + '"] .play-btn');
    if (b) {
      b.textContent = "■";
      b.setAttribute("aria-label", "Stop voice");
    }
  };
  player.onended = () => stopAudio();
  player.onerror = () => {
    stopAudio();
    const note = $("channelNote");
    if (note) note.textContent = (note.textContent || "") + " · voice unavailable for that message";
  };
  try {
    await player.play();
  } catch (e) {
    if (e && e.name === "AbortError") return; // superseded by a newer play/stop; not a lock
    if (e && e.name === "NotAllowedError") {
      audioUnlocked = false;
      showUnlockBanner(true);
    }
    if (playingId === id) stopAudio();
  }
}


function latestSpoken() {
  const conv = conversations.find((c) => c.platform === activePlatform) || conversations[0];
  if (!conv) return null;
  const data = feeds[conv.platform];
  if (!data) return null;
  return [...data.messages].reverse().find((m) => m.has_audio) || null;
}

function playLatest(opts) {
  const spoken = latestSpoken();
  if (!spoken) return;
  if (opts && opts.force) {
    playMessage(spoken.id, { fromTap: true });
    return;
  }
  maybeAutoplay();
}

function maybeAutoplay() {
  if (!autoplayOn) return;
  const spoken = latestSpoken();
  if (!spoken) return;
  if (lastAutoPlayedId === spoken.id) return;
  if (!firstFeedLoaded) {
    // On first load, remember the latest so we don't narrate the whole backlog.
    lastAutoPlayedId = spoken.id;
    firstFeedLoaded = true;
    return;
  }
  if (!knownAssistantIds.has(spoken.id)) return;
  if (!audioUnlocked) {
    showUnlockBanner(true);
    return;
  }
  playMessage(spoken.id, { fromTap: false });
}

function rememberAssistants(msgs, isInitial) {
  let hasNew = false;
  for (const m of msgs) {
    if (m.has_audio) {
      if (!isInitial && !knownAssistantIds.has(m.id)) hasNew = true;
      knownAssistantIds.add(m.id);
    }
  }
  return hasNew;
}

async function fetchMessages(sessionId, query) {
  const q = new URLSearchParams(query || { limit: "40" });
  return fetchJson("/api/conversations/" + encodeURIComponent(sessionId) + "/messages?" + q.toString());
}

async function loadConversationMessages(conv, isInitial) {
  if (!conv.id) {
    feeds[conv.platform] = { sessionId: null, messages: [], latestId: 0, oldestId: 0 };
    return false;
  }
  const prev = feeds[conv.platform];
  if (prev && prev.sessionId === conv.id && prev.latestId) {
    const data = await fetchMessages(conv.id, { after: String(prev.latestId), limit: "40" });
    if (data.messages && data.messages.length) {
      prev.messages = prev.messages.concat(data.messages);
      prev.latestId = data.latest_id || prev.latestId;
      const hasNew = rememberAssistants(data.messages, false);
      return hasNew;
    }
    return false;
  }
  const data = await fetchMessages(conv.id, { limit: "40" });
  feeds[conv.platform] = {
    sessionId: conv.id,
    messages: data.messages || [],
    latestId: data.latest_id || 0,
    oldestId: data.oldest_id || 0
  };
  rememberAssistants(data.messages || [], isInitial);
  return false;
}

async function loadEarlier(conv) {
  const prev = feeds[conv.platform];
  if (!prev || !prev.oldestId) return;
  try {
    const data = await fetchMessages(conv.id, { before: String(prev.oldestId), limit: "40" });
    if (data.messages && data.messages.length) {
      prev.messages = data.messages.concat(prev.messages);
      prev.oldestId = data.oldest_id || prev.oldestId;
      rememberAssistants(data.messages, true);
      renderFeed();
    }
  } catch (e) {
    $("channelNote").textContent = "Could not load earlier messages: " + e.message;
  }
}

async function loadChannels(isInitial) {
  const data = await fetchJson("/api/conversations");
  conversations = data.conversations || [];
  if (!activePlatform) {
    const hasApp = conversations.some((c) => c.platform === "app");
    if (hasApp) activePlatform = "app";
    else {
      const newest = [...conversations].sort((a, b) => String(b.last_activity || "").localeCompare(String(a.last_activity || "")))[0];
      activePlatform = (newest && newest.platform) || "app";
    }
  }
  let anyNew = false;
  for (const conv of conversations) {
    try {
      const hasNew = await loadConversationMessages(conv, isInitial);
      if (hasNew && conv.platform === activePlatform) anyNew = true;
    } catch (e) {
      $("channelNote").textContent = "Channel read failed: " + e.message;
    }
  }
  if (isInitial && !firstFeedLoaded) {
    const conv = conversations.find((c) => c.platform === activePlatform);
    const dataFeed = conv && feeds[conv.platform];
    const spoken = dataFeed && [...dataFeed.messages].reverse().find((m) => m.has_audio);
    if (spoken) lastAutoPlayedId = spoken.id;
    firstFeedLoaded = true;
  }
  renderTabs();
  renderFeed();
  if (anyNew) {
    flarePresence();
    maybeAutoplay();
  }
  return anyNew;
}

function schedulePoll(hot) {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = setTimeout(tickChannels, hot ? POLL_HOT_MS : POLL_IDLE_MS);
}

async function tickChannels() {
  try {
    const hot = await loadChannels(false);
    schedulePoll(hot || speaking || thinking);
  } catch (e) {
    $("channelNote").textContent = "Channel update failed: " + e.message;
    schedulePoll(false);
  }
}

async function loadStatusPanel() {
  await Promise.allSettled([loadStatus(), loadPending(), loadEvents()]);
}

async function refreshAll() {
  await Promise.allSettled([loadStatusPanel(), loadChannels(false)]);
}

function setThinking(on) {
  thinking = !!on;
  const send = $("composerSend");
  const input = $("composerInput");
  if (send) send.disabled = thinking;
  if (input) input.disabled = thinking;
  updatePresence();
  renderFeed();
}

function resizeComposer() {
  const input = $("composerInput");
  if (!input) return;
  input.style.height = "auto";
  const h = Math.min(input.scrollHeight, 120);
  input.style.height = Math.max(44, h) + "px";
}

async function sendComposer(ev) {
  if (ev) ev.preventDefault();
  const input = $("composerInput");
  if (!input || thinking) return;
  const text = input.value.trim();
  if (!text) return;
  unlockAudio();
  input.value = "";
  resizeComposer();
  await sendText(text);
}

async function sendText(text) {
  if (thinking || !text) return;
  pendingUserText = text;
  activePlatform = "app";
  setThinking(true);
  schedulePoll(true);
  let timedOut = false;
  const ac = new AbortController();
  const timer = setTimeout(() => { timedOut = true; ac.abort(); }, CHAT_TIMEOUT_MS);
  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
      cache: "no-store",
      signal: ac.signal
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) {
      const err = (data && data.error) || (res.status + " " + res.statusText);
      $("channelNote").textContent = "Send failed: " + err;
    }
  } catch (e) {
    $("channelNote").textContent = timedOut
      ? "That turn is still running; I’ll show her reply when it arrives."
      : "Send failed: " + (e.message || "network error");
  } finally {
    clearTimeout(timer);
    pendingUserText = null;
    setThinking(false);
    try {
      await loadChannels(false);
      maybeAutoplay();
    } catch (e) {}
  }
}

function bindComposer() {
  const form = $("composer");
  const input = $("composerInput");
  if (!form || !input) return;
  form.addEventListener("submit", sendComposer);
  input.addEventListener("input", resizeComposer);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendComposer(e);
    }
  });
  resizeComposer();
}

function orbSize() {
  const dock = $("presenceDock");
  if (!dock) return { w: 96, h: 120 };
  const r = dock.getBoundingClientRect();
  return { w: r.width || 96, h: r.height || 120 };
}

function composerTop() {
  const form = $("composer");
  if (!form) return window.innerHeight - 80;
  return form.getBoundingClientRect().top;
}

function headerBottom() {
  const h = document.querySelector(".app-header");
  return h ? h.getBoundingClientRect().bottom : 0;
}

function clampOrbPos(left, top) {
  const { w, h } = orbSize();
  const pad = 8;
  const minL = pad;
  const maxL = Math.max(pad, window.innerWidth - w - pad);
  const minT = Math.max(pad, headerBottom() + 4);
  const maxT = Math.max(minT, composerTop() - h - 8);
  return {
    left: Math.min(maxL, Math.max(minL, left)),
    top: Math.min(maxT, Math.max(minT, top))
  };
}

function applyOrbPos(pos, persist) {
  const dock = $("presenceDock");
  if (!dock || !pos) return;
  dock.style.left = pos.left + "px";
  dock.style.top = pos.top + "px";
  dock.style.right = "auto";
  if (persist) localStorage.setItem(ORB_POS_KEY, JSON.stringify(pos));
}

function loadOrbPos() {
  const dock = $("presenceDock");
  if (!dock) return;
  let pos = null;
  try { pos = JSON.parse(localStorage.getItem(ORB_POS_KEY) || "null"); } catch (e) { pos = null; }
  if (!pos || typeof pos.left !== "number" || typeof pos.top !== "number") {
    const { w, h } = orbSize();
    pos = {
      left: window.innerWidth - w - 12,
      top: Math.max(headerBottom() + 8, composerTop() - h - 24)
    };
  }
  applyOrbPos(clampOrbPos(pos.left, pos.top), false);
}

function syncSoundButton() {
  const b = $("orbSound");
  if (!b) return;
  b.textContent = autoplayOn ? "🔊" : "🔇";
  b.classList.toggle("is-off", !autoplayOn);
  b.setAttribute("aria-label", autoplayOn ? "Voice replies on. Tap to mute." : "Voice replies off. Tap to turn on.");
}

function toggleVoiceFromOrb() {
  const tog = $("autoplayToggle");
  autoplayOn = !autoplayOn;
  if (tog) tog.checked = autoplayOn;
  saveAutoplayPref();
  syncSoundButton();
  showMicNote(autoplayOn ? "voice replies on" : "voice replies muted", 1800);
  if (autoplayOn) {
    showUnlockBanner(!audioUnlocked);
    maybeAutoplay();
  } else {
    stopAudio();
    showUnlockBanner(false);
  }
}

function bindFloatingOrb() {
  const dock = $("presenceDock");
  const orb = $("presence");
  if (!dock || !orb) return;
  loadOrbPos();
  let dragging = false;
  let moved = false;
  let longPressed = false;
  let pressTimer = null;
  let startX = 0, startY = 0, origL = 0, origT = 0, pointerId = null;

  const onMove = (e) => {
    if (!dragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (Math.abs(dx) > 8 || Math.abs(dy) > 8) {
      moved = true;
      if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
    }
    if (!moved) return;
    dock.classList.add("is-dragging");
    applyOrbPos(clampOrbPos(origL + dx, origT + dy), false);
  };
  const onUp = (e) => {
    if (!dragging) return;
    dragging = false;
    if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
    dock.classList.remove("is-dragging");
    try { if (pointerId != null) orb.releasePointerCapture(pointerId); } catch (err) {}
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onUp);
    const r = dock.getBoundingClientRect();
    applyOrbPos(clampOrbPos(r.left, r.top), true);
    if (!moved && !longPressed && e.type !== "pointercancel") {
      unlockAudio();
      orbTap();
    }
  };

  orb.addEventListener("pointerdown", (e) => {
    if (e.button != null && e.button !== 0) return;
    e.preventDefault();
    const r = dock.getBoundingClientRect();
    dragging = true;
    moved = false;
    longPressed = false;
    if (pressTimer) clearTimeout(pressTimer);
    pressTimer = setTimeout(() => {
      pressTimer = null;
      if (dragging && !moved && micState === "idle") {
        longPressed = true;
        unlockAudio();
        toggleVoiceFromOrb();
      }
    }, 650);
    startX = e.clientX;
    startY = e.clientY;
    origL = r.left;
    origT = r.top;
    pointerId = e.pointerId;
    try { orb.setPointerCapture(e.pointerId); } catch (err) {}
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  });
  orb.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      unlockAudio();
      orbTap();
    }
  });
  window.addEventListener("resize", () => {
    const r = dock.getBoundingClientRect();
    applyOrbPos(clampOrbPos(r.left, r.top), true);
  });
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", () => {
      const r = dock.getBoundingClientRect();
      applyOrbPos(clampOrbPos(r.left, r.top), false);
    });
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  loadAutoplayPref();
  const tog = $("autoplayToggle");
  if (tog) {
    tog.addEventListener("change", () => {
      autoplayOn = tog.checked;
      saveAutoplayPref();
      syncSoundButton();
      if (autoplayOn) {
        showUnlockBanner(!audioUnlocked);
        maybeAutoplay();
      } else {
        showUnlockBanner(false);
        stopAudio();
      }
    });
  }
  if (autoplayOn) showUnlockBanner(true);
  bindUnlockGestures();
  bindComposer();
  bindFloatingOrb();
  const snd = $("orbSound");
  if (snd) {
    snd.addEventListener("pointerdown", (e) => e.stopPropagation());
    snd.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      unlockAudio();
      toggleVoiceFromOrb();
    });
  }
  syncSoundButton();
  loadActivity();
  setInterval(() => { if (!document.hidden) loadActivity(); }, 30000);
  await loadStatusPanel();
  try {
    await loadChannels(true);
  } catch (e) {
    $("channelNote").textContent = "Channel read failed: " + e.message;
  }
  schedulePoll(false);
});

let touchStartY = 0;
document.addEventListener("touchstart", (e) => { touchStartY = e.touches[0].clientY; }, { passive: true });
document.addEventListener("touchend", (e) => {
  if (window.scrollY <= 0 && e.changedTouches[0].clientY - touchStartY > 80) {
    refreshAll();
  }
}, { passive: true });


/* ---------- Orb microphone (voice-activity-1) ---------- */
let micState = "idle"; // idle | recording | transcribing
let micNoteText = "";
let micNoteTimer = null;
let rec = null;
const MIC_MAX_MS = 60000;
const MIC_SILENCE_MS = 1700;
const MIC_NO_SPEECH_MS = 9000;

function showMicNote(text, ms) {
  micNoteText = text || "";
  if (micNoteTimer) clearTimeout(micNoteTimer);
  if (micNoteText) {
    micNoteTimer = setTimeout(() => { micNoteText = ""; updatePresence(); }, ms || 4000);
  }
  updatePresence();
}

function setMicState(s) {
  micState = s;
  updatePresence();
}

function pickMime() {
  if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
  const prefs = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"];
  return prefs.find((m) => { try { return MediaRecorder.isTypeSupported(m); } catch (e) { return false; } }) || "";
}

function micHelp(err) {
  const name = (err && err.name) || "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Microphone is blocked. On iPhone: Settings › Apps › Safari › Microphone › Allow, then reopen LeQutis and tap the orb again.";
  }
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No microphone found on this device.";
  if (name === "NotReadableError") return "The microphone is busy in another app. Close it and try again.";
  return "Could not start the microphone" + (err && err.message ? ": " + err.message : ".");
}

function orbTap() {
  if (micState === "recording") { stopRecording(false); return; }
  if (micState === "transcribing" || thinking) {
    showMicNote(thinking ? "she's still replying…" : "transcribing…", 1800);
    return;
  }
  startRecording();
}

async function startRecording() {
  const note = $("channelNote");
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
    showMicNote("voice input not supported here", 4000);
    if (note) note.textContent = "This browser cannot record audio. Use the text box instead.";
    return;
  }
  stopAudio();
  // Create the AudioContext inside the tap so iOS lets it run.
  let ctx = null;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (Ctx) ctx = new Ctx();
  } catch (e) { ctx = null; }
  setMicState("recording");
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  } catch (err) {
    if (ctx) { try { ctx.close(); } catch (e) {} }
    setMicState("idle");
    const msg = micHelp(err);
    showMicNote(err && err.name === "NotAllowedError" ? "mic blocked · see note" : "mic unavailable", 6000);
    if (note) note.textContent = msg;
    return;
  }
  const mime = pickMime();
  let recorder;
  try {
    recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop());
    if (ctx) { try { ctx.close(); } catch (e2) {} }
    setMicState("idle");
    showMicNote("recorder failed", 4000);
    return;
  }
  rec = { stream, recorder, chunks: [], ctx, timer: null, started: performance.now(), heard: false, lastLoud: performance.now(), cancelled: false, mime: recorder.mimeType || mime || "audio/mp4" };
  recorder.ondataavailable = (e) => { if (e.data && e.data.size) rec && rec.chunks.push(e.data); };
  recorder.onstop = () => finishRecording();
  try { recorder.start(250); } catch (e) { recorder.start(); }
  if (ctx) {
    try {
      if (ctx.state === "suspended") await ctx.resume();
      const src = ctx.createMediaStreamSource(stream);
      const an = ctx.createAnalyser();
      an.fftSize = 1024;
      src.connect(an);
      const buf = new Float32Array(an.fftSize);
      rec.timer = setInterval(() => {
        if (!rec) return;
        an.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        const now = performance.now();
        if (rms > 0.018) { rec.heard = true; rec.lastLoud = now; }
        const elapsed = now - rec.started;
        if (rec.heard && now - rec.lastLoud > MIC_SILENCE_MS && elapsed > 1200) stopRecording(false);
        else if (!rec.heard && elapsed > MIC_NO_SPEECH_MS) stopRecording(false);
        else if (elapsed > MIC_MAX_MS) stopRecording(false);
      }, 100);
    } catch (e) {
      rec.heard = true; // no analyser: rely on taps and the hard cap
    }
  } else {
    rec.heard = true;
  }
  if (!rec.timer) rec.timer = setTimeout(() => stopRecording(false), MIC_MAX_MS);
}

function stopRecording(cancel) {
  if (!rec || micState !== "recording") return;
  rec.cancelled = !!cancel;
  if (rec.timer) { clearInterval(rec.timer); clearTimeout(rec.timer); rec.timer = null; }
  try { if (rec.recorder.state !== "inactive") rec.recorder.stop(); else finishRecording(); } catch (e) { finishRecording(); }
}

async function finishRecording() {
  const r = rec;
  rec = null;
  if (!r) return;
  try { r.stream.getTracks().forEach((t) => t.stop()); } catch (e) {}
  if (r.ctx) { try { r.ctx.close(); } catch (e) {} }
  const note = $("channelNote");
  const blob = new Blob(r.chunks, { type: (r.mime || "audio/mp4").split(";")[0] });
  if (r.cancelled) { setMicState("idle"); return; }
  if (!r.heard || blob.size < 1200) {
    setMicState("idle");
    showMicNote("didn't catch that", 3000);
    return;
  }
  setMicState("transcribing");
  let data = {};
  try {
    const res = await fetch("/api/transcribe", {
      method: "POST",
      headers: { "Content-Type": blob.type || "audio/mp4" },
      body: blob,
      cache: "no-store"
    });
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) {
      const code = (data && data.error) || String(res.status);
      const friendly = {
        no_speech: "didn't catch any words",
        audio_too_long: "too long (2 min max)",
        audio_too_short: "too short",
        rate_limited: "slow down a moment",
        busy: "still transcribing",
        stt_unavailable: "speech service down"
      }[code] || ("voice failed: " + code);
      setMicState("idle");
      showMicNote(friendly, 4000);
      if (note) note.textContent = "Voice message not sent: " + friendly + ".";
      return;
    }
  } catch (e) {
    setMicState("idle");
    showMicNote("voice upload failed", 4000);
    if (note) note.textContent = "Voice upload failed: " + (e.message || "network error");
    return;
  }
  setMicState("idle");
  const text = (data.text || "").trim();
  if (!text) { showMicNote("didn't catch any words", 3000); return; }
  await sendText(text);
}

/* ---------- Activity panel (voice-activity-1) ---------- */
let activity = null;
let activityErr = null;

async function loadActivity() {
  try {
    activity = await fetchJson("/api/activity");
    activityErr = null;
  } catch (e) {
    activityErr = e.message || "failed";
  }
  if (activePlatform === "activity") {
    renderTabs();
    renderFeed();
  }
}

function dublinTime(iso, withDay) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const opts = { timeZone: "Europe/Dublin", hour: "2-digit", minute: "2-digit", hour12: false };
  if (withDay) { opts.weekday = "short"; opts.day = "numeric"; opts.month = "short"; }
  return d.toLocaleString("en-GB", opts);
}

const ACT_ICON = { idea: "💡", briefing: "☀️", watchdog: "🛡️", cron: "⏱️", gateway: "🔌", error: "⚠️", approval: "✋" };

function activityItemEl(it) {
  const el = document.createElement("div");
  const muted = /^silent|no_change|no reply/.test(it.status || "");
  el.className = "activity-item" + (it.ok ? "" : " is-bad") + (muted ? " is-muted" : "");
  el.innerHTML =
    '<div class="activity-item__icon">' + (ACT_ICON[it.type] || "•") + "</div>" +
    '<div><div class="activity-item__top"><span class="activity-item__title">' + escapeHtml(it.title || it.type) + "</span>" +
    '<span class="activity-item__time">' + escapeHtml(dublinTime(it.ts, true)) + "</span></div>" +
    '<div class="activity-item__status">' + escapeHtml(it.status || "") + "</div>" +
    (it.text ? '<div class="activity-item__text">' + escapeHtml(it.text) + "</div>" : "") +
    "</div>";
  return el;
}

function renderActivity(feed, note) {
  feed.innerHTML = "";
  if (!activity) {
    note.textContent = activityErr ? "Activity read failed: " + activityErr : "Loading her activity…";
    return;
  }
  const a = activity;
  const plat = a.platforms || {};
  const conn = (k) => ((plat[k] && plat[k].state) || "unknown");
  const sum = document.createElement("div");
  sum.className = "activity-summary";
  const stat = (big, small, cls) => '<div class="activity-stat ' + (cls || "") + '"><b>' + escapeHtml(String(big)) + "</b><span>" + escapeHtml(small) + "</span></div>";
  const props = a.proposals || {};
  const pc = ((props.skills && props.skills.count) || 0) + ((props.memory && props.memory.count) || 0);
  sum.innerHTML =
    stat((a.ideas ? a.ideas.sent_today : 0) + " / " + (a.ideas ? a.ideas.cap : 5), "ideas sent today · quiet 03:00–11:00") +
    stat(a.pending_approvals || 0, "awaiting your approval", a.pending_approvals ? "warn" : "ok") +
    stat(pc, "memory / skill proposals", pc ? "warn" : "ok") +
    stat((conn("whatsapp") === "connected" ? "WA ✓" : "WA ✗") + "  " + (conn("telegram") === "connected" ? "TG ✓" : "TG ✗"), "WhatsApp · Telegram", (conn("whatsapp") === "connected" && conn("telegram") === "connected") ? "ok" : "warn");
  feed.appendChild(sum);

  const h1 = document.createElement("p");
  h1.className = "activity-h";
  h1.textContent = "Scheduled (Dublin time)";
  feed.appendChild(h1);
  for (const j of (a.jobs || [])) {
    if (!j.enabled) continue;
    feed.appendChild(activityItemEl({
      type: j.kind, title: j.name, ok: !j.last_error,
      ts: j.next_run, status: "next " + dublinTime(j.next_run, true) + (j.last_run ? " · last " + dublinTime(j.last_run, true) + " " + (j.last_status || "") : " · not run yet"),
      text: j.last_error ? "Last error: " + j.last_error : null
    }));
  }
  const h2 = document.createElement("p");
  h2.className = "activity-h";
  h2.textContent = "What she did (newest first)";
  feed.appendChild(h2);
  const items = a.items || [];
  if (!items.length) {
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Nothing yet.";
    feed.appendChild(p);
  }
  for (const it of items) feed.appendChild(activityItemEl(it));
  note.textContent = "Read-only · times in Dublin · updated " + dublinTime(a.now, false);
}
