export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

const CHAT_API_URL = ((import.meta.env.VITE_CHAT_API_URL as string | undefined) ?? '').trim();

export function isAiChatConfigured(): boolean {
  return CHAT_API_URL.length > 0;
}

export async function askNova(messages: ChatTurn[], signal?: AbortSignal): Promise<string> {
  if (!CHAT_API_URL) {
    throw new Error('Chat backend is not configured.');
  }

  const res = await fetch(CHAT_API_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
    signal,
  });

  if (!res.ok) {
    let detail = '';
    try {
      const data = (await res.json()) as { error?: string };
      detail = data?.error ?? '';
    } catch {
      // Ignore JSON parse errors.
    }
    throw new Error(detail || `Chat request failed (${res.status})`);
  }

  const data = (await res.json()) as { reply?: string };
  const reply = typeof data?.reply === 'string' ? data.reply.trim() : '';
  if (!reply) {
    throw new Error('Empty reply from chat backend.');
  }
  return reply;
}
