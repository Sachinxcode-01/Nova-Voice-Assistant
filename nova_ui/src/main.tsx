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

let tauriIpcToken = '';

export function getTauriIpcToken(): string {
  return tauriIpcToken;
}

export async function refreshTauriIpcToken(): Promise<string> {
  const tauri = (window as unknown as TauriGlobal).__TAURI_INTERNALS__;
  if (!tauri?.invoke) return '';
  try {
    tauriIpcToken = String((await tauri.invoke('get_ipc_token')) || '').trim();
  } catch {
    tauriIpcToken = '';
  }
  return tauriIpcToken;
}

// In the embedded Tauri v2 desktop window (http://tauri.localhost), attach the
// ephemeral per-launch IPC token on requests to the local sidecar backend and
// retry once after refreshing if the backend restarted and rotated its token.
async function installTauriFetchAuth() {
  const tauri = (window as unknown as TauriGlobal).__TAURI_INTERNALS__;
  if (!tauri?.invoke) return;
  await refreshTauriIpcToken();
  const origFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
    if (url.startsWith('http://127.0.0.1:8787') || url.startsWith('/')) {
      const targetUrl = url.startsWith('/') ? `http://127.0.0.1:8787${url}` : url;
      const sendWithToken = (tok: string) => {
        const headers = new Headers(init?.headers || (input instanceof Request ? input.headers : undefined));
        if (tok && !headers.has('X-Nova-IPC-Token')) headers.set('X-Nova-IPC-Token', tok);
        return origFetch(targetUrl, { ...init, headers });
      };
      const res = await sendWithToken(tauriIpcToken);
      if (res.status === 401) {
        const refreshed = await refreshTauriIpcToken();
        if (refreshed) return sendWithToken(refreshed);
      }
      return res;
    }
    return origFetch(input, init);
  };
}

const root = document.getElementById('root');
void installTauriFetchAuth().finally(() => {
  if (root) {
    render(() => <App />, root);
  }
});
