import { useState } from "react";
import { api } from "../api";
import type { TinProposal } from "../types";

/** Propose the block and station TINs from the Elements (on their lines), the borders and the allotment chart. Shows the
 *  proposal first; nothing is added until confirmed. */
export function TinProposalButton({ stationId, onDone }: { stationId: number; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run() {
    setBusy(true); setError(null); setMsg(null);
    try {
      const plan: TinProposal = await api.proposeTins(stationId, false);
      if (plan.tins.length === 0) { setMsg("Nothing to propose." + (plan.warnings.length ? ` ${plan.warnings.join(" ")}` : "")); return; }
      const numbered = plan.tins.filter((t) => t.tin_no != null).length;
      const block = plan.tins.filter((t) => t.section_type === "Block").length;
      if (!confirm(`Add ${numbered} proposed TINs (${block} block, ${plan.tins.length - block} station)?\n\nNumbered from the allotment chart ` +
                   `and marked "Proposed" in their remarks. A TIN shared through a turnout, or split at one for the permitted routes, is ` +
                   `set by the designer from the ToC.` + (plan.warnings.length ? `\n\n${plan.warnings.join("\n")}` : ""))) return;
      const done = await api.proposeTins(stationId, true);
      setMsg(`Added ${done.created} TINs.` + (done.warnings.length ? ` ${done.warnings.join(" ")}` : ""));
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
        title="Propose the block TINs (border to the home signal / advanced starter) and the station TINs (cut at each signal), numbered from the allotment chart">
        {busy ? "Working…" : "Propose TINs"}
      </button>
      {msg && <span className="muted small"> {msg}</span>}
      {error && <span className="error"> {error}</span>}
    </span>
  );
}
