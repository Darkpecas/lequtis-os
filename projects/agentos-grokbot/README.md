# AgentOS Grokbot

One static web app: an agent launcher ("AgentOS") plus a Grok-style chat.
Works on iPhone Safari (add to Home Screen for an app-like icon).

## No tokens needed
- Default backend is **Ollama** (local, free) or any **OpenAI-compatible** server
  (llama.cpp, LM Studio, vLLM). Set the base URL in Settings.
- A **Demo** backend works offline so the UI can be tested with no model at all.
- An API key field exists only for endpoints that require one.

## Run
- Ollama: `ollama pull llama3.1` then `OLLAMA_ORIGINS="*" ollama serve`
  (the `OLLAMA_ORIGINS` setting lets the browser call it).
- Serve the folder: `python3 -m http.server 8080`, open `http://<your-mac-ip>:8080`
  on the phone, or just open `index.html`.

## Adding an agent
Add an entry to `AGENTS` in `index.html` with `id`, `name`, `blurb` and `system` prompt.

## Roadmap
1. Tool calling (agents that fetch pages or read files).
2. Per-agent model choice.
3. Export/import of chats as JSON.
