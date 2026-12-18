/** Server-sent events: raw text chunks -> events -> typed AgentEvents (used by api.stream). */

import type { AgentEvent } from "./types";

export interface RawSSEEvent {
  event: string;
  data: string;
}

/**
 * Incremental parser for a `text/event-stream` body.
 * Feed it decoded text chunks; it returns every complete event found so far.
 */
export class SSEParser {
  private buffer = "";
  private pendingCR = false;

  push(chunk: string): RawSSEEvent[] {
    let text = (this.pendingCR ? "\r" : "") + chunk;
    // A CRLF may be split across chunks: hold a trailing CR until the next chunk arrives.
    this.pendingCR = text.endsWith("\r");
    if (this.pendingCR) text = text.slice(0, -1);
    this.buffer += text.replace(/\r\n?/g, "\n");
    const out: RawSSEEvent[] = [];
    let idx: number;
    while ((idx = this.buffer.indexOf("\n\n")) !== -1) {
      const block = this.buffer.slice(0, idx);
      this.buffer = this.buffer.slice(idx + 2);
      const parsed = parseBlock(block);
      if (parsed) out.push(parsed);
    }
    return out;
  }

  flush(): RawSSEEvent[] {
    if (this.pendingCR) this.buffer += "\n";
    this.pendingCR = false;
    const rest = this.buffer.trim();
    this.buffer = "";
    if (!rest) return [];
    const parsed = parseBlock(rest);
    return parsed ? [parsed] : [];
  }
}

function parseBlock(block: string): RawSSEEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (!data.length) return null;
  return { event, data: data.join("\n") };
}

const KNOWN = new Set([
  "recorded",
  "run_started",
  "thinking",
  "text",
  "tool_call",
  "tool_result",
  "delegate",
  "proposal",
  "usage",
  "run_finished",
  "error",
  "fallback",
]);

/** Convert a raw SSE event into a typed AgentEvent; unknown types are dropped. */
export function toAgentEvent(raw: RawSSEEvent): AgentEvent | null {
  let payload: unknown = {};
  if (raw.data) {
    try {
      payload = JSON.parse(raw.data);
    } catch {
      payload = raw.event === "text" ? { delta: raw.data } : { text: raw.data };
    }
  }
  // Tolerate servers that send `data: {"type": "...", ...}` with no `event:` line.
  let type = raw.event;
  if (type === "message" && payload && typeof payload === "object" && "type" in payload) {
    type = String((payload as { type: unknown }).type);
  }
  if (!KNOWN.has(type)) return null;
  return { type, data: payload } as AgentEvent;
}

/** Read a fetch Response body as a stream of AgentEvents. */
export async function* readAgentEvents(response: Response, signal?: AbortSignal): AsyncGenerator<AgentEvent> {
  if (!response.body) return;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const parser = new SSEParser();
  const onAbort = () => reader.cancel().catch(() => undefined);
  signal?.addEventListener("abort", onAbort);
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const raw of parser.push(decoder.decode(value, { stream: true }))) {
        const ev = toAgentEvent(raw);
        if (ev) yield ev;
      }
    }
    for (const raw of parser.push(decoder.decode())) {
      const ev = toAgentEvent(raw);
      if (ev) yield ev;
    }
    for (const raw of parser.flush()) {
      const ev = toAgentEvent(raw);
      if (ev) yield ev;
    }
  } finally {
    signal?.removeEventListener("abort", onAbort);
    reader.releaseLock();
  }
}
