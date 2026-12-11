// Cloudflare Worker: forms -> private GitHub intake repo.
// Holds the only GitHub token. Form tools and phones only hold revocable secrets.
// Routes: POST /tally (Tally signature) and POST /capture (Bearer, for Apple Shortcuts).
// Secrets (wrangler secret put): GITHUB_TOKEN (fine-grained, Contents: write, ONE private repo),
// TALLY_SIGNING_SECRET, CAPTURE_SECRET. Var: INTAKE_REPO ("owner/name", private).
const MAX_BODY = 65536;
const enc = new TextEncoder();

function safeEqual(a, b) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

async function hmacB64(secret, bytes) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, bytes));
  let s = "";
  for (const b of sig) s += String.fromCharCode(b);
  return btoa(s);
}

async function sha256Hex(text) {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(text)));
  return [...d].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 24);
}

function clean(v) {
  return String(v ?? "").slice(0, 4000);
}

export function normaliseTally(p) {
  const d = (p && p.data) || {};
  const id = clean(d.submissionId || d.responseId || p.eventId).replace(/[^A-Za-z0-9_.-]/g, "");
  if (!id) return null;
  const fields = {};
  for (const f of d.fields || []) {
    if (f && f.label) fields[clean(f.label).slice(0, 120)] = Array.isArray(f.value) ? f.value.map(clean).join(", ") : clean(f.value);
  }
  return { submission_id: "tally-" + id, source: "tally", form: clean(d.formName || d.formId),
    received_at: clean(p.createdAt), fields, status: "awaiting_approval" };
}

export async function normaliseCapture(p) {
  if (!p || !p.title) return null;
  const id = clean(p.id).replace(/[^A-Za-z0-9_.-]/g, "") || (await sha256Hex(JSON.stringify(p)));
  return { submission_id: "capture-" + id, source: "shortcut", form: "quick-capture",
    received_at: new Date().toISOString(),
    fields: { title: clean(p.title).slice(0, 200), body: clean(p.body) }, status: "awaiting_approval" };
}

async function putToGithub(env, item) {
  const body = JSON.stringify(item, null, 2) + "\n";
  let bin = "";
  for (const b of enc.encode(body)) bin += String.fromCharCode(b);
  const res = await fetch(`https://api.github.com/repos/${env.INTAKE_REPO}/contents/forms/${item.submission_id}.json`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
      "User-Agent": "lequtis-forms-intake/1", "Content-Type": "application/json" },
    body: JSON.stringify({ message: "intake: " + item.submission_id, content: btoa(bin) }),
  });
  if (res.status === 201) return { stored: true };
  if (res.status === 422) return { stored: false, duplicate: true }; // already exists
  return { error: res.status };
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method !== "POST") return new Response("method not allowed", { status: 405 });
    const raw = new Uint8Array(await req.arrayBuffer());
    if (raw.length > MAX_BODY) return new Response("too large", { status: 413 });
    const text = new TextDecoder().decode(raw);
    let item = null;
    if (url.pathname === "/tally") {
      const sig = req.headers.get("tally-signature") || "";
      if (!env.TALLY_SIGNING_SECRET || !safeEqual(sig, await hmacB64(env.TALLY_SIGNING_SECRET, raw)))
        return new Response("unauthorised", { status: 401 });
      try { item = normaliseTally(JSON.parse(text)); } catch { item = null; }
    } else if (url.pathname === "/capture") {
      const auth = req.headers.get("authorization") || "";
      if (!env.CAPTURE_SECRET || !safeEqual(auth, "Bearer " + env.CAPTURE_SECRET))
        return new Response("unauthorised", { status: 401 });
      try { item = await normaliseCapture(JSON.parse(text)); } catch { item = null; }
    } else {
      return new Response("not found", { status: 404 });
    }
    if (!item) return new Response("bad payload", { status: 400 });
    const out = await putToGithub(env, item);
    // 5xx makes Tally retry; never echo upstream detail.
    if (out.error) return new Response("upstream error", { status: 502 });
    return new Response(JSON.stringify({ ok: true, id: item.submission_id, duplicate: !!out.duplicate }),
      { status: 200, headers: { "content-type": "application/json" } });
  },
};
