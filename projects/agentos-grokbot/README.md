# AgentOS and Grokbot

Two free web apps that run on any LLM. Both work in iPhone Safari (Share → Add to Home Screen).

| App | What it is |
| --- | --- |
| `agentos/` | A home screen of agents. Built-in ones (Planner, REA Assistant, Microcontroller, Interior Design, Code Helper) plus your own via **+ New agent**. Each agent keeps its own chat history. |
| `grokbot/` | A witty, direct chat with **Fun** and **Regular** modes, a Stop button and saved history. |

`shared/llm.js` is the one connector both apps use. `index.html` lets you pick an app.

## Universal and free
- **Ollama** (local, free) or any **OpenAI-compatible** server: llama.cpp, LM Studio, vLLM, or a hosted one.
- **Demo** mode works offline with no model, for trying the UI.
- No API key is needed for local models. The key field is only for endpoints that require one.
- Settings and chats stay in the browser (localStorage). Nothing is sent anywhere except the endpoint you set.

## Run
1. On the machine with the model: `ollama pull llama3.1`, then
   `OLLAMA_HOST=0.0.0.0 OLLAMA_ORIGINS="*" ollama serve`
2. Serve this folder from the same machine: `python3 -m http.server 8080`
3. On the phone (Tailscale on), open `http://<device-tailscale-name>:8080/`
4. Settings → Backend **Ollama**, Base URL `http://<device-tailscale-name>:11434`, Model `llama3.1`.

Open the apps over `http://`: Safari blocks calls from an `https://` page to a plain `http://` model server.

## Adding a built-in agent
Add an entry to `BUILT_IN` in `agentos/index.html` with `id`, `name`, `blurb` and `system`.

## Tested
Playwright smoke test in demo mode at phone width: both apps send and stream a reply, Grokbot history survives a reload, AgentOS can create a custom agent and chat with it, no page errors, no horizontal overflow. Not yet tested against a live model.
