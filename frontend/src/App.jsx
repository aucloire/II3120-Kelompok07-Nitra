import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { nitraApi, formatWib, safeNumber, readSessionToken } from './api';
import { demoPonds, makeDemoData } from './demo';
import Icon from './components/Icons';
import TrendChart from './components/TrendChart';
import waterDrop from './assets/nitra-water-drop.svg';
import pondContour from './assets/pond-contour.svg';

const DEMO = import.meta.env.VITE_DEMO_MODE === 'true';
const AERATOR_ID = 'AER-001';
const CODES = ['DO', 'TEMPERATURE', 'PH', 'SALINITY'];
const LABELS = { DO: 'Dissolved Oxygen (DO)', TEMPERATURE: 'Water Temperature', PH: 'Water pH', SALINITY: 'Salinity' };
const UNITS = { DO: 'mg/L', TEMPERATURE: '°C', PH: '', SALINITY: 'ppt' };
const ICONS = { DO: 'drop', TEMPERATURE: 'thermometer', PH: 'beaker', SALINITY: 'waves' };
const INITIAL = { readings: [], predictions: [], thresholds: [], history: [], alerts: [], recommendations: [], actions: [], devices: [], context: null, aerator: null };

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
  if (lo != null && hi != null) return `Target: ${safeNumber(lo)}–${safeNumber(hi)}${unit}`;
  if (lo != null) return `Target: ≥ ${safeNumber(lo)}${unit}`;
  if (hi != null) return `Target: ≤ ${safeNumber(hi)}${unit}`;
  return `Target not configured for ${code}`;
}

function MetricCard({ code, data }) {
  const reading = readingFor(data, code);
  const forecast = forecastFor(data, code);
  const threshold = thresholdFor(data, code);
  const usableReading = reading?.validationStatus === 'valid' && reading?.freshnessStatus === 'fresh' && ['normal','warning'].includes(reading?.parameterStatus) && Number.isFinite(reading?.value);
  const usablePrediction = forecast?.predictionStatus === 'valid' && ['normal','warning'].includes(forecast?.riskStatus) && Number.isFinite(forecast?.predictedValue) && (DEMO || (forecast?.targetAt && new Date(forecast.targetAt).getTime() > Date.now()));
  const badData = !usableReading;
  const warning = (usableReading && reading.parameterStatus === 'warning') || (usablePrediction && forecast.riskStatus === 'warning');
  const status = badData ? (reading?.validationStatus === 'valid' && reading?.freshnessStatus === 'stale' ? 'Stale' : reading?.validationStatus === 'invalid' ? 'Invalid' : reading?.validationStatus === 'pending' ? 'Pending' : 'Unavailable') : warning ? 'Warning' : 'Normal';
  const tone = badData ? 'neutral' : warning ? 'warning' : 'success';
  return (
    <div className={`metric-card ${warning?'metric-warning':''}`}>
      <div className="metric-heading"><span className="metric-icon"><Icon name={ICONS[code]} size={18}/></span><span className="metric-title">{LABELS[code]}</span><Badge tone={tone}>{status}</Badge></div>
      <div className="metric-body">
        <div className="metric-measure"><span className="metric-label">{DEMO ? 'Demo reading' : reading?.sourceType === 'iot' ? 'Actual (Sensor)' : reading?.sourceType === 'simulation' ? 'Simulated reading' : reading?.sourceType === 'manual' ? 'Manual reading' : 'Reading unavailable'}</span><div className="metric-value-line"><strong>{usableReading ? safeNumber(reading.value) : '—'}</strong><span className="unit">{UNITS[code]}</span>{code==='DO'&&usableReading&&<span className={reading.parameterStatus==='warning'?'reading-warning':'reading-normal'}>{reading.parameterStatus==='warning'?'Warning':'Normal'}</span>}</div></div>
        <div className="metric-measure forecast-measure"><span className="metric-label">{DEMO?'Demo forecast':`Forecast (+${forecast?.horizonMinutes ?? '—'}m AI)`}</span><div className="metric-value-line"><strong className={warning?'value-warn':''}>{usablePrediction ? safeNumber(forecast.predictedValue) : '—'}</strong><span className={warning?'unit value-warn':'unit'}>{UNITS[code]}</span></div></div>
      </div>
      <div className="metric-foot"><ThresholdText threshold={threshold} code={code}/>{DEMO&&code==='DO'&&warning&&<svg width="69" height="15" viewBox="0 0 69 15" aria-hidden="true"><path d="M1 3 12 5 22 3 31 8 42 7 51 11 60 12 68 14" stroke="#E37C00" strokeWidth="1.5" fill="none"/><circle cx="68" cy="14" r="2" fill="#E37C00"/></svg>}</div>
      {reading && !DEMO && <span className="sr-only">Source {reading.sourceType || 'unavailable'}. Last reading {formatWib(reading.recordedAt)}. Validation {reading.validationStatus}. Freshness {reading.freshnessStatus}.</span>}
    </div>
  );
}

function Modal({ title, detail, children, onClose, footer, className = '' }) {
  useEffect(() => {
    const handler = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', handler);
    return () => document.removeEventListener('keydown', handler);
  }, [onClose]);
  return <div className="modal-overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <div role="dialog" aria-modal="true" aria-label={title} className={`modal ${className}`}>
      <div className="modal-titlebar"><h2>{title}</h2><button className="icon-button modal-x" aria-label="Close dialog" onClick={onClose}><Icon name="x"/></button></div>
      {detail && <p className="modal-detail">{detail}</p>}
      <div className="modal-content">{children}</div>
      {footer && <div className="modal-footer">{footer}</div>}
    </div>
  </div>;
}

function ActionButton({ children, onClick, disabled, className = '', icon }) {
  return <button type="button" className={`btn ${className}`} onClick={onClick} disabled={disabled}>{icon&&<Icon name={icon} size={icon==='bolt-white'?16:15}/>} {children}</button>;
}

function ModalBody({ modal, close, pending, problem, onAuthorize, onSaveManual, onFieldCheck, onDemoStatus, ponds, selectPond, data, form, setForm, command, role }) {
  if (!modal) return null;
  const target = modal.target || 'on';
  const modalFooter = (action, actionLabel, disabled = false, secondary = 'Cancel') => <><ActionButton className="btn-secondary" onClick={close}>{secondary}</ActionButton><ActionButton className="btn-primary" disabled={pending || disabled} onClick={action}>{pending ? 'Submitting…' : actionLabel}</ActionButton></>;
  const feedback = problem ? <p role="alert" className="form-error">{problem}</p> : null;
  if (modal.type === 'pond') return <Modal title="Select a pond" detail="Available ponds for this dashboard." onClose={close}>
    <div className="pond-options">{ponds.map(pond => <button className="pond-option" key={pond.pondId} onClick={() => { selectPond(pond.pondId); close(); }}><span className="pond-option-dot"/><span>{pond.pondId} · {pond.pondName}</span></button>)}{!ponds.length&&<p>No ponds available.</p>}</div>
  </Modal>;
  if (modal.type === 'thresholds') return <Modal title="Edit thresholds & context" detail={`Configured limits and cultivation details for Pond ${modal.pondId}.`} onClose={close} footer={<ActionButton className="btn-primary" onClick={close}>Done</ActionButton>}>
    <div className="threshold-fields">
      {CODES.map(code => <label key={code}><span>{code==='DO'?'Minimum DO':code==='TEMPERATURE'?'Temperature':code==='PH'?'Water pH':'Salinity'}</span><div className="readonly-value"><ThresholdText threshold={thresholdFor(data, code)} code={code}/></div></label>)}
      <label><span>Cultivation stage</span><div className="readonly-value">{data.context?.cultureStage || 'Unavailable'}</div></label>
      <label><span>Biomass and feeding</span><div className="readonly-value">{data.context?.estimatedBiomassKg != null ? `~${data.context.estimatedBiomassKg} kg` : '—'} · {data.context?.lastFeedingAt ? `Last feed ${formatWib(data.context.lastFeedingAt)}` : 'Feed data unavailable'}</div></label>
    </div>
    <p className="modal-note">Read-only view: editing behavior requires a Figma design decision.</p>
  </Modal>;
  if (modal.type === 'authorize') return <Modal title={`Authorize aerator ${target === 'on' ? 'activation' : 'shutdown'}`} detail={`Pond ${modal.pondId}  ·  Aerator ${AERATOR_ID}`} onClose={close} footer={modalFooter(onAuthorize, `Authorize & Send ${target.toUpperCase()}`, !form.reason.trim() || (!DEMO && role !== 'manager'))}>
    <p className="modal-explain">Your approval will log the decision and submit the {target.toUpperCase()} command.</p>
    <label className="field"><span>Reason</span><input value={form.reason} onChange={e => setForm({...form,reason:e.target.value})} maxLength="500" placeholder="Reason for the aerator command" /></label>
    {!DEMO && role !== 'manager' && <p className="modal-note"><Icon name="lock" size={13}/> A manager session is required to submit commands.</p>}
    {feedback}
  </Modal>;
  if (modal.type === 'command') {
    const status = command?.commandStatus || 'queued';
    const isFailed = ['failed','expired'].includes(status);
    const isDone = status === 'executed';
    const verified = command?.confirmationLevel === 'physical_verified';
    return <Modal title={isFailed?'Aerator command failed':isDone? (verified?'Aerator execution verified':'Aerator command executed') : (command?.targetState==='off'?'Shutdown command queued':'Command queued')}
      detail={isFailed?`The device did not confirm execution. Check AER-001 before retrying.`:isDone? (verified?`Physical state verified for AER-001.`:`Controller reported execution. Physical state is not verified.`) : `AER-001: waiting for controller status. The requested state is not yet confirmed.`} onClose={close}
      footer={DEMO && !isDone && !isFailed ? <><ActionButton className="btn-secondary" onClick={()=>onDemoStatus('executed')}>Simulate execution</ActionButton><ActionButton className="btn-secondary" onClick={()=>onDemoStatus('failed')}>Simulate failure</ActionButton></> : <ActionButton className="btn-primary" onClick={close}>{isFailed?'Review & Dismiss':'Done'}</ActionButton>}>
      <div className="command-modal-status"><Badge tone={isFailed?'danger':isDone?'success':'warning'}>{status}</Badge><span>{command?.commandId || '—'} · Target state {command?.targetState?.toUpperCase()||'—'}</span></div>
      {!DEMO && <p className="modal-note">Command state is refreshed from the backend. A queued command does not confirm physical activation.</p>}{feedback}
    </Modal>;
  }
  if (modal.type === 'field') return <Modal title="Assign field check" detail={`Ask field staff to verify the dissolved oxygen reading at Pond ${modal.pondId}.`} onClose={close} footer={modalFooter(onFieldCheck,'Assign Field Check',true)}>
    <label className="field"><span>Assigned to</span><div className="readonly-value">Field Staff</div></label>
    <p className="modal-note">Requires approval: backend has no staff directory to select a valid assignee ID. Assignment is not sent until this workflow is designed.</p>
  </Modal>;
  if (modal.type === 'manual') return <Modal title="Record manual action" detail={`Document a treatment or sensor recheck for Pond ${modal.pondId}.`} onClose={close} footer={modalFooter(onSaveManual,'Save Action',!form.actionType)}>
    <label className="field"><span>Action</span><select value={form.actionType} onChange={e => setForm({...form,actionType:e.target.value})}><option value="recheck">Field Sensor Recheck</option><option value="aeration">Manual Aeration</option><option value="other">Other Water Quality Treatment</option></select></label>
    <label className="field"><span>Post-treatment observation</span><textarea rows="2" maxLength={2000} value={form.notes} onChange={e => setForm({...form,notes:e.target.value})} placeholder="Enter an observation; measured results require a linked reading" /></label>
    {feedback}
  </Modal>;
  if (modal.type === 'saved') return <Modal title="Treatment log preview" detail="The manual action was recorded in the treatment history." onClose={close} footer={<ActionButton className="btn-primary" onClick={close}>Done</ActionButton>}><p>Post-treatment impact remains pending until a validated recheck reading is linked.</p></Modal>;
  return null;
}

export default function App({ identity, onLogout, onInvitations } = {}) {
  const [ponds, setPonds] = useState(DEMO ? demoPonds : []);
  const [pondId, setPondId] = useState(DEMO ? 'P001' : null);
  const [snapshot, setData] = useState(DEMO ? makeDemoData() : INITIAL);
  const [range, setRange] = useState('6H');
  const [parameter, setParameter] = useState('DO');
  const [loading, setLoading] = useState(!DEMO);
  const [error, setError] = useState(null);
  const [historyError, setHistoryError] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(!DEMO);
  const [lastRefresh, setLastRefresh] = useState(null);
  const [chartWindow, setChartWindow] = useState(null);
  const [snapshotKey, setSnapshotKey] = useState(null);
  const [historyKey, setHistoryKey] = useState(null);
  const [role, setRole] = useState(DEMO ? 'manager' : identity?.role || null);
  const [modal, setModal] = useState(null);
  const [form, setForm] = useState({ reason: '', actionType: 'recheck', notes: '' });
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState('');
  const [command, setCommand] = useState(null);
  useEffect(() => { setCommand(null); }, [pondId]);
  const [refresh, setRefresh] = useState(0);
  const data = DEMO ? snapshot : { ...(snapshotKey === pondId ? snapshot : INITIAL), history: historyKey === `${pondId}/${parameter}/${range}` ? snapshot.history : [] };
  const pond = ponds.find(p => p.pondId === pondId);

  useEffect(() => {
    if (DEMO) return;
    const controller = new AbortController();
    const load = async () => {
      try {
        const [pondList, identity] = await Promise.all([
          nitraApi.ponds(controller.signal),
          readSessionToken() ? nitraApi.me(controller.signal).catch(() => null) : Promise.resolve(null),
        ]);
        if (controller.signal.aborted) return;
        setPonds(pondList.ponds || []);
        setRole(identity?.role || null);
        setPondId(current => (pondList.ponds||[]).some(p=>p.pondId===current)?current:(pondList.ponds?.[0]?.pondId||null));
        if (!pondList.ponds?.length) setLoading(false);
        setError(null);
      } catch (err) { if (!controller.signal.aborted) {setError(err.message);setLoading(false);} }
    };
    load();
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    if (!pondId || DEMO) return;
    const controller = new AbortController();
    let timer;
    setLoading(true);
    const request = async () => {
      const loaders = {
        readings: nitraApi.latestReadings(pondId, controller.signal),
        predictions: nitraApi.predictions(pondId, controller.signal),
        thresholds: nitraApi.thresholds(pondId, controller.signal),
        alerts: nitraApi.alerts(pondId, controller.signal),
        recommendations: nitraApi.recommendations(pondId, controller.signal),
        actions: nitraApi.actions(pondId, controller.signal),
        devices: nitraApi.devices(pondId, controller.signal),
        context: nitraApi.context(pondId, controller.signal),
        aerator: nitraApi.aerator(pondId, AERATOR_ID, controller.signal),
      };
      const keys = Object.keys(loaders);
      const results = await Promise.allSettled(Object.values(loaders));
      if (controller.signal.aborted) return;
      const next = {};
      const failures = [];
      results.forEach((result, index) => {
        const key = keys[index];
        if (result.status === 'rejected') { failures.push(`${key}: ${result.reason?.message || 'unavailable'}`); next[key] = INITIAL[key]; }
        else next[key] = key === 'context' || key === 'aerator' ? result.value : (result.value?.[key] || []);
      });
      setData(previous => ({ ...previous, ...next }));
      setSnapshotKey(pondId);
      setLastRefresh(failures.length ? null : new Date().toISOString());
      setError(failures.length ? failures.join(' · ') : null);
      setLoading(false);
      timer = setTimeout(request, 30000);
    };
    request();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pondId, refresh]);

  useEffect(() => {
    if (!pondId) return;
    if (DEMO) { setData(makeDemoData(pondId, parameter, range)); setLoading(false); setHistoryLoading(false); return; }
    const controller = new AbortController();
    let timer;
    const key = `${pondId}/${parameter}/${range}`;
    setHistoryLoading(true);
    setHistoryError(null);
    const request = async () => {
      const to = new Date().toISOString();
      const from = dateFromRange(range);
      try {
        const result = await nitraApi.readings(pondId, parameter, from, controller.signal, to);
        if (controller.signal.aborted) return;
        setData(previous => ({ ...previous, history: result.readings || [] }));
        setChartWindow({from,to});
        setHistoryKey(key);
        setHistoryError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setData(previous => ({ ...previous, history: [] }));
        setHistoryKey(key);
        setHistoryError(err.message);
      } finally {
        if (!controller.signal.aborted) { setHistoryLoading(false); timer = setTimeout(request, 30000); }
      }
    };
    request();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [pondId, parameter, range, refresh]);

  useEffect(() => {
    if (DEMO || !pondId || !command?.commandId || !['queued','dispatched'].includes(command.commandStatus)) return;
    let disposed = false;
    const timer = setInterval(async () => {
      try {
        const updated = await nitraApi.command(pondId, AERATOR_ID, command.commandId);
        if (!disposed) { setCommand(updated); if (!['queued','dispatched'].includes(updated.commandStatus)) setRefresh(v => v + 1); }
      } catch {}
    }, 5000);
    return () => { disposed = true; clearInterval(timer); };
  }, [pondId, command?.commandId, command?.commandStatus]);

  const open = useCallback((type, extra = {}) => {
    setProblem('');
    setForm({ reason: '', actionType:'recheck', notes:'' });
    setModal({type, pondId, ...extra});
  }, [pondId]);
  const close = useCallback(() => { if (!pending) {setModal(null);setProblem('');} }, [pending]);
  const reload = useCallback(() => setRefresh(v => v + 1), []);

  const onAuthorize = async () => {
    if (!form.reason.trim() || pending) return;
    const target = modal?.target || 'on';
    setPending(true); setProblem('');
    try {
      if (DEMO) {
        const fake = {commandId:'DEMO-CMD-002', commandStatus:'queued', targetState:target, confirmationLevel:'unavailable'};
        setCommand(fake);
      } else {
        let actionId;
        if (target === 'on') {
          const a = await nitraApi.createAction(pondId, {
            decisionType: 'approve_aeration', actionType: 'aeration', notes: form.reason,
            ...(data.alerts.find(a => a.status === 'active' && a.parameterCode === 'DO')?.alertId ? {alertId:data.alerts.find(a => a.status === 'active' && a.parameterCode === 'DO').alertId}:{}),
          });
          actionId = a.actionId;
        }
        const result = await nitraApi.queueCommand(pondId, AERATOR_ID, {targetState:target, reason:form.reason, ...(actionId?{relatedActionId:actionId}:{})}, crypto.randomUUID());
        setCommand(result);
      }
      setModal({type:'command', pondId});
      if (!DEMO) reload();
    } catch (e) {setProblem(e.message);} finally {setPending(false);}
  };
  const onSaveManual = async () => {
    setPending(true); setProblem('');
    try {
      if (!DEMO) await nitraApi.createAction(pondId, { decisionType:'manual_action', actionType:form.actionType, notes:form.notes.trim()||null });
      setModal({type:'saved',pondId});
      if (!DEMO) reload();
    } catch (e) {setProblem(e.message);} finally {setPending(false);}
  };
  const onDemoStatus = status => setCommand(cmd => ({...cmd, commandStatus:status, confirmationLevel:status==='executed'?'controller_reported':'unavailable'}));

  const readingDo = readingFor(data, 'DO');
  const predictionDo = forecastFor(data,'DO');
  const minDo = thresholdFor(data,'DO')?.minValue;
  const predictionCurrent = DEMO || (predictionDo?.targetAt && new Date(predictionDo.targetAt).getTime() > Date.now());
  const validPredictedRisk = predictionCurrent && predictionDo?.predictionStatus === 'valid' && predictionDo?.riskStatus === 'warning' && Number.isFinite(predictionDo.predictedValue);
  const activeDoAlert = data.alerts.find(a => a.parameterCode === 'DO' && a.status === 'active');
  const showRisk = Boolean(activeDoAlert || validPredictedRisk);
  const freshDo = readingDo?.validationStatus === 'valid' && readingDo?.freshnessStatus === 'fresh' && Number.isFinite(readingDo.value);
  const lastSync = data.devices.map(d=>d.lastSeenAt).filter(Boolean).sort().at(-1);
  const hasFreshIotData = data.devices.some(d => d.isActive && d.dataFreshnessStatus === 'fresh' && d.statusBasis === 'iot_reading_activity');
  const gatewayLabel = DEMO ? 'ESP32 Gateway: Demo' : hasFreshIotData ? 'Sensor telemetry: Recent' : data.devices.some(d=>d.dataFreshnessStatus==='stale') ? 'Sensor telemetry: Stale' : 'Sensor telemetry: Unavailable';
  const reportState = data.aerator?.reportedState || 'unknown';
  const aeratorConnected = data.aerator?.connectionStatus === 'connected';
  const aeratorConnectionLabel = data.aerator?.connectionStatus === 'connected' ? 'Connected' : data.aerator?.connectionStatus === 'disconnected' ? 'Disconnected' : 'Unknown';
  const postTreatmentRisk = data.recommendations.find(r=>r.actionType==='evaluate_aeration');
  const periodLabel = DEMO ? '13 November 2026' : formatWib(new Date(), { day:'numeric', month:'long', year:'numeric' });
  const titlePond = pond?.pondName || 'Select pond';
  const alertDescription = showRisk && validPredictedRisk
    ? `AI forecasts ${safeNumber(predictionDo.predictedValue)} mg/L in ${predictionDo.horizonMinutes} minutes${minDo!=null?` (minimum ${safeNumber(minDo)} mg/L)`:''}. ${freshDo?`Current reading is ${safeNumber(readingDo.value)} mg/L.`:'Current reading unavailable.'}`
    : activeDoAlert?.alertType==='actual' ? 'A validated measurement is outside the configured threshold.'
      : 'A water quality alert is active. Review the latest validated data.';
  const alertsById = useMemo(()=>new Map(data.alerts.map(a=>[a.alertId,a])),[data.alerts]);

  return <div className="dashboard-root">
    <header className="global-nav">
      <div className="brand-wrap"><span className="brand-mark"><img src={waterDrop} width="24" height="26" alt=""/></span><span className="brand-text">Nitrá</span></div>
      <span className="nav-separator" aria-hidden="true" />
      <button type="button" className="btn nav-pond" onClick={()=>open('pond')}><span>Pond {pondId || '—'} · {titlePond}</span><Icon name="chevron" size={16}/></button>
      <span className="cultivation-context" tabIndex={0} aria-label="Cultivation context, scroll horizontally to read more"><span className="cultivation-context-content">{DEMO ? 'Day 42' : (data.context?.cultureStage || 'Stage unavailable')} <b>|</b> Biomass: {data.context?.estimatedBiomassKg != null ? `~${data.context.estimatedBiomassKg} kg`:'—'} <b>|</b> {DEMO ? 'Feed: 3x/day' : (data.context?.lastFeedingAt ? `Last feed: ${formatWib(data.context.lastFeedingAt,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})}`:'Feed: —')}</span></span>
      <button type="button" className="btn nav-edit" onClick={()=>open('thresholds')} disabled={!pondId}><Icon name="sliders"/>Edit Thresholds &amp; Context</button>
      <div className="gateway"><span className={`gateway-dot ${hasFreshIotData && !DEMO ? 'fresh' : ''}`}/><div><strong>{gatewayLabel}</strong><small>Last synced: {lastSync ? `${formatWib(lastSync,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})} WIB` : 'Unavailable'}</small></div></div>
      <span className="profile-separator" aria-hidden="true"/>
      <div className="profile"><span className="profile-avatar"><Icon name="user" size={17}/></span><div><strong>{role==='manager'?'Pond Manager':role==='operator'?'Field Operator':'Guest'}</strong><small><span className={`profile-dot ${role?'authorized':''}`}/>{DEMO?'Demo profile':identity?.username || 'Authorized'}</small></div>{!DEMO && <details className="account-menu"><summary aria-label="Account menu">▾</summary><div>{role==='manager' && <button onClick={onInvitations}>Manage invitations</button>}<button onClick={onLogout}>Sign out</button></div></details>}</div>
    </header>

    <main className="dashboard-content">
      <section className="masthead">
        <img className="masthead-art" src={pondContour} width="782" height="118" alt="" />
        <div className="masthead-gradient" />
        <div className="masthead-title"><h1>Pond overview</h1><p>{titlePond} <span>/</span> {pondId||'—'}</p></div>
        <div className="snapshot-date"><small>{DEMO?'Pond snapshot':snapshotKey===pondId && lastRefresh ? `Refreshed ${formatWib(lastRefresh,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})} WIB` : 'Snapshot not fully refreshed'}</small><span>{periodLabel} <i>·</i> WIB</span></div>
      </section>
      {DEMO && <div className="demo-ribbon" role="status"><Icon name="info" size={14}/> Design preview — all readings, forecasts and commands are sample/simulated data, not live sensor or device states.</div>}
      {error && !DEMO && <div className="api-error" role="alert"><Icon name="info" size={17}/> {error} <button className="btn btn-outline" type="button" onClick={reload}>Retry</button></div>}
      {showRisk && <section className="risk-alert" role="alert">
        <span className="alert-icon"><Icon name="alert" size={24}/></span>
        <div className="risk-copy"><strong>{validPredictedRisk ? 'Dissolved oxygen is forecast to fall below target' : 'Dissolved oxygen requires attention'}</strong><p>{alertDescription}</p></div>
        <ActionButton className="btn-alert" onClick={()=>{setParameter('DO');document.getElementById('trend-analysis')?.scrollIntoView({behavior:'smooth',block:'center'});}}>View AI Analysis <Icon name="arrow" size={16}/></ActionButton>
      </section>}
      {!showRisk && <section className={`risk-alert risk-neutral ${loading?'is-loading':''}`} role="status"><span className="alert-icon"><Icon name="info" size={22}/></span><div className="risk-copy"><strong>{loading?'Loading water quality assessment':!pondId?'No pond selected':'No active dissolved oxygen alert'}</strong><p>{loading?'Fetching validated measurements and predictions…':!pondId?'Choose a pond to inspect monitoring data.':'A missing or invalid reading is not treated as an all-clear; inspect data freshness below.'}</p></div></section>}

      <section className="metrics-grid" aria-label="Water quality metrics">{CODES.map(code=><MetricCard key={code} code={code} data={data}/>)}</section>
      <div className="analysis-grid">
        <TrendChart demo={DEMO} parameter={parameter} onParameter={setParameter} range={range} onRange={setRange} history={data.history} prediction={forecastFor(data,parameter)} threshold={thresholdFor(data,parameter)} loading={historyLoading || (!DEMO && historyKey !== `${pondId}/${parameter}/${range}`)} error={historyError} window={chartWindow} onRetry={reload}/>
        <div className="right-column">
          <section className="panel support-panel"><div className="support-kicker"><span className="support-icon"><Icon name="bolt" size={18}/></span><strong>AI Decision Support</strong><Badge tone="soft">{data.predictions.some(f=>f.predictionStatus==='valid' && (DEMO || (f.targetAt && new Date(f.targetAt).getTime()>Date.now()))) ? 'Rule-based + AI' : 'Rule-based · AI unavailable'}</Badge></div>
            <h2>{showRisk ? 'Re-check DO & prepare aeration' : 'Review water quality status'}</h2>
            <ul className="support-reasons">{showRisk ? <><li>{validPredictedRisk ? `Projected DO drops to ${safeNumber(predictionDo.predictedValue)} mg/L within ${predictionDo.horizonMinutes} minutes.` : 'An active water-quality alert requires review.'}</li><li>{postTreatmentRisk?.reason||'Verify the measured value and assess the need for aeration.'}</li></>:<><li>{data.recommendations[0]?.description || 'No decision-support recommendation currently available.'}</li><li>Operational actions require manager authorization.</li></>}</ul>
            <div className="support-buttons"><ActionButton className="btn-primary" icon="bolt-white" disabled={!pondId || (!DEMO && role!=='manager')} onClick={()=>open('authorize',{target:'on'})}>Log Decision &amp; Activate Aerator</ActionButton><ActionButton className="btn-secondary" disabled={!pondId || (!DEMO && role!=='manager')} onClick={()=>open('field')}>Assign Field Check</ActionButton></div>
          </section>
          <section className="panel aerator-panel"><div className="aerator-heading"><span className="aerator-icon"><Icon name="power" size={18}/></span><div><h2>Aerator {AERATOR_ID}</h2><small>Last updated: {formatWib(data.aerator?.lastReportedAt, {day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})} WIB</small></div><Badge tone={aeratorConnected?'success':'neutral'}>{aeratorConnectionLabel}</Badge></div>
            <div className="aerator-state"><div><strong>Current State</strong><Badge tone={reportState==='unknown'?'neutral':data.aerator?.physicalStateVerified?(reportState==='on'?'success':'neutral'):'warning'} dot={false}>{reportState==='unknown'?'Unknown':`${reportState.toUpperCase()} · ${data.aerator?.physicalStateVerified?'Verified':'Unverified'}`}</Badge><small><Icon name="lock" size={12}/> Manual manager authorization required</small></div><button className={`switch ${reportState==='on'?'is-on':''}`} role="switch" aria-checked={reportState==='on'} aria-label="Request aerator state change" disabled={!pondId || reportState==='unknown' || (!DEMO && role!=='manager')} onClick={()=>open('authorize',{target:reportState==='on'?'off':'on'})}><span/></button></div>
            <div className="command-status"><div className="command-status-heading"><strong>Latest Command Status</strong><Badge tone={command?.commandStatus==='executed'?'success':command?.commandStatus==='failed'?'danger':command?'warning':'neutral'}>{command?.commandStatus || 'Unavailable'}</Badge></div><div className="command-detail"><span>Command ID: {command?.commandId||'—'}</span><span>Target State: <b>{command?.targetState?.toUpperCase()||'—'}</b></span></div><p className={command?.commandStatus==='failed'?'failed':''}><span className="orange-bullet"/>{command ? (command.commandStatus==='executed' ? (command.confirmationLevel==='physical_verified'?'Physically verified':'Controller reported; verify physical state') : command.commandStatus==='failed'?'Execution failed':`Command ${command.commandStatus}; awaiting confirmation`) : 'No command submitted in this session'}</p>{command && <button className="command-review" onClick={()=>setModal({type:'command',pondId})}>View command details</button>}</div>
          </section>
        </div>
      </div>
      <section className="panel log-panel"><div className="log-title"><h2>Treatment &amp; evaluation log</h2><ActionButton className="btn-secondary" icon="plus" onClick={()=>open('manual')} disabled={!pondId || (!DEMO && role!=='manager')}>Record Manual Action</ActionButton></div>
        <div className="log-scroll"><table><thead><tr><th>Action ID</th><th>Timestamp (WIB)</th><th>Trigger Type</th><th>Decision / Command</th><th>Executor / Status</th><th>Post-Treatment Impact</th></tr></thead><tbody>
          {data.actions.length ? data.actions.map(a => <tr key={a.actionId}><td className="action-id">{a.actionId}</td><td>{formatWib(a.createdAt)}</td><td>{alertsById.get(a.alertId)?.alertType==='actual'?'Actual Alert':a.alertId?'Predictive Alert': 'Manual Action'}</td><td className="action-decision">{a.actionType==='aeration'?`Turn ON Aerator ${a.aeratorId||AERATOR_ID}`:a.actionType==='recheck'?'Field Sensor Recheck':a.actionType?.replaceAll('_',' ')||a.decisionType?.replaceAll('_',' ')||'—'}</td><td>{a.status?.replaceAll('_',' ')||'—'}</td><td className={a.evaluationStatus==='improved'?'improved':''}>{a.evaluationStatus==='improved'&&a.evaluationBeforeValue!=null&&a.evaluationAfterValue!=null ? `DO improved ${safeNumber(a.evaluationBeforeValue)} → ${safeNumber(a.evaluationAfterValue)} mg/L` : a.evaluationStatus==='pending'?'Pending evaluation':a.evaluationStatus==='unavailable'?'Evaluation unavailable':a.evaluationStatus||'—'}</td></tr>) : <tr><td colSpan="6" className="empty-row">{loading?'Loading treatment history…':'No treatment actions recorded for this pond.'}</td></tr>}
        </tbody></table></div>
      </section>
    </main>
    <ModalBody modal={modal} close={close} pending={pending} problem={problem} onAuthorize={onAuthorize} onSaveManual={onSaveManual} onFieldCheck={()=>{}} onDemoStatus={onDemoStatus} ponds={ponds} selectPond={setPondId} data={data} form={form} setForm={setForm} command={command} role={role}/>
  </div>;
}
