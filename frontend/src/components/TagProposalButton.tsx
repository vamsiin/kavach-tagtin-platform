import { useState } from "react";
import { api } from "../api";
import type { TagProposal } from "../types";

/** Propose the tags the design rules call for, from the Elements (each on its line): foot tags, approach tags, turnout tags,
 *  gate tags and spacing tags, numbered from the allotment chart. Shows the proposal first; nothing is added until confirmed. */
export function TagProposalButton({ stationId, onDone }: { stationId: number; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true); setError(null); setMsg(null);
    try {
      const plan: TagProposal = await api.proposeTags(stationId, false);
      const numbered = plan.tags.filter((t) => t.number != null).length;
      const by: Record<string, number> = {};
      plan.tags.forEach((t) => { by[t.tag_type] = (by[t.tag_type] ?? 0) + 1; });
      const summary = Object.entries(by).map(([k, v]) => `${v} ${k}`).join(", ") || "none";
      if (plan.tags.length === 0) { setMsg("Nothing to propose: every tag the rules call for is already there."); return; }
      if (!confirm(`Add ${numbered} proposed tags (${summary})?\n\nThey are numbered from the allotment chart and marked "Proposed" in their remarks. ` +
                   `Check each against the layout.` + (plan.warnings.length ? `\n\n${plan.warnings.join("\n")}` : ""))) return;
      const done = await api.proposeTags(stationId, true);
      setMsg(`Added ${done.created} tags.` + (done.warnings.length ? ` ${done.warnings.join(" ")}` : ""));
      await onDone();
    } catch (e) {
      setError(String(e).replace(/^Error: /, ""));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="inline-form">
      <button type="button" className="secondary" disabled={busy} onClick={run}
        title="Propose the foot, approach, turnout, gate and spacing tags the design rules call for, from the Elements (they need their lines)">
        {busy ? "Working…" : "Propose tags"}
      </button>
      {msg && <span className="muted small"> {msg}</span>}
      {error && <span className="error"> {error}</span>}
    </span>
  );
}
