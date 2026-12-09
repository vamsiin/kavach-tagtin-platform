import { useEffect, useMemo, useRef, useState } from "react";
import type { DocType, InputDocument, Element, SipImport, SurveyImport, DirectionImport, RfSurveyImport } from "../types";
import { api } from "../api";
import { useCan } from "../auth/AuthContext";
import { DxfReviewPanel } from "./DxfReviewPanel";

interface Props {
  stationId: number;
  readOnly: boolean;
  existingElements: Element[];
  onRegistersChanged: () => Promise<void>;
}

function fmtSize(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** FR-001: SIP / Site Survey / RFID Allocation Chart / Adjacent Layout / ToC uploads,
 *  kept as immutable revisions. FR-002: DXF import entry point. */
export function InputsPanel({ stationId, readOnly, existingElements, onRegistersChanged }: Props) {
  const can = useCan();
  // readOnly already folds in status, role and designer assignment (see App.tsx)
  const canUpload = !readOnly && can("inputs.upload");

  const [types, setTypes] = useState<DocType[]>([]);
  const [docs, setDocs] = useState<InputDocument[]>([]);
  const [docType, setDocType] = useState("SIP");
  const [versionLabel, setVersionLabel] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [sipResult, setSipResult] = useState<SipImport | null>(null);
  const [surveyResult, setSurveyResult] = useState<SurveyImport | null>(null);
  const [dirResult, setDirResult] = useState<DirectionImport | null>(null);
  const [rfResult, setRfResult] = useState<RfSurveyImport | null>(null);
  const [dxfDocId, setDxfDocId] = useState<number | null>(null);
  const [dxfFile, setDxfFile] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const dxfInput = useRef<HTMLInputElement>(null);

  async function reload() {
    setDocs(await api.listDocuments(stationId));
  }

  useEffect(() => {
    api.listDocTypes().then(setTypes).catch((e) => setError(String(e)));
  }, []);
  useEffect(() => {
    setDxfDocId(null);
    setDxfFile(null);
    reload().catch((e) => setError(String(e)));
  }, [stationId]);

  const typeLabel = (code: string) => types.find((t) => t.code === code)?.label ?? code;
  const selectedType = types.find((t) => t.code === docType);
  const currentByType = useMemo(() => {
    const m: Record<string, InputDocument> = {};
    for (const d of docs) if (d.is_current) m[d.doc_type] = d;
    return m;
  }, [docs]);
  const visibleDocs = showHistory ? docs : docs.filter((d) => d.is_current);

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const doc = await api.uploadDocument(stationId, file, docType, versionLabel, notes);
      setVersionLabel("");
      setNotes("");
      await showSipResult(doc.sip_import ?? null);
      await showSurveyResult(doc.survey_import ?? null);
      await showDirResult(doc.direction_import ?? null);
      await showRfResult(doc.rf_survey_import ?? null);
      await reload();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }

  /** A SIP fills the Lines, Adjacent stations and border lines: show what was added, and refresh the registers. */
  async function showSipResult(r: SipImport | null) {
    setSipResult(r);
    if (r && (r.lines_added.length || r.adjacent_added.length || r.borders_added.length || r.centre_set)) {
      await onRegistersChanged();
    }
  }

  /** A Site Survey fills the Elements with their chainages: show what was added, and refresh the registers. */
  async function showSurveyResult(r: SurveyImport | null) {
    setSurveyResult(r);
    if (r && (r.elements_added.length || (r.tags_created ?? 0) || (r.tins_created ?? 0))) await onRegistersChanged();
  }

  /** The RFID layout's tag numbers (odd = DN, even = UP) give each signal's direction. */
  async function showDirResult(r: DirectionImport | null) {
    setDirResult(r);
    if (r && (r.elements_updated.length || (r.tags_created ?? 0) || (r.tins_created ?? 0))) await onRegistersChanged();
  }

  /** The RF field survey (RSSI survey and tower plan): its BORDER POINT rows give the borders and the border tags. */
  async function showRfResult(r: RfSurveyImport | null) {
    setRfResult(r);
    if (r && (r.borders_updated.length || r.border_tags.length)) await onRegistersChanged();
  }

  async function handleReadBorders(d: InputDocument) {
    setError(null);
    try {
      await showRfResult(await api.importBorders(stationId, d.id));
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleReadDirections(d: InputDocument) {
    setError(null);
    try {
      await showDirResult(await api.importDirections(stationId, d.id));
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleReadSurvey(d: InputDocument) {
    setError(null);
    try {
      await showSurveyResult(await api.importSurvey(stationId, d.id));
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleReadSip(d: InputDocument) {
    setError(null);
    try {
      await showSipResult(await api.importSip(stationId, d.id));
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleDelete(d: InputDocument) {
    if (!confirm(`Delete ${typeLabel(d.doc_type)} rev ${d.revision} (${d.original_filename})?`)) return;
    setError(null);
    try {
      await api.deleteDocument(stationId, d.id);
      await reload();
    } catch (err) {
      setError(String(err));
    }
  }

  function handleDxfPicked(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setDxfDocId(null);
    setDxfFile(file);
  }

  return (
    <>
      <div className="panel">
        <div className="panel-header">
          <h3>Design Inputs</h3>
          <label className="checkbox-label">
            <input type="checkbox" checked={showHistory} onChange={(e) => setShowHistory(e.target.checked)} />
            Show superseded revisions
          </label>
        </div>
        <p className="muted small">
          Source documents this layout is derived from. Re-uploading a type creates a new revision; older
          revisions are kept because tags and past workflow submissions may trace to them.
        </p>

        <div className="input-checklist">
          {types.filter((t) => t.code !== "OTHER").map((t) => (
            <span key={t.code} className={`badge ${currentByType[t.code] ? "pass" : t.required ? "fail" : "na"}`}>
              {t.label}{currentByType[t.code] ? ` · rev ${currentByType[t.code].revision}` : t.required ? " · missing" : ""}
            </span>
          ))}
        </div>

        {canUpload && (
          <div className="inline-form wrap">
            <select value={docType} onChange={(e) => setDocType(e.target.value)}>
              {types.map((t) => <option key={t.code} value={t.code}>{t.label}</option>)}
            </select>
            <input placeholder="Drawing rev label (e.g. SIP Rev-3)" value={versionLabel}
              onChange={(e) => setVersionLabel(e.target.value)} />
            <input placeholder="Notes (optional)" value={notes} onChange={(e) => setNotes(e.target.value)} />
            <button onClick={() => fileInput.current?.click()} disabled={busy}>
              {busy ? "Uploading…" : "Upload file"}
            </button>
            <input ref={fileInput} type="file" style={{ display: "none" }}
              accept={selectedType?.extensions.join(",")} onChange={handleUpload} />
            <button className="secondary" onClick={() => dxfInput.current?.click()}>Import DXF…</button>
            <input ref={dxfInput} type="file" accept=".dxf" style={{ display: "none" }} onChange={handleDxfPicked} />
          </div>
        )}
        {readOnly && <p className="muted small">Inputs are read-only for you here: the station is not in Draft, your role cannot upload, or another designer is assigned.</p>}
        {error && <div className="error">{error}</div>}
        {sipResult && (
          <div className={sipResult.read ? "status-banner ok" : "status-banner fail"}>
            {!sipResult.read ? <>The SIP could not be read for lines and neighbouring stations: {sipResult.reason}</> : (
              <>
                <strong>SIP read.</strong>{" "}
                {sipResult.lines_added.length + sipResult.adjacent_added.length + sipResult.borders_added.length === 0
                  ? "Nothing new to add: the Lines, Adjacent stations and border lines are already in the Registers."
                  : "Added to the Registers:"}
                {sipResult.centre_set && <div>Station centre line: {sipResult.centre_m} m</div>}
                {sipResult.lines_added.length > 0 && <div>Lines: {sipResult.lines_added.join(", ")}</div>}
                {sipResult.adjacent_added.length > 0 && <div>Adjacent stations: {sipResult.adjacent_added.join("; ")}</div>}
                {sipResult.borders_added.length > 0 && <div>Border lines: {sipResult.borders_added.join("; ")}</div>}
                {(sipResult.lines_added.length > 0 || sipResult.borders_added.length > 0) && (
                  <div className="muted small">
                    A SIP is not to scale and gives no chainages: each line's start and end, and each border's location, are
                    provisional. Confirm them from the RFID layout or the survey.
                  </div>
                )}
                {sipResult.warnings.map((w, i) => <div key={i} className="muted small">⚠ {w}</div>)}
              </>
            )}
            <button className="link-btn" onClick={() => setSipResult(null)}>Dismiss</button>
          </div>
        )}

        {rfResult && (
          <div className={rfResult.read && !rfResult.reason ? "status-banner ok" : "status-banner fail"}>
            {rfResult.reason ? <>Borders were not read from the survey: {rfResult.reason}</> : (
              <>
                <strong>RF survey read</strong>: {rfResult.borders_found} border point(s) for this station.{" "}
                {rfResult.borders_updated.length === 0 ? "No border line was changed." : `Borders set: ${rfResult.borders_updated.join("; ")}.`}
                {rfResult.border_tags.length > 0 && <div>Border tags marked: {rfResult.border_tags.join(", ")}</div>}
                {rfResult.communication.map((c, i) => <div key={"c" + i} className="muted small">{c}</div>)}
                {rfResult.warnings.map((w, i) => <div key={"w" + i} className="muted small">⚠ {w}</div>)}
                <div className="muted small">Borders the survey does not mark keep their provisional place: confirm them from the RFID layout.</div>
              </>
            )}
            <button className="link-btn" onClick={() => setRfResult(null)}>Dismiss</button>
          </div>
        )}
        {dirResult && (
          <div className={dirResult.read && !dirResult.reason ? "status-banner ok" : "status-banner fail"}>
            {dirResult.reason ? <>Directions were not read: {dirResult.reason}</> : (
              <>
                <strong>Directions read</strong> from {dirResult.tags_read} tag numbers (odd = DN, even = UP).{" "}
                {dirResult.elements_updated.length === 0
                  ? "No signal needed a direction."
                  : `${dirResult.elements_updated.length} signals and boards set: ${dirResult.elements_updated.join("; ")}.`}
                {(dirResult.tags_created ?? 0) + (dirResult.tins_created ?? 0) > 0 && (
                  <div><strong>Proposed:</strong> {dirResult.tags_created} tags and {dirResult.tins_created} TINs.</div>
                )}
                {dirResult.unmatched.length > 0 && (
                  <div className="muted small">No tag at the chainage of: {dirResult.unmatched.join(", ")}</div>
                )}
                {(dirResult.proposal_warnings ?? []).map((w, i) => <div key={i} className="muted small">⚠ {w}</div>)}
              </>
            )}
            <button className="link-btn" onClick={() => setDirResult(null)}>Dismiss</button>
          </div>
        )}
        {surveyResult && (
          <div className={surveyResult.read && !surveyResult.reason ? "status-banner ok" : "status-banner fail"}>
            {surveyResult.reason ? <>The Site Survey was not read into the Elements: {surveyResult.reason}</> : (
              <>
                <strong>Site Survey read</strong> ({surveyResult.rows} distances, station centre {surveyResult.centre_m} m).{" "}
                {surveyResult.elements_added.length === 0
                  ? "Nothing new to add: those elements are already in the Registers."
                  : `${surveyResult.elements_added.length} elements added with their chainages:`}
                {surveyResult.elements_added.length > 0 && <div className="muted small">{surveyResult.elements_added.join("; ")}</div>}
                {surveyResult.elements_added.length > 0 && (
                  <div className="muted small">
                    The survey does not say which line an element stands on, which end of points is the A-end, a signal's lamps
                    or whether a plain "S3" is a starter: each added element says what to confirm in its remarks. Assign the lines
                    in Registers &gt; Elements.
                  </div>
                )}
                {(surveyResult.tags_created ?? 0) + (surveyResult.tins_created ?? 0) > 0 && (
                  <div>
                    <strong>Proposed:</strong> {surveyResult.tags_created} tags and {surveyResult.tins_created} TINs, from the rules and the
                    allotment chart (marked "Proposed" in their remarks). The lines were taken from the way the survey measures from each
                    signal, so check them in Registers &gt; Elements; points and anything the survey does not place are still to do.
                  </div>
                )}
                {(surveyResult.proposal_warnings ?? []).map((w, i) => <div key={"p" + i} className="muted small">⚠ {w}</div>)}
                {surveyResult.warnings.map((w, i) => <div key={i} className="muted small">⚠ {w}</div>)}
              </>
            )}
            <button className="link-btn" onClick={() => setSurveyResult(null)}>Dismiss</button>
          </div>
        )}

        <table className="register-table">
          <thead>
            <tr><th>Type</th><th>Rev</th><th>Label</th><th>File</th><th>Size</th><th>Uploaded</th><th>SHA-256</th><th></th></tr>
          </thead>
          <tbody>
            {visibleDocs.map((d) => (
              <tr key={d.id} className={d.is_current ? "" : "row-superseded"}>
                <td>{typeLabel(d.doc_type)}</td>
                <td>{d.revision}{!d.is_current && <span className="muted small"> (superseded)</span>}</td>
                <td>{d.version_label ?? "—"}</td>
                <td>
                  <button className="link-btn" onClick={() => api.downloadDocument(stationId, d).catch((e) => setError(String(e)))}>
                    {d.original_filename}
                  </button>
                  {d.notes && <div className="muted small">{d.notes}</div>}
                </td>
                <td>{fmtSize(d.size_bytes)}</td>
                <td>{d.uploaded_by}<div className="muted small">{d.uploaded_at.slice(0, 16).replace("T", " ")}</div></td>
                <td><code title={d.sha256}>{d.sha256.slice(0, 10)}…</code></td>
                <td className="row-actions">
                  {d.doc_type === "RSSI_REPORT" && canUpload && (
                    <button className="link-btn" onClick={() => handleReadBorders(d)}
                      title="Read the BORDER POINT rows of the RF field survey: the borders, the border tags and the communication entry / exit">Read borders</button>
                  )}
                  {d.doc_type === "RFID_ALLOCATION_CHART" && canUpload && (
                    <button className="link-btn" onClick={() => handleReadDirections(d)}
                      title="Read the tag numbers and chainages in this RFID layout: odd = DN, even = UP gives each signal's direction">Read directions</button>
                  )}
                  {d.doc_type === "SITE_SURVEY" && canUpload && (
                    <button className="link-btn" onClick={() => handleReadSurvey(d)}
                      title="Add the Elements (signals, points, boards ...) with their chainages that are not yet in the Registers">Fill Registers</button>
                  )}
                  {d.doc_type === "SIP" && canUpload && (
                    <button className="link-btn" onClick={() => handleReadSip(d)}
                      title="Add the Lines, Adjacent stations and border lines that are not yet in the Registers">Fill Registers</button>
                  )}
                  {d.original_filename.toLowerCase().endsWith(".dxf") && (
                    <button className="link-btn" onClick={() => { setDxfFile(null); setDxfDocId(d.id); }}>Review DXF</button>
                  )}
                  {canUpload && <button className="link-btn danger" onClick={() => handleDelete(d)}>Delete</button>}
                </td>
              </tr>
            ))}
            {visibleDocs.length === 0 && (
              <tr><td colSpan={8} className="muted">No design inputs uploaded yet.</td></tr>
            )}
          </tbody>
        </table>
      </div>

      {(dxfFile || dxfDocId !== null) && (
        <DxfReviewPanel
          stationId={stationId}
          file={dxfFile}
          documentId={dxfDocId}
          canCommit={canUpload}
          existingElements={existingElements}
          onClose={() => { setDxfFile(null); setDxfDocId(null); }}
          onImported={async (docId) => { setDxfFile(null); setDxfDocId(docId); await reload(); }}
          onCommitted={async () => { await onRegistersChanged(); }}
        />
      )}
    </>
  );
}
