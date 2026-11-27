import React, { useEffect, useState, useRef } from 'react';
import Dropdown from './Dropdown';
import IconButton from './IconButton';
import { nitraApi, formatWib } from '../api';
import FeedingPicker, { parseFeeding, wibInput } from './FeedingPicker';
import { PARAMETERS, valueLabel } from './TreatmentLog';
import { ActionButton } from './Modal';

export default function RecheckPicker({ pondId, action, performedAt, identity, demo, demoReadings, disabled, selection, onSelection, onRecorded, onDraftChange, onReadingSaved }) {
  const [code, setCode] = useState(action.alertParameterCode || action.evaluationParameterCode || 'DO');
  const [rows, setRows] = useState([]);
  const [recorded, setRecorded] = useState(null);
  const [error, setError] = useState('');
  const [recordError, setRecordError] = useState('');
  const [info, setInfo] = useState('');
  const [loading, setLoading] = useState(false);
  const [manual, setManual] = useState(false);
  const [value, setValue] = useState('');
  const [time, setTime] = useState(() => wibInput(Date.now()));
  const [saving, setSaving] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const lock = useRef(false);
  let from = null;
  try {
    const performed = action.performedAt && performedAt === wibInput(action.performedAt) ? action.performedAt : parseFeeding(performedAt, 'Treatment time');
    if (performed) from = new Date(Math.max(Date.parse(performed), action.decisionType === 'manual_action' ? -Infinity : Date.parse(action.createdAt) - 5000)).toISOString();
  } catch {}
  const parameter = PARAMETERS[code];
  const validReading = row => row.parameterCode === code && row.validationStatus === 'valid' && Number.isFinite(row.value) && Date.parse(row.recordedAt) >= Date.parse(from) && Date.parse(row.recordedAt) <= Date.now();
  const candidates = from ? [...(recorded ? [recorded] : []), ...rows].filter(validReading).filter((item, index, list) => list.findIndex(other => other.readingId === item.readingId) === index).sort((a,b) => Date.parse(b.recordedAt) - Date.parse(a.recordedAt)) : [];
  const selected = candidates.find(row => row.readingId === selection);

  useEffect(() => {
    setRows([]); setError('');
    if (!from) { setLoading(false); return; }
    if (demo) {setRows(demoReadings || []); setLoading(false); return;}
    const controller = new AbortController();
    setLoading(true);
    nitraApi.readings(pondId, code, from, controller.signal).then(result => {
      if (!controller.signal.aborted) setRows(result.readings || []);
    }).catch(err => {if (!controller.signal.aborted) setError(err.message);}).finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [pondId, code, from, demo, refresh]);

  useEffect(() => {
    onDraftChange(manual);
    return () => onDraftChange(false);
  }, [manual, onDraftChange]);

  async function record() {
    if (lock.current || disabled || !from) return;
    setRecordError(''); setInfo('');
    let timestamp;
    try {
      timestamp = parseFeeding(time, 'Recheck time');
      if (time === wibInput(Date.now())) timestamp = new Date().toISOString();
      if (!timestamp || Date.parse(timestamp) < Date.parse(from)) throw new Error('Recheck time must be at or after the treatment and action creation.');
      if (!/^-?(?:\d+(?:\.\d{1,3})?|\.\d{1,3})$/.test(value) || Number(value) < parameter.min || Number(value) > parameter.max) throw new Error(`Enter a value from ${parameter.min} to ${parameter.max}, with at most three decimal places.`);
      if (!demo && !identity?.userId) throw new Error('Sign in again to record a reading.');
    } catch (err) { setRecordError(err.message); return; }
    lock.current = true; setSaving(true); onRecorded(true);
    try {
      const result = demo ? { readingId: `DEMO-${crypto.randomUUID()}`, validationStatus: 'valid' } : await nitraApi.recordReading(pondId, { sourceType: 'manual', sourceIdentifier: `user:${identity.userId}`, recordedAt: timestamp, measurements: [{parameterCode: code, value: Number(value), unit: parameter.unit}] });
      if (!demo) onReadingSaved?.();
      if (result.validationStatus !== 'valid') {setInfo('Reading saved, but it did not pass validation and cannot be linked.');return;}
      setRecorded({ readingId: result.readingId, parameterCode: code, value: Number(value), unit: parameter.unit, recordedAt: timestamp, sourceType: demo ? 'simulation' : 'manual', validationStatus: 'valid' });
      onSelection(result.readingId); setManual(false); setInfo('Reading recorded and selected. Save the treatment to link it.'); setRefresh(n => n + 1);
    } catch (err) {setRecordError(`${err.message} Refresh readings before retrying if the submission outcome is uncertain.`);}
    finally {lock.current = false; setSaving(false); onRecorded(false);}
  }

  return <section className="treatment-recheck">
    <div className="treatment-section-heading"><h3>Water quality recheck</h3><IconButton label="Refresh readings" disabled={disabled || saving || !from || loading} onClick={() => setRefresh(n => n + 1)}/></div>
    <Dropdown label="Parameter" value={code} disabled={disabled || saving || !!action.alertParameterCode} onChange={value => {setCode(value);onSelection('');setRecorded(null);setInfo('');}} options={Object.entries(PARAMETERS).map(([value, item]) => ({value, label: item.label}))}/>
    <Dropdown label="Validated recheck reading (optional)" disabled={disabled || saving || !from || loading || !candidates.length} value={selected?.readingId || ''} onChange={onSelection} options={[{value: '', label: loading ? 'Loading readings…' : !from ? 'Set the treatment time first' : candidates.length ? 'Select a reading' : 'No eligible readings'}, ...candidates.map(row => ({value: row.readingId, label: `${valueLabel(row.value, row.parameterCode)} · ${formatWib(row.recordedAt)} · ${row.sourceType}`}))]}/>
    {from && !loading && !error && !candidates.length ? <p className="modal-note" role="status">Refresh after a new reading is recorded ({formatWib(from)} WIB or later), or link one later.</p> : <p className="modal-note">Choose a valid reading at or after treatment, and after any linked alert reading.</p>}
    {action.alertType === 'predictive' && action.evaluationStatus !== 'unavailable' && <p className="modal-note">Predictive-only alert: rechecks do not establish treatment impact.</p>}
    {selection && !selected && !loading && <p className="modal-note">The selected reading is no longer eligible. <button type="button" className="command-review" onClick={()=>onSelection('')}>Clear selection</button></p>}
    {error && <p className="form-error" role="alert">Unable to load readings: {error}</p>}
    {info && <p className="treatment-info" role="status">{info}</p>}
    {!manual && import.meta.env.VITE_HOSTED_DEMO === 'true' && pondId === 'P001' && !demo && <p className="modal-note">Select a subsequent simulated reading to recheck P001.</p>}
    {!manual && !(import.meta.env.VITE_HOSTED_DEMO === 'true' && pondId === 'P001' && !demo) && <ActionButton className="btn-secondary manual-reading-button" icon="plus" disabled={disabled || saving || !from} onClick={() => {setManual(true);setRecordError('');}}>Record a manual reading</ActionButton>}
    {manual && <div className="treatment-measurement">
      {!demo && pondId === 'P001' && <p className="aerator-warning" role="status">Manual readings in P001 can interrupt synthetic forecasts and the scenario runner. Prefer a simulated recheck; record only real observations here.</p>}
      <label className="field"><span>{parameter.label}{parameter.unit ? ` (${parameter.unit})` : ''}</span><input type="text" inputMode="decimal" value={value} disabled={disabled || saving} onChange={e => setValue(e.target.value)} placeholder="Enter measured value"/></label>
      <FeedingPicker label="Recheck time" value={time} onChange={setTime} disabled={disabled || saving}/>
      {recordError && <p role="alert" className="form-error">{recordError}</p>}
      <div className="treatment-inline-actions"><ActionButton className="btn-secondary" disabled={saving} onClick={() => setManual(false)}>Cancel reading</ActionButton><ActionButton className="btn-primary" disabled={saving || disabled || !value || !time} onClick={record}>{saving ? 'Recording…' : 'Record reading'}</ActionButton></div>
    </div>}
  </section>;
}
