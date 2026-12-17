import { useEffect, useState } from "react";

import { canvasOrigin, frameUrl, savedMessage, type DesignWorkspace } from "../design";

/**
 * M08's canvas, in the room, beside the panel. The student draws here and talks in the answer box
 * below; both go to the panel together (see `designAnswer`). The frame is M08's own page in embed
 * mode, so everything it does (undo, the outline view, autosave) is M08's, and this component only
 * hosts it and listens for its save notices.
 */
export function DesignRoom({ workspace, title }: { workspace: DesignWorkspace; title: string }) {
  const url = frameUrl(workspace.embed_url);
  const origin = canvasOrigin(workspace.embed_url);
  const [saved, setSaved] = useState<{ nodes: number; edges: number } | null>(null);

  useEffect(() => {
    const on = (e: MessageEvent) => {
      if (e.origin !== origin) return;
      const m = savedMessage(e.data, workspace.session_id);
      if (m) setSaved(m);
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, [origin, workspace.session_id]);

  if (!url) {
    return (
      <p className="mt-4 rounded-xl border border-line bg-surface px-4 py-3 text-sm text-ink-soft" role="status">
        The design canvas could not be opened. Talk the panel through your design in words instead.
      </p>
    );
  }
  return (
    <section aria-label="Design canvas" className="mt-4">
      <div className="overflow-hidden rounded-2xl border border-line bg-surface">
        <iframe
          title={`Design canvas: ${title}`}
          src={url}
          className="block h-[34rem] w-full border-0"
          // M08 is a first-party page; it needs scripts and its own storage, and nothing else.
          sandbox="allow-scripts allow-same-origin allow-forms allow-modals"
          allow="clipboard-write"
        />
      </div>
      <p className="mt-2 px-1 text-2xs text-ink-faint" role="status">
        {saved ? `Saved: ${saved.nodes} items, ${saved.edges} arrows. ` : ""}
        Draw here and explain as you go. What you send the panel includes your design as it stands.
      </p>
    </section>
  );
}
