import type { TraceEvent } from "../types";

const BASE = "/api";

// POST /api/chat returns an SSE stream. EventSource only supports GET, so we
// stream the POST response body manually and parse `data:` frames.
export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (ev: TraceEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch(`${BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`chat failed: ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let idx: number;
    // SSE frames are separated by a blank line.
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, idx).trim();
      buffer = buffer.slice(idx + 2);
      if (!frame.startsWith("data:")) continue;
      const json = frame.replace(/^data:\s*/, "");
      try {
        onEvent(JSON.parse(json) as TraceEvent);
      } catch {
        /* ignore malformed frame */
      }
    }
  }
}

export async function resetConversation(conversationId: string): Promise<void> {
  await fetch(`${BASE}/chat/reset`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ conversation_id: conversationId }),
  });
}

export interface Health {
  status: string;
  llm_provider: string;
  fallback_chain: string[];
  scorer: string;
  llm_configured: boolean;
}

export async function getHealth(): Promise<Health> {
  const r = await fetch(`${BASE}/health`);
  return r.json();
}
