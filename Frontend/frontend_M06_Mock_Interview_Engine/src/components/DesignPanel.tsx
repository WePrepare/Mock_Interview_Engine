/**
 * The design round: M08's canvas inside the room (an iframe on its own origin).
 *
 * The canvas saves by itself and says so (`design-saved`), which is how the
 * room knows a quiet student is drawing. Before an answer is sent the room
 * asks it to save what is pending (`flush`), because the interviewer reads the
 * drawing from M08, not from this page.
 */
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import type { SessionDesign } from "../types";

/** A canvas that does not answer holds an answer back no longer than this. */
const FLUSH_WAIT_MS = 2000;

export interface DesignCanvasHandle {
  flush: () => Promise<void>;
}

export const DesignPanel = forwardRef<
  DesignCanvasHandle,
  {
    design: SessionDesign;
    question: string | null;
    canSend: boolean;
    paused: boolean;
    onSend: () => void;
    onDrawn: () => void;
  }
>(function DesignPanel({ design, question, canSend, paused, onSend, onDrawn }, ref) {
  const frame = useRef<HTMLIFrameElement>(null);
  const origin = new URL(design.embed_url, window.location.href).origin;
  const waiting = useRef(new Map<string, () => void>());
  const drawn = useRef(onDrawn);
  drawn.current = onDrawn;

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== origin || event.source !== frame.current?.contentWindow) return;
      const message = event.data as { source?: string; type?: string; requestId?: string } | null;
      if (message?.source !== "sdc") return;
      if (message.type === "design-saved") drawn.current();
      if (message.type === "flushed" && message.requestId) waiting.current.get(message.requestId)?.();
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [origin]);

  useImperativeHandle(
    ref,
    () => ({
      flush: () =>
        new Promise<void>((resolve) => {
          const target = frame.current?.contentWindow;
          if (!target) return resolve();
          const requestId = `${Date.now()}-${Math.random()}`;
          const done = () => {
            window.clearTimeout(timer);
            waiting.current.delete(requestId);
            resolve();
          };
          const timer = window.setTimeout(done, FLUSH_WAIT_MS);
          waiting.current.set(requestId, done);
          target.postMessage({ source: "sdc-host", type: "flush", requestId }, origin);
        }),
    }),
    [origin],
  );

  return (
    <section aria-label="Design canvas" className="mt-4 overflow-hidden rounded-2xl border border-line-strong bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-2xs font-semibold uppercase tracking-wide text-ink-faint">{design.title}</p>
          {question && <p className="mt-0.5 text-sm leading-relaxed text-ink">{question}</p>}
        </div>
        <button
          type="button"
          onClick={onSend}
          disabled={!canSend}
          title="Sends your drawing, with anything in the answer box below"
          className="h-9 shrink-0 rounded-lg bg-brand px-4 text-sm font-semibold text-on-brand hover:bg-brand-hover disabled:opacity-40"
        >
          Send my design
        </button>
      </div>
      <iframe
        key={design.canvas_session_id}
        ref={frame}
        src={design.embed_url}
        title={`Design canvas: ${design.title}`}
        allow="clipboard-write"
        className={`block h-[75vh] min-h-[520px] w-full border-0 ${paused ? "pointer-events-none opacity-50" : ""}`}
      />
      <p className="border-t border-line px-4 py-2 text-2xs text-ink-faint">
        Canvas not loading?{" "}
        <a href={design.embed_url} target="_blank" rel="noreferrer" className="underline">
          Open it in a new tab
        </a>{" "}
        — it is the same drawing.
      </p>
    </section>
  );
});
