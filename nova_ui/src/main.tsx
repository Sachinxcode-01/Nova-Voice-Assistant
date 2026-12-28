import { render } from 'solid-js/web';
import './styles/tokens.css';
import './styles/voice-hud.css';
import './styles/workspace.css';
import './styles/audio-monitor.css';
import App from './App';

type TauriGlobal = {
  __TAURI_INTERNALS__?: {
    invoke?: (cmd: string, args?: unknown) => Promise<unknown>;
  };
};

// In the embedded Tauri v2 desktop window (http://tauri.localhost), attach the
// ephemeral per-launch IPC token on requests to the local sidecar backend so
// every existing component stays authenticated without relying on cross-origin cookies.
async function installTauriFetchAuth() {
  const tauri = (window as unknown as TauriGlobal).__TAURI_INTERNALS__;
  if (!tauri?.invoke) return;
  try {
    const token = String((await tauri.invoke('get_ipc_token')) || '').trim();
    if (!token) return;
    const origFetch = window.fetch.bind(window);
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.startsWith('http://127.0.0.1:8787') || url.startsWith('/')) {
        const targetUrl = url.startsWith('/') ? `http://127.0.0.1:8787${url}` : url;
        const headers = new Headers(init?.headers || (input instanceof Request ? input.headers : undefined));
        if (!headers.has('X-Nova-IPC-Token')) headers.set('X-Nova-IPC-Token', token);
        return origFetch(targetUrl, { ...init, headers });
      }
      return origFetch(input, init);
    };
  } catch {
    // ignore outside Tauri
  }
}

const root = document.getElementById('root');
void installTauriFetchAuth().finally(() => {
  if (root) {
    render(() => <App />, root);
  }
});
