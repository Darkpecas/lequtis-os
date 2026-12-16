// Universal LLM connector shared by AgentOS and Grokbot.
// One chat() call works with Ollama, any OpenAI-compatible server, or an offline demo.
const LLM = (() => {
  const KEY = 'llmcfg';
  const DEFAULTS = { provider: 'demo', baseUrl: 'http://localhost:11434', model: 'llama3.1', apiKey: '', theme: 'auto' };
  let cfg = load();

  function load() {
    try { return Object.assign({}, DEFAULTS, JSON.parse(localStorage.getItem(KEY)) || {}); }
    catch { return Object.assign({}, DEFAULTS); }
  }
  function save(next) {
    cfg = Object.assign({}, DEFAULTS, next);
    try { localStorage.setItem(KEY, JSON.stringify(cfg)); } catch {}
    applyTheme();
  }
  function applyTheme() {
    if (cfg.theme === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = cfg.theme;
  }

  async function readLines(res, onLine) {
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) onLine(line);
      }
    }
    if (buf.trim()) onLine(buf.trim());
  }

  // messages: [{role, content}], onChunk(text), signal: AbortSignal (optional)
  async function chat(messages, onChunk, signal) {
    if (cfg.provider === 'demo') {
      const last = messages.filter(m => m.role === 'user').pop();
      const reply = 'Demo mode, no model connected. You said: "' + (last ? last.content : '') +
        '". Open Settings and point me at Ollama or an OpenAI-compatible server for real answers.';
      for (const w of reply.split(' ')) {
        if (signal && signal.aborted) return;
        onChunk(w + ' ');
        await new Promise(r => setTimeout(r, 20));
      }
      return;
    }
    const base = cfg.baseUrl.replace(/\/+$/, '');
    const headers = { 'Content-Type': 'application/json' };
    if (cfg.apiKey) headers.Authorization = 'Bearer ' + cfg.apiKey;

    if (cfg.provider === 'ollama') {
      const res = await fetch(base + '/api/chat', {
        method: 'POST', headers, signal,
        body: JSON.stringify({ model: cfg.model, messages, stream: true })
      });
      if (!res.ok) throw new Error('Ollama returned HTTP ' + res.status);
      await readLines(res, line => {
        const j = JSON.parse(line);
        if (j.error) throw new Error(j.error);
        if (j.message && j.message.content) onChunk(j.message.content);
      });
    } else {
      const url = /\/v1$/.test(base) ? base + '/chat/completions' : base + '/v1/chat/completions';
      const res = await fetch(url, {
        method: 'POST', headers, signal,
        body: JSON.stringify({ model: cfg.model, messages, stream: true })
      });
      if (!res.ok) throw new Error('Server returned HTTP ' + res.status);
      await readLines(res, line => {
        if (!line.startsWith('data:')) return;
        const d = line.slice(5).trim();
        if (d === '[DONE]') return;
        const c = JSON.parse(d).choices?.[0]?.delta?.content;
        if (c) onChunk(c);
      });
    }
  }

  // Renders the settings form into container; calls onDone() after Save.
  function settingsForm(container, onDone) {
    container.innerHTML = `
      <div class="panel">
        <label for="llm-provider">Backend</label>
        <select id="llm-provider">
          <option value="ollama">Ollama (local, free)</option>
          <option value="openai">OpenAI-compatible (llama.cpp, LM Studio, vLLM, any host)</option>
          <option value="demo">Demo (offline, no model)</option>
        </select>
        <label for="llm-base">Base URL</label>
        <input id="llm-base" inputmode="url" autocapitalize="off" autocorrect="off" placeholder="http://localhost:11434">
        <label for="llm-model">Model name</label>
        <input id="llm-model" autocapitalize="off" autocorrect="off" placeholder="llama3.1">
        <label for="llm-key">API key (optional, only if your endpoint needs one)</label>
        <input id="llm-key" type="password" placeholder="leave empty for local">
        <label for="llm-theme">Theme</label>
        <select id="llm-theme"><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select>
        <p class="small">Settings are shared by AgentOS and Grokbot and stay in this browser only.</p>
        <button class="btn" id="llm-save">Save</button>
      </div>`;
    const $ = id => container.querySelector('#' + id);
    $('llm-provider').value = cfg.provider;
    $('llm-base').value = cfg.baseUrl;
    $('llm-model').value = cfg.model;
    $('llm-key').value = cfg.apiKey;
    $('llm-theme').value = cfg.theme;
    $('llm-save').onclick = () => {
      save({
        provider: $('llm-provider').value,
        baseUrl: $('llm-base').value.trim() || DEFAULTS.baseUrl,
        model: $('llm-model').value.trim() || DEFAULTS.model,
        apiKey: $('llm-key').value.trim(),
        theme: $('llm-theme').value
      });
      onDone && onDone();
    };
  }

  applyTheme();
  return { get cfg() { return cfg; }, save, chat, settingsForm, applyTheme };
})();
