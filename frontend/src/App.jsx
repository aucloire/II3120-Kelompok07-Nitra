import React, { useCallback, useEffect, useRef, useState } from 'react';
import IconButton from './components/IconButton';
import { api, nitraApi, formatWib, safeNumber, formatThreshold } from './api';
import { isTransient, retryDelay, startPolling } from './polling';
import { advanceRefresh, INITIAL_REFRESH, CONTEXT_INTERVAL_MS } from './dashboardRefresh';
import { demoPonds, makeDemoData } from './demo';
import Icon from './components/Icons';
import TrendChart from './components/TrendChart';
import Modal, { ActionButton } from './components/Modal';
import PondSettings from './components/PondSettings';
import Notifications from './components/Notifications';
import TreatmentDialog from './components/TreatmentDialog';
import TreatmentLog from './components/TreatmentLog';
import waterDrop from './assets/nitra-water-drop.svg';
import pondContour from './assets/pond-contour.svg';

const DEMO = import.meta.env.VITE_DEMO_MODE === 'true';
const HOSTED = import.meta.env.VITE_HOSTED_DEMO === 'true';
const AERATOR_ID = 'AER-001';
const inFlight = command => ['queued', 'dispatched'].includes(command?.commandStatus);
const failed = command => ['failed', 'expired'].includes(command?.commandStatus);
const commandTone = command => failed(command) ? 'danger' : command?.commandStatus === 'executed' ? (command.confirmationLevel === 'physical_verified' ? 'success' : 'neutral') : command ? 'warning' : 'neutral';
const actorLabel = command => command?.actor ? `${command.actor.username || command.actor.userId || 'Development key'} · ${command.actor.role.replaceAll('_', ' ')}` : '—';
const commandMessage = command => {
  if (!command) return 'No command recorded';
  if (command.commandStatus === 'expired') return 'Command expired; execution not confirmed';
  if (command.commandStatus === 'failed') return 'Execution failed; check the device';
  if (command.commandStatus === 'executed') return command.confirmationLevel === 'physical_verified' ? 'Physically verified' : 'Controller reported; physical state unverified';
  return command.commandStatus === 'dispatched' ? 'Dispatched; awaiting execution' : 'Queued; awaiting controller';
};
const CODES = ['DO', 'TEMPERATURE', 'PH', 'SALINITY'];
const LABELS = { DO: 'Dissolved Oxygen (DO)', TEMPERATURE: 'Water Temperature', PH: 'Water pH', SALINITY: 'Salinity' };
const UNITS = { DO: 'mg/L', TEMPERATURE: '°C', PH: '', SALINITY: 'ppt' };
const ICONS = { DO: 'drop', TEMPERATURE: 'thermometer', PH: 'beaker', SALINITY: 'waves' };
const INITIAL = { readings: [], predictions: [], thresholds: [], history: [], alerts: [], recommendations: [], actions: [], myActions: [], devices: [], context: null, aerator: null };

function dateFromRange(range) {
  return new Date(Date.now() - (range === '7D' ? 7 * 24 : range === '24H' ? 24 : 6) * 3600 * 1000).toISOString();
}
const readingFor = (data, code) => data.readings.find(x => x.parameterCode === code);
const forecastFor = (data, code) => data.predictions.find(x => x.parameterCode === code);
const thresholdFor = (data, code) => data.thresholds.find(x => x.parameterCode === code);

function Badge({ children, tone = 'neutral', dot = true }) {
  return <span className={`badge ${tone}`}>{dot && <span className="badge-dot" />}{children}</span>;
}

function ThresholdText({ threshold, code }) {
  if (!threshold) return 'Target not configured';
  const unit = threshold.unit ? ` ${threshold.unit}` : '';
  const lo = threshold.minValue, hi = threshold.maxValue;
  if (lo != null && hi != null) return `Target: ${formatThreshold(lo)}–${formatThreshold(hi)}${unit}`;
  if (lo != null) return `Target: ≥ ${formatThreshold(lo)}${unit}`;
  if (hi != null) return `Target: ≤ ${formatThreshold(hi)}${unit}`;
  return `Target not configured for ${code}`;
}

function MetricCard({ code, data, hybridDemo = false }) {
  const reading = readingFor(data, code);
  const forecast = forecastFor(data, code);
  const threshold = thresholdFor(data, code);
  const usableReading = reading?.validationStatus === 'valid' && reading?.freshnessStatus === 'fresh' && ['normal','warning'].includes(reading?.parameterStatus) && Number.isFinite(reading?.value);
  const usablePrediction = !hybridDemo && forecast?.predictionStatus === 'valid' && ['normal','warning'].includes(forecast?.riskStatus) && Number.isFinite(forecast?.predictedValue) && (DEMO || (forecast?.targetAt && new Date(forecast.targetAt).getTime() > Date.now()));
  const badData = !usableReading;
  const warning = (usableReading && reading.parameterStatus === 'warning') || (usablePrediction && forecast.riskStatus === 'warning');
  const status = badData ? (reading?.validationStatus === 'valid' && reading?.freshnessStatus === 'stale' ? 'Stale' : reading?.validationStatus === 'invalid' ? 'Invalid' : reading?.validationStatus === 'pending' ? 'Pending' : 'Unavailable') : warning ? 'Warning' : 'Normal';
  const tone = badData ? 'neutral' : warning ? 'warning' : 'success';
  return (
    <div className={`metric-card ${warning?'metric-warning':''}`}>
      <div className="metric-heading"><span className="metric-icon"><Icon name={ICONS[code]} size={18}/></span><span className="metric-title">{LABELS[code]}</span><Badge tone={tone}>{status}</Badge></div>
      <div className="metric-body">
        <div className="metric-measure"><span className="metric-label">{hybridDemo && code==='SALINITY' ? 'Not implemented' : hybridDemo && code==='DO' && reading?.sourceType==='simulation' ? 'Synthetic DO dataset' : DEMO ? 'Demo reading' : reading?.sourceType === 'iot' ? 'Actual (Sensor)' : reading?.sourceType === 'simulation' ? 'Simulated reading' : reading?.sourceType === 'manual' ? 'Manual reading' : 'Reading unavailable'}</span><div className="metric-value-line"><strong>{usableReading ? safeNumber(reading.value) : '—'}</strong><span className="unit">{UNITS[code]}</span>{code==='DO'&&usableReading&&<span className={reading.parameterStatus==='warning'?'reading-warning':'reading-normal'}>{reading.parameterStatus==='warning'?'Warning':'Normal'}</span>}</div></div>
        <div className="metric-measure forecast-measure"><span className="metric-label">{hybridDemo?'Forecast unavailable':DEMO?'Demo forecast':['demo-do-','demo-ph-','demo-temperature-'].some(prefix=>forecast?.modelVersion?.startsWith(prefix))?`Demo AI forecast (+${forecast.horizonMinutes}m)`:`Forecast (+${forecast?.horizonMinutes ?? '—'}m AI)`}</span><div className="metric-value-line"><strong className={warning?'value-warn':''}>{usablePrediction ? safeNumber(forecast.predictedValue) : '—'}</strong><span className={warning?'unit value-warn':'unit'}>{UNITS[code]}</span></div></div>
      </div>
      <div className="metric-foot"><ThresholdText threshold={threshold} code={code}/>{DEMO&&code==='DO'&&warning&&<svg width="69" height="15" viewBox="0 0 69 15" aria-hidden="true"><path d="M1 3 12 5 22 3 31 8 42 7 51 11 60 12 68 14" stroke="#E37C00" strokeWidth="1.5" fill="none"/><circle cx="68" cy="14" r="2" fill="#E37C00"/></svg>}</div>
      {reading && !DEMO && <span className="sr-only">Source {reading.sourceType || 'unavailable'}. Last reading {formatWib(reading.recordedAt)}. Validation {reading.validationStatus}. Freshness {reading.freshnessStatus}.</span>}
    </div>
  );
}

function ModalBody({ modal, close, pending, problem, onAuthorize, onDemoStatus, ponds, selectPond, data, form, setForm, command, role, canControl, retryCommand, openHistory, reviewCommand, statusProblem }) {
  if (!modal) return null;
  const target = modal.target || 'on';
  const modalFooter = (action, actionLabel, disabled = false, secondary = 'Cancel') => <><ActionButton className="btn-secondary" onClick={close}>{secondary}</ActionButton><ActionButton className="btn-primary" disabled={pending || disabled} onClick={action}>{pending ? 'Submitting…' : actionLabel}</ActionButton></>;
  const feedback = problem ? <p role="alert" className="form-error">{problem}</p> : null;
  if (modal.type === 'pond') return <Modal title="Select a pond" detail="Available ponds for this dashboard." onClose={close}>
    <div className="pond-options">{ponds.map(pond => <button className="pond-option" key={pond.pondId} onClick={() => { selectPond(pond.pondId); close(); }}><span className="pond-option-dot"/><span>{pond.pondId} · {pond.pondName}</span></button>)}{!ponds.length&&<p>No ponds available.</p>}</div>
  </Modal>;
  if (modal.type === 'command-target') return <Modal title="Request aerator state" detail={`Pond ${modal.pondId} · ${AERATOR_ID}`} onClose={close} footer={<ActionButton className="btn-secondary" onClick={close}>Cancel</ActionButton>}>
    <p className="modal-explain">Current state is unknown. Choose the requested state explicitly.</p>
    <div className="command-target-options"><ActionButton className="btn-primary" icon="bolt-white" disabled={!canControl} onClick={()=>retryCommand('on')}>Turn ON</ActionButton><ActionButton className="btn-secondary" disabled={!canControl} onClick={()=>retryCommand('off')}>Turn OFF</ActionButton></div>
  </Modal>;
  if (modal.type === 'authorize') {
    const actual = readingFor(data, 'DO');
    const threshold = thresholdFor(data, 'DO')?.minValue;
    const valid = actual?.validationStatus === 'valid' && actual?.freshnessStatus === 'fresh' && Number.isFinite(actual?.value);
    const low = valid && threshold != null && actual.value < threshold;
    const forecast = forecastFor(data, 'DO');
    const risk = data.alerts.some(a => a.status === 'active' && a.parameterCode === 'DO') || (forecast?.predictionStatus === 'valid' && forecast?.riskStatus === 'warning' && (DEMO || new Date(forecast.targetAt).getTime() > Date.now()));
    return <Modal title={`Confirm aerator ${target === 'on' ? 'activation' : 'shutdown'}`} detail={`Pond ${modal.pondId}  ·  Aerator ${AERATOR_ID}`} onClose={close} footer={modalFooter(onAuthorize, `Confirm & Send ${target.toUpperCase()}`, !form.reason.trim() || !canControl)}>
      <p className="modal-explain">Confirm this command to record your decision and request the {target.toUpperCase()} state.</p>
      {target === 'off' && (low || risk || !valid || threshold == null) && <p className="aerator-warning" role="alert">{low ? 'Dissolved oxygen is below the configured minimum.' : risk ? 'An active dissolved oxygen warning requires review.' : 'Current dissolved oxygen safety cannot be established.'} Check pond conditions and follow your operating procedure before shutting down aeration.</p>}
      {data.aerator?.connectionStatus !== 'connected' && <p className="modal-note">Controller connection is not confirmed. A command request does not guarantee execution; check the equipment locally if needed.</p>}
      <label className="field"><span>Reason</span><input value={form.reason} disabled={pending} onChange={e => setForm({...form,reason:e.target.value})} maxLength="500" placeholder="Reason for the aerator command" /></label>
      {!canControl && <p className="modal-note"><Icon name="lock" size={13}/> {statusProblem || 'Control unavailable while another command is active or the device status is unavailable.'}</p>}
      {feedback}
    </Modal>;
  }
  if (modal.type === 'command') {
    const isFailed = failed(command);
    const isDone = command?.commandStatus === 'executed';
    const verified = command?.confirmationLevel === 'physical_verified';
    const title = !command ? 'Command details unavailable' : command.commandStatus === 'expired' ? 'Aerator command expired' : isFailed ? 'Aerator command failed' : isDone ? (verified ? 'Aerator execution verified' : 'Aerator command executed') : command?.commandStatus === 'dispatched' ? 'Command dispatched' : 'Command queued';
    return <Modal title={title} detail={commandMessage(command)} onClose={close}
      footer={DEMO && command && inFlight(command) ? <><ActionButton className="btn-secondary" onClick={()=>onDemoStatus('executed')}>Simulate execution</ActionButton><ActionButton className="btn-secondary" onClick={()=>onDemoStatus('failed')}>Simulate failure</ActionButton></> : <><ActionButton className={isFailed ? 'btn-secondary' : 'btn-primary'} onClick={close}>Done</ActionButton>{isFailed && <ActionButton className="btn-primary" disabled={!canControl} onClick={()=>retryCommand(command.targetState)}>Retry command</ActionButton>}</>}>
      <div className="command-modal-status"><Badge tone={commandTone(command)}>{command?.commandStatus || 'Unavailable'}</Badge><span>Target state {command?.targetState?.toUpperCase() || '—'}</span></div>
      <dl className="command-audit"><dt>Command ID</dt><dd>{command?.commandId || '—'}</dd><dt>Requested by</dt><dd>{actorLabel(command)}</dd><dt>Requested at (WIB)</dt><dd>{formatWib(command?.createdAt)}</dd><dt>Updated at (WIB)</dt><dd>{formatWib(command?.updatedAt)}</dd><dt>Expires at (WIB)</dt><dd>{formatWib(command?.expiresAt)}</dd><dt>Reason</dt><dd>{command?.reason || '—'}</dd></dl>
      {statusProblem && <p className="form-error" role="alert">{statusProblem}</p>}
      <button type="button" className="btn command-action" onClick={openHistory}><Icon name="clock" size={14}/> Command history <Icon name="chevron" className="action-chevron" size={14}/></button>
    </Modal>;
  }
  if (modal.type === 'command-history') return <Modal title="Aerator command history" detail={`Pond ${modal.pondId} · ${AERATOR_ID} · Latest 50 commands`} onClose={close} footer={<ActionButton className="btn-primary" onClick={close}>Done</ActionButton>}>
    {statusProblem && <p className="form-error" role="alert">{statusProblem}</p>}
    <div className="command-history">{(data.aerator?.recentCommands || []).map(item => <button type="button" key={item.commandId} className="command-history-item" onClick={()=>reviewCommand(item.commandId)}><span className="command-history-heading"><strong>Turn {item.targetState.toUpperCase()}</strong><Badge tone={commandTone(item)}>{item.commandStatus}</Badge></span><span>{actorLabel(item)}</span><span>{formatWib(item.createdAt)} WIB</span><span className="command-history-reason">{item.reason}</span></button>)}{!data.aerator?.recentCommands?.length && <p className="modal-note">No command history available.</p>}</div>
  </Modal>;
  return null;
}

function readDashboardPreference(userId) {
  if (!userId) return {};
  try { return JSON.parse(localStorage.getItem(`nitra:dashboard:${userId}`)) || {}; }
  catch { return {}; }
}

export default function App({ identity, onLogout, onInvitations } = {}) {
  const [ponds, setPonds] = useState(DEMO ? demoPonds : []);
  const [pondId, setPondId] = useState(DEMO ? 'P001' : null);
  const [snapshot, setData] = useState(DEMO ? makeDemoData() : INITIAL);
  const [range, setRange] = useState(() => {
    const saved = readDashboardPreference(identity?.userId).range;
    return ['6H', '24H', '7D'].includes(saved) ? saved : '6H';
  });
  const [parameter, setParameter] = useState(() => {
    const saved = readDashboardPreference(identity?.userId).parameter;
    return CODES.includes(saved) ? saved : 'DO';
  });
  useEffect(() => {
    if (DEMO || !identity?.userId || !pondId || !ponds.some(p => p.pondId === pondId)) return;
    try { localStorage.setItem(`nitra:dashboard:${identity.userId}`, JSON.stringify({ pondId, range, parameter })); }
    catch { /* Storage may be disabled. */ }
  }, [identity?.userId, pondId, ponds, range, parameter]);
  const [loading, setLoading] = useState(!DEMO);
  const [error, setError] = useState(null);
  const [historyError, setHistoryError] = useState(null);
  const [demoError, setDemoError] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(!DEMO);
  const [lastRefresh, setLastRefresh] = useState(null);
  const [chartWindow, setChartWindow] = useState(null);
  const [snapshotKey, setSnapshotKey] = useState(null);
  const [historyKey, setHistoryKey] = useState(null);
  const role = DEMO ? 'manager' : identity?.role || null;
  const [modal, setModal] = useState(null);
  const [detailRecord, setDetailRecord] = useState(null);
  const [form, setForm] = useState({ reason: '', actionType: 'recheck', notes: '' });
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState('');
  const [aeratorSnapshot, setAeratorSnapshot] = useState(null);
  const [contextSnapshot, setContextSnapshot] = useState(null);
  const [pondError, setPondError] = useState(null);
  const [submission, setSubmission] = useState(null);
  const submitLock = useRef(false);
  const requestRef = useRef(null);
  const statusSnapshot = aeratorSnapshot?.pondId === pondId ? aeratorSnapshot : null;
  const aeratorStatus = DEMO ? snapshot.aerator : statusSnapshot?.value;
  const statusProblem = DEMO ? '' : pondId === 'P-HYBRID' ? 'No aerator configured for this demonstration pond.' : statusSnapshot?.error || (!statusSnapshot?.value ? 'Aerator status unavailable.' : '');
  const command = aeratorStatus?.latestCommand || null;
  const hybridDemo = !DEMO && pondId === 'P-HYBRID';
  const canControl = Boolean(!hybridDemo && pondId && (DEMO || ['manager','operator'].includes(role)) && aeratorStatus?.isActive !== false && aeratorStatus && !statusProblem && !inFlight(command));
  const [refreshVersions, setRefreshVersions] = useState(INITIAL_REFRESH);
  const { monitoring: refresh, ponds: pondRefresh, history: historyRefresh, context: contextRefresh, aerator: aeratorRefresh } = refreshVersions;
  const invalidate = useCallback(scope => setRefreshVersions(previous => advanceRefresh(previous, scope)), []);
  const contextForPond = contextSnapshot?.pondId === pondId ? contextSnapshot : null;
  const dashboardError = [pondError, error, demoError?.pondId === pondId && demoError.message, contextForPond?.error && `context: ${contextForPond.error}`].filter(Boolean).join(' · ');
  const data = { ...(DEMO ? snapshot : { ...(snapshotKey === pondId ? snapshot : INITIAL), history: historyKey === `${pondId}/${parameter}/${range}` ? snapshot.history : [], context: contextForPond?.value ?? null }), aerator: aeratorStatus || null };
  const pond = ponds.find(p => p.pondId === pondId);

  useEffect(() => {
    if (DEMO) return;
    const controller = new AbortController();
    const load = async () => {
      try {
        const pondList = await nitraApi.ponds(controller.signal);
        if (controller.signal.aborted) return;
        setPonds(pondList.ponds || []);
        setPondId(current => {
          const available = pondList.ponds || [];
          const preferred = readDashboardPreference(identity?.userId).pondId;
          return [current, preferred].find(id => available.some(p => p.pondId === id)) || available[0]?.pondId || null;
        });
        if (!pondList.ponds?.length) setLoading(false);
        setPondError(null);
      } catch (err) { if (!controller.signal.aborted) {setPondError(err.message);setLoading(false);} }
    };
    load();
    return () => controller.abort();
  }, [pondRefresh]);

  useEffect(() => {
    if (!pondId || DEMO) return;
    setContextSnapshot(previous => previous?.pondId === pondId ? previous : null);
    return startPolling(async signal => {
      try {
        const value = await nitraApi.context(pondId, signal);
        if (!signal.aborted) setContextSnapshot({ pondId, value, error: null });
      } catch (err) {
        if (!signal.aborted) setContextSnapshot({ pondId, value: null, error: err.message || 'unavailable' });
        throw err;
      }
    }, { interval: CONTEXT_INTERVAL_MS });
  }, [pondId, contextRefresh]);

  useEffect(() => {
    if (!pondId || DEMO) return;
    const blocked = new Map();
    // Per-resource retry deadlines keep the healthy alert/readings endpoints live.
    const retries = new Map();
    let previousErrors = new Map();
    setLoading(true);
    return startPolling(async signal => {
      const loaders = {
        readings: () => nitraApi.latestReadings(pondId, signal),
        predictions: () => nitraApi.predictions(pondId, signal),
        thresholds: () => nitraApi.thresholds(pondId, signal),
        alerts: () => nitraApi.alerts(pondId, signal),
        recommendations: () => nitraApi.recommendations(pondId, signal),
        actions: () => nitraApi.actions(pondId, signal),
        myActions: () => identity?.role === 'operator' ? nitraApi.myActions(pondId, signal).then(result=>({myActions: result.actions || []})) : Promise.resolve({myActions: []}),
        devices: () => nitraApi.devices(pondId, signal),
      };
      const keys = Object.keys(loaders).filter(key => !blocked.has(key) && (retries.get(key)?.at || 0) <= Date.now());
      const results = await Promise.allSettled(keys.map(key => loaders[key]()));
      if (signal.aborted) return;
      const next = {};
      const errors = new Map(previousErrors);
      results.forEach((result, index) => {
        const key = keys[index];
        if (result.status === 'rejected') {
          const err = result.reason;
          errors.set(key, err?.message || 'unavailable');
          next[key] = INITIAL[key];
          if (!isTransient(err)) blocked.set(key, true);
          else {
            const count = (retries.get(key)?.count || 0) + 1;
            retries.set(key, { count, at: Date.now() + retryDelay(err, count, 30000) });
          }
        } else {
          errors.delete(key);
          retries.delete(key);
          next[key] = result.value?.[key] || [];
        }
      });
      previousErrors = errors;
      setData(previous => ({ ...previous, ...next }));
      setSnapshotKey(pondId);
      setLastRefresh(errors.size ? null : new Date().toISOString());
      setError(errors.size ? [...errors].map(([key, message]) => `${key}: ${message}`).join(' · ') : null);
      setLoading(false);
      if (blocked.size === Object.keys(loaders).length) return null;
    }, { interval: 30000 });
  }, [pondId, refresh, identity?.role]);

  useEffect(() => {
    if (!pondId) return;
    if (DEMO) {
      setData(previous => ({ ...previous, history: makeDemoData(pondId, parameter, range).history }));
      setLoading(false); setHistoryLoading(false); return;
    }
    const key = `${pondId}/${parameter}/${range}`;
    setHistoryLoading(true);
    setHistoryError(null);
    return startPolling(async signal => {
      const to = new Date().toISOString();
      const from = dateFromRange(range);
      try {
        const limit = HOSTED && pondId === 'P001' ? (range === '7D' ? 2100 : range === '24H' ? 300 : 100) : 100;
        const result = await nitraApi.readings(pondId, parameter, from, signal, to, limit);
        if (signal.aborted) return;
        setData(previous => ({ ...previous, history: result.readings || [] }));
        setChartWindow({from,to});
        setHistoryKey(key);
        setHistoryError(null);
      } catch (err) {
        if (signal.aborted) return;
        setData(previous => ({ ...previous, history: [] }));
        setHistoryKey(key);
        setHistoryError(err.message);
        throw err;
      } finally {
        if (!signal.aborted) setHistoryLoading(false);
      }
    }, { interval: HOSTED && pondId === 'P001' ? 300000 : 60000 });
  }, [pondId, parameter, range, historyRefresh]);

  useEffect(() => {
    if (DEMO || !pondId || pondId === 'P-HYBRID') return;
    return startPolling(async signal => {
      try {
        const value = await nitraApi.aerator(pondId, AERATOR_ID, signal);
        if (!signal.aborted) setAeratorSnapshot({pondId, value, error: ''});
        return inFlight(value.latestCommand) ? 5000 : 30000;
      } catch (err) {
        if (!signal.aborted) setAeratorSnapshot(previous => ({pondId, value: previous?.pondId === pondId ? previous.value : null, error: err.message}));
        throw err;
      }
    }, { interval: 5000 });
  }, [pondId, aeratorRefresh]);

  useEffect(() => {
    if (!HOSTED || DEMO || !['P001', 'P-HYBRID'].includes(pondId)) return;
    let lastOrigin = null;
    return startPolling(async signal => {
      try {
        const result = await api(`/demo/tick?pondId=${encodeURIComponent(pondId)}`, { method: 'POST', signal });
        if (signal.aborted) return;
        setDemoError(null);
        const newOrigin = result.latestRecordedAt && result.latestRecordedAt !== lastOrigin;
        if (result.latestRecordedAt) lastOrigin = result.latestRecordedAt;
        if (result.readingsAdded || result.predictionsAdded || newOrigin) invalidate('telemetry');
        return result.nextPollMs;
      } catch (err) {
        if (!signal.aborted) setDemoError({pondId, message: `Synthetic telemetry: ${err.message}`});
        throw err;
      }
    }, { interval: 30000 });
  }, [pondId, aeratorRefresh, invalidate]);

  const open = useCallback((type, extra = {}) => {
    setProblem('');
    requestRef.current = null;
    setForm({ reason: '', actionType:'recheck', notes:'' });
    setModal({type, pondId, ...extra});
  }, [pondId]);
  const close = useCallback(() => { if (!pending) {setModal(null);setDetailRecord(null);setProblem('');} }, [pending]);
  const reload = useCallback(() => invalidate('all'), [invalidate]);
  const retryHistory = useCallback(() => invalidate('history'), [invalidate]);
  const onReadingSaved = useCallback(() => invalidate('reading'), [invalidate]);
  const onSettingsSaved = ({ thresholds, context }) => {
    setData(previous => ({
      ...previous,
      ...(thresholds ? { thresholds: [...previous.thresholds.filter(item => !thresholds.some(change => change.parameterCode === item.parameterCode)), ...thresholds] } : {}),
      ...(DEMO && context ? { context } : {}),
    }));
    if (!DEMO) {
      if (thresholds) {
        // A previous forecast's risk may no longer match the saved limits.
        setData(previous => ({ ...previous, predictions: [], recommendations: [] }));
        invalidate('thresholds');
      }
      if (context) {
        setContextSnapshot({ pondId, value: context, error: null });
        invalidate('context');
      }
    }
  };

  const onAuthorize = async () => {
    if (!form.reason.trim() || pending || submitLock.current || !canControl || modal?.pondId !== pondId) return;
    const target = modal.target || 'on';
    const reason = form.reason.trim();
    const alertId = data.alerts.find(a => a.status === 'active' && a.parameterCode === 'DO')?.alertId;
    const signature = JSON.stringify({target, reason});
    if (requestRef.current?.signature !== signature) requestRef.current = {signature, key:crypto.randomUUID(), body:{targetState:target, reason, logDecision:true, ...(alertId ? {alertId} : {})}};
    const {body, key} = requestRef.current;
    submitLock.current = true;
    setPending(true); setProblem('');
    try {
      if (DEMO) {
        const now = new Date().toISOString();
        const fake = {commandId:`DEMO-${key}`, commandStatus:'queued', targetState:target, confirmationLevel:'unavailable', createdAt:now, updatedAt:now, reason, actor:{username:'Demo manager',role:'manager'}};
        setData(previous => ({...previous, aerator:{...previous.aerator, latestCommand:fake, recentCommands:[fake,...(previous.aerator.recentCommands || [])]}}));
        setModal({type:'command', pondId, commandId:fake.commandId});
      } else {
        const result = await nitraApi.queueCommand(pondId, AERATOR_ID, body, key);
        const accepted = {...result, reason, confirmationLevel:'unavailable'};
        setSubmission({pondId, value:accepted});
        setAeratorSnapshot(previous => ({pondId, value:{...previous?.value, latestCommand:accepted, recentCommands:[accepted,...(previous?.value?.recentCommands || []).filter(item => item.commandId !== accepted.commandId)]}, error:''}));
        setModal({type:'command', pondId, commandId:result.commandId});
        invalidate('activity');
      }
    } catch (e) {
      setProblem(e.status ? e.message : 'Command outcome unavailable. Check command history before retrying.');
      invalidate('aerator');
    } finally { submitLock.current = false; setPending(false); }
  };
  const onTreatmentCreated = action => {
    setData(previous=>({...previous,actions:[action,...previous.actions.filter(item=>item.actionId!==action.actionId)]}));
    setModal({type:'treatment-saved',pondId,actionId:action.actionId,assigned:action.decisionType==='field_check'});
    if (!DEMO) invalidate('activity');
  };
  const onTreatmentChanged = (actionId, result, body) => {
    setData(previous=>({...previous,actions:previous.actions.map(item=>item.actionId===actionId ? {...item,...body,...result,...(DEMO?{events:[...(item.events || []),{eventType:'updated',status:result.status,actorRole:role,actorUsername:'Demo manager',notes:body.notes,createdAt:result.updatedAt}]}:{})} : item)}));
    setData(previous=>({...previous,myActions:(previous.myActions || []).map(item=>item.actionId===actionId ? {...item,...body,...result} : item)}));
    if (!DEMO) invalidate('activity');
  };
  const reviewTreatment = actionId => open('treatment',{actionId});
  const openAssignment = (id, actionId) => {
    setPondId(id);
    setProblem('');
    setModal({type:'treatment',pondId:id,actionId});
  };
  const detailId = modal?.type === 'treatment' ? modal.actionId : null;
  const detailPond = modal?.type === 'treatment' ? modal.pondId : null;
  const currentDetail = detailPond === pondId ? [...data.actions, ...(data.myActions || [])].find(item=>item.actionId===detailId) : null;
  const fetchedDetail = detailRecord?.pondId === detailPond && detailRecord?.actionId === detailId ? detailRecord : null;
  useEffect(() => {
    if (DEMO || !detailId || !detailPond || currentDetail) return;
    const controller = new AbortController();
    nitraApi.action(detailPond,detailId,controller.signal).then(result=>{
      if (!controller.signal.aborted) setDetailRecord({pondId:detailPond,actionId:detailId,action:result.actions?.[0],error:result.actions?.length ? '' : 'Treatment record not found.'});
    }).catch(err=>{if (!controller.signal.aborted) setDetailRecord({pondId:detailPond,actionId:detailId,error:err.message});});
    return ()=>controller.abort();
  }, [detailId,detailPond,Boolean(currentDetail),refresh]);
  const onDemoStatus = status => setData(previous => {
    const aerator = previous.aerator;
    const updated = {...aerator.latestCommand, commandStatus:status, updatedAt:new Date().toISOString(), confirmationLevel:status==='executed'?'controller_reported':'unavailable'};
    return {...previous, aerator:{...aerator, latestCommand:updated, recentCommands:aerator.recentCommands.map(item=>item.commandId===updated.commandId?updated:item), ...(status==='executed'?{reportedState:updated.targetState, confirmationLevel:'controller_reported', physicalStateVerified:false}:{})}};
  });
  const reviewCommand = commandId => { setProblem(''); setModal({type:'command',pondId,commandId}); };
  const selectedCommand = modal?.commandId ? data.aerator?.recentCommands?.find(item=>item.commandId===modal.commandId) || (submission?.pondId===pondId && submission.value.commandId===modal.commandId ? submission.value : null) : command;

  const readingDo = readingFor(data, 'DO');
  const predictionDo = forecastFor(data,'DO');
  const minDo = thresholdFor(data,'DO')?.minValue;
  const predictionCurrent = DEMO || (predictionDo?.targetAt && new Date(predictionDo.targetAt).getTime() > Date.now());
  const validPredictedRisk = !hybridDemo && predictionCurrent && predictionDo?.predictionStatus === 'valid' && predictionDo?.riskStatus === 'warning' && Number.isFinite(predictionDo.predictedValue);
  const activeDoAlert = data.alerts.find(a => a.parameterCode === 'DO' && a.status === 'active');
  const showRisk = Boolean(activeDoAlert || validPredictedRisk);
  const freshDo = readingDo?.validationStatus === 'valid' && readingDo?.freshnessStatus === 'fresh' && Number.isFinite(readingDo.value);
  const lastSync = data.devices.map(d=>d.lastSeenAt).filter(Boolean).sort().at(-1);
  const hasFreshIotData = data.devices.some(d => d.isActive && d.dataFreshnessStatus === 'fresh' && d.statusBasis === 'iot_reading_activity');
  const gatewayLabel = DEMO ? 'ESP32 Gateway: Demo' : hasFreshIotData ? 'Sensor telemetry: Recent' : data.devices.some(d=>d.dataFreshnessStatus==='stale') ? 'Sensor telemetry: Stale' : 'Sensor telemetry: Unavailable';
  const reportState = statusProblem ? 'unknown' : data.aerator?.reportedState || 'unknown';
  const aeratorConnected = !statusProblem && data.aerator?.connectionStatus === 'connected';
  const aeratorConnectionLabel = statusProblem ? 'Unavailable' : data.aerator?.connectionStatus === 'connected' ? 'Connected' : data.aerator?.connectionStatus === 'disconnected' ? 'Disconnected' : 'Unknown';
  const postTreatmentRisk = data.recommendations.find(r=>r.actionType==='evaluate_aeration');
  const periodLabel = DEMO ? '13 November 2026' : formatWib(new Date(), { day:'numeric', month:'long', year:'numeric' });
  const titlePond = pond?.pondName || 'Select pond';
  const alertDescription = hybridDemo
    ? 'Synthetic DO crossed a demonstration threshold. This is not a physical oxygen observation.'
    : showRisk && validPredictedRisk
    ? `AI forecasts ${safeNumber(predictionDo.predictedValue)} mg/L in ${predictionDo.horizonMinutes} minutes${minDo!=null?` (minimum ${safeNumber(minDo)} mg/L)`:''}. ${freshDo?`Current reading is ${safeNumber(readingDo.value)} mg/L.`:'Current reading unavailable.'}`
    : activeDoAlert?.alertType==='actual' ? 'A validated measurement is outside the configured threshold.'
      : 'A water quality alert is active. Review the latest validated data.';
  const treatmentModal = ['field','manual','treatment','treatment-saved'].includes(modal?.type);

  return <div className="dashboard-root">
    <header className="global-nav">
      <div className="brand-wrap"><span className="brand-mark"><img src={waterDrop} width="24" height="26" alt=""/></span><span className="brand-text">Nitrá</span></div>
      <span className="nav-separator" aria-hidden="true" />
      <button type="button" className="btn nav-pond" onClick={()=>open('pond')}><span>Pond {pondId || '—'} · {titlePond}</span><Icon name="chevron" size={16}/></button>
      <span className="cultivation-context" tabIndex={0} aria-label="Cultivation context, scroll horizontally to read more"><span className="cultivation-context-content">{data.context?.cultivationDay != null ? `Day ${data.context.cultivationDay}` : 'Day —'} <b>|</b> Biomass: {data.context?.estimatedBiomassKg != null ? `~${data.context.estimatedBiomassKg} kg`:'—'} <b>|</b> {data.context?.feedingFrequencyPerDay != null ? `Feed: ${data.context.feedingFrequencyPerDay}x/day` : 'Feed: —'}</span></span>
      <button type="button" className="btn nav-edit" onClick={()=>open('thresholds')} disabled={!pondId}><Icon name="sliders"/>{role==='manager'?'Edit':'View'} Thresholds &amp; Context</button>
      <div className="gateway"><span className={`gateway-dot ${hasFreshIotData && !DEMO ? 'fresh' : ''}`}/><div><strong>{gatewayLabel}</strong><small>Last synced: {lastSync ? `${formatWib(lastSync,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})} WIB` : 'Unavailable'}</small></div></div>
      {!DEMO && identity && <Notifications key={identity.userId} role={role} ponds={ponds} onOpenPond={setPondId} onOpenTreatment={openAssignment}/>}
      <span className="profile-separator" aria-hidden="true"/>
      <div className="profile"><span className="profile-avatar"><Icon name="user" size={17}/></span><div><strong>{role==='manager'?'Pond Manager':role==='operator'?'Field Operator':'Guest'}</strong><small><span className={`profile-dot ${role?'authorized':''}`}/>{DEMO?'Demo profile':identity?.username || 'Authorized'}</small></div>{!DEMO && <details className="account-menu"><summary aria-label="Account menu"><Icon name="chevron" size={16}/></summary><div>{role==='manager' && <button onClick={onInvitations}>Manage invitations</button>}<button onClick={onLogout}>Sign out</button></div></details>}</div>
    </header>

    <main className="dashboard-content">
      <section className="masthead">
        <img className="masthead-art" src={pondContour} width="782" height="118" alt="" />
        <div className="masthead-gradient" />
        <div className="masthead-title"><h1>Pond overview</h1><p>{titlePond} <span>/</span> {pondId||'—'}</p></div>
        <div className="snapshot-date"><small>{DEMO?'Pond snapshot':snapshotKey===pondId && lastRefresh ? `Monitoring refreshed ${formatWib(lastRefresh,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})} WIB` : 'Monitoring not fully refreshed'}</small><span>{periodLabel} <i>·</i> WIB</span></div>
      </section>
      {DEMO && <div className="demo-ribbon" role="status"><Icon name="info" size={14}/> Design preview — all readings, forecasts and commands are sample/simulated data, not live sensor or device states.</div>}
      {hybridDemo && <div className="demo-ribbon" role="status"><Icon name="info" size={14}/> Hybrid demonstration: pH and temperature are physical sensor channels; DO is synthetic, salinity is not implemented. DO alerts are test events only. No aerator is controlled.</div>}
      {!DEMO && pondId === 'P001' && (predictionDo?.modelVersion?.startsWith('demo-do-') || data.readings.some(row => row.sourceType === 'simulation')) && <div className="demo-ribbon" role="status"><Icon name="info" size={14}/> Software demonstration: simulated measurements and demonstration AI forecasts are not physical sensor observations or operating advice. Aerator requests and any software controller acknowledgments are for demonstration only. No physical aerator state is verified.</div>}
      {dashboardError && !DEMO && <div className="api-error" role="alert"><Icon name="info" size={17}/> {dashboardError} <IconButton label="Retry loading dashboard" onClick={reload}/></div>}
      {showRisk && <section className="risk-alert" role="alert">
        <span className="alert-icon"><Icon name="alert" size={24}/></span>
        <div className="risk-copy"><strong>{hybridDemo ? 'Synthetic DO demonstration warning' : validPredictedRisk ? 'Dissolved oxygen is forecast to fall below target' : 'Dissolved oxygen requires attention'}</strong><p>{alertDescription}</p></div>
        <ActionButton className="btn-alert" onClick={()=>{setParameter('DO');document.getElementById('trend-analysis')?.scrollIntoView({behavior:'smooth',block:'center'});}}>{hybridDemo ? 'View synthetic DO history' : 'View AI Analysis'} <Icon name="arrow" size={16}/></ActionButton>
      </section>}
      {!showRisk && <section className={`risk-alert risk-neutral ${loading?'is-loading':''}`} role="status"><span className="alert-icon"><Icon name="info" size={22}/></span><div className="risk-copy"><strong>{loading?'Loading water quality assessment':!pondId?'No pond selected':'No active dissolved oxygen alert'}</strong><p>{loading?'Fetching validated measurements and predictions…':!pondId?'Choose a pond to inspect monitoring data.':'A missing or invalid reading is not treated as an all-clear; inspect data freshness below.'}</p></div></section>}

      <section className="metrics-grid" aria-label="Water quality metrics">{CODES.map(code=><MetricCard key={code} code={code} data={data} hybridDemo={hybridDemo}/>)}</section>
      <div className="analysis-grid">
        <TrendChart demo={DEMO} parameter={parameter} onParameter={setParameter} range={range} onRange={setRange} history={data.history} prediction={hybridDemo ? undefined : forecastFor(data,parameter)} threshold={thresholdFor(data,parameter)} loading={historyLoading || (!DEMO && historyKey !== `${pondId}/${parameter}/${range}`)} error={historyError} window={chartWindow} onRetry={retryHistory}/>
        <div className="right-column">
          <section className="panel support-panel"><div className="support-kicker"><span className="support-icon"><Icon name="bolt" size={18}/></span><strong>AI Decision Support</strong><Badge tone="soft">{!hybridDemo && data.predictions.some(f=>f.predictionStatus==='valid' && (DEMO || (f.targetAt && new Date(f.targetAt).getTime()>Date.now()))) ? 'Rule-based + AI' : 'Rule-based · AI unavailable'}</Badge></div>
            <h2>{hybridDemo ? 'Demonstration only' : showRisk ? 'Re-check DO & prepare aeration' : 'Review water quality status'}</h2>
            <ul className="support-reasons">{hybridDemo ? <><li>DO values and threshold events are synthetic.</li><li>No operational DO recommendation or aeration action is available.</li></> : showRisk ? <><li>{validPredictedRisk ? `Projected DO drops to ${safeNumber(predictionDo.predictedValue)} mg/L within ${predictionDo.horizonMinutes} minutes.` : 'An active water-quality alert requires review.'}</li><li>{postTreatmentRisk?.reason||'Verify the measured value and assess the need for aeration.'}</li></>:<><li>{data.recommendations[0]?.description || 'No decision-support recommendation currently available.'}</li><li>Operational actions require manual confirmation.</li></>}</ul>
            <div className="support-buttons"><ActionButton className="btn-primary" icon="bolt-white" disabled={!canControl || pending || reportState==='on'} onClick={()=>open('authorize',{target:'on'})}>Log Decision &amp; Activate Aerator</ActionButton><ActionButton className="btn-secondary" disabled={hybridDemo || !pondId || (!DEMO && role!=='manager')} onClick={()=>open('field')}>Assign Field Check</ActionButton></div>
          </section>
          <section className="panel aerator-panel"><div className="aerator-heading"><span className="aerator-icon"><Icon name="power" size={18}/></span><div><h2>Aerator {AERATOR_ID}</h2><small>Last updated: {formatWib(data.aerator?.lastReportedAt, {day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})} WIB</small></div><Badge tone={aeratorConnected?'success':'neutral'}>{aeratorConnectionLabel}</Badge></div>
            <div className="aerator-state"><div><strong>Current State</strong><Badge tone={reportState==='unknown'?'neutral':data.aerator?.physicalStateVerified?(reportState==='on'?'success':'neutral'):'warning'} dot={false}>{reportState==='unknown'?'Unknown':`${reportState.toUpperCase()} · ${data.aerator?.physicalStateVerified?'Verified':'Unverified'}`}</Badge><small><Icon name="lock" size={12}/> Manual confirmation required</small></div>{reportState==='unknown' ? <button type="button" className="btn btn-secondary aerator-target" disabled={!canControl || pending} onClick={()=>open('command-target')}>Set state</button> : <button className={`switch ${reportState==='on'?'is-on':''}`} role="switch" aria-checked={reportState==='on'} aria-label="Request aerator state change" disabled={!canControl || pending} onClick={()=>open('authorize',{target:reportState==='on'?'off':'on'})}><span/></button>}</div>
            <div className="command-status"><div className="command-status-heading"><strong>Latest Command Status</strong><Badge tone={commandTone(command)}>{command?.commandStatus || 'Unavailable'}</Badge></div><div className="command-detail"><span>Command ID: {command?.commandId||'—'}</span><span>Target State: <b>{command?.targetState?.toUpperCase()||'—'}</b></span></div><p className={failed(command)?'failed':''}><span className="orange-bullet"/>{statusProblem || commandMessage(command)}</p><div className="command-links">{command && <button type="button" className="btn command-action command-action-details" onClick={()=>reviewCommand(command.commandId)}><Icon name="info" size={14}/> Details <Icon name="chevron" className="action-chevron" size={14}/></button>}<button type="button" className="btn command-action" onClick={()=>open('command-history')}><Icon name="clock" size={14}/> History <Icon name="chevron" className="action-chevron" size={14}/></button></div></div>
          </section>
        </div>
      </div>
      <TreatmentLog key={role} actions={data.actions} myActions={data.myActions || []} role={role} alerts={data.alerts} commands={data.aerator?.recentCommands || []} loading={loading} canRecord={Boolean(pondId && ['manager','operator'].includes(role))} onRecord={()=>open('manual')} onDetails={reviewTreatment}/>
    </main>
    {modal?.type === 'thresholds' ? <PondSettings key={modal.pondId} pondId={modal.pondId} role={role} demo={DEMO} data={data} onClose={close} onSaved={onSettingsSaved}/> : treatmentModal ? <TreatmentDialog key={`${modal.pondId}/${modal.type}/${modal.actionId || ''}`} modal={modal} action={modal.type==='treatment' ? currentDetail || fetchedDetail?.action : data.actions.find(item=>item.actionId===modal.actionId)} detailError={fetchedDetail?.error} detailLoading={!DEMO && modal.type==='treatment' && !currentDetail && !fetchedDetail} identity={identity} role={role} data={data} demo={DEMO} onClose={close} onCreated={onTreatmentCreated} onChanged={onTreatmentChanged} onDetails={reviewTreatment} onCommand={reviewCommand} onReadingSaved={onReadingSaved}/> : <ModalBody modal={modal} close={close} pending={pending} problem={problem} onAuthorize={onAuthorize} onDemoStatus={onDemoStatus} ponds={ponds} selectPond={setPondId} data={data} form={form} setForm={setForm} command={selectedCommand} role={role} canControl={canControl} retryCommand={target=>open('authorize',{target})} openHistory={()=>open('command-history')} reviewCommand={reviewCommand} statusProblem={statusProblem}/>}
  </div>;
}
