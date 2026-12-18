"use client";

/** Hook that drives one streaming agent run and builds its trace tree (used by mentor and useRunAgent). */

import * as React from "react";
import { toast } from "sonner";
import { isApiError } from "./api";
import { TraceBuilder, snapshot, type RunNode, type Usage } from "./trace";
import type { AgentEvent, RecordedInfo } from "./types";

export type StreamStatus = "idle" | "streaming" | "done" | "error" | "aborted";

export interface AgentStreamState {
  status: StreamStatus;
  root: RunNode | null;
  usage: Usage;
  error: string | null;
  proposals: { proposalId: number; kind: "scope" | "plan"; title: string }[];
  /** Demo mode: this run is a replay of a recorded real run (no API key saved). */
  recorded?: RecordedInfo | null;
  /** The server refused to start the run (429 cost or rate guard); already shown as a toast. */
  rateLimited?: boolean;
}

const ZERO: Usage = { input_tokens: 0, output_tokens: 0, cost_usd: 0 };

/**
 * Drive one streaming agent run and expose its trace tree.
 * `start` takes a factory returning the event generator (api.chat.send, api.agents.run, ...).
 */
export function useAgentStream(opts: { onEvent?: (ev: AgentEvent) => void; onDone?: (state: AgentStreamState) => void } = {}) {
  const [state, setState] = React.useState<AgentStreamState>({ status: "idle", root: null, usage: ZERO, error: null, proposals: [] });
  const abortRef = React.useRef<AbortController | null>(null);
  const optsRef = React.useRef(opts);
  optsRef.current = opts;

  React.useEffect(() => () => abortRef.current?.abort(), []);

  const start = React.useCallback(async (agent: string, factory: (signal: AbortSignal) => AsyncGenerator<AgentEvent>) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const builder = new TraceBuilder(agent);
    const proposals: AgentStreamState["proposals"] = [];
    let error: string | null = null;
    let rateLimited = false;
    let recorded: RecordedInfo | null = null;
    let frame = 0;
    const publish = (status: StreamStatus) => {
      // A run replaced by a newer start() must not overwrite the newer run's state.
      if (abortRef.current !== controller) return null;
      const next: AgentStreamState = { status, root: snapshot(builder.root), usage: builder.totalUsage(), error, proposals: [...proposals], rateLimited, recorded };
      setState(next);
      return next;
    };
    publish("streaming");
    let final: StreamStatus = "done";
    try {
      for await (const ev of factory(controller.signal)) {
        if (ev.type === "recorded") recorded = ev.data;
        builder.apply(ev);
        if (ev.type === "proposal") proposals.push({ proposalId: ev.data.proposal_id, kind: ev.data.kind, title: ev.data.title });
        if (ev.type === "error") {
          error = ev.data.message;
          final = "error";
        }
        optsRef.current.onEvent?.(ev);
        // Coalesce rapid text deltas into one render per animation frame.
        if (!frame) {
          frame = requestAnimationFrame(() => {
            frame = 0;
            if (!controller.signal.aborted) publish("streaming");
          });
        }
      }
      if (controller.signal.aborted) {
        final = "aborted";
        builder.close("failed");
      } else if (builder.root.status === "running" || builder.root.status === "pending") {
        // The stream ended without the root's run_finished: treat as a failure, not success.
        builder.close("failed");
        final = "error";
        error = error ?? "The connection closed before the run finished.";
      } else if (builder.root.status !== "done" && final !== "error") {
        final = "error";
        error = error ?? `The run ended with status "${builder.root.status}".`;
      }
    } catch (err) {
      if (controller.signal.aborted) {
        final = "aborted";
        builder.close("failed");
      } else {
        final = "error";
        error = err instanceof Error ? err.message : String(err);
        builder.close("failed");
        if (isApiError(err, 429)) {
          rateLimited = true;
          toast.error("Agent limit reached", { description: error, duration: 10000 });
        }
      }
    } finally {
      if (frame) cancelAnimationFrame(frame);
    }
    const done = publish(final);
    if (!done) return null;
    abortRef.current = null;
    optsRef.current.onDone?.(done);
    return done;
  }, []);

  const abort = React.useCallback(() => abortRef.current?.abort(), []);
  const reset = React.useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState({ status: "idle", root: null, usage: ZERO, error: null, proposals: [] });
  }, []);

  return { ...state, start, abort, reset, isStreaming: state.status === "streaming" };
}
