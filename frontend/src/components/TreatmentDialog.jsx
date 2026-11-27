import React, { useEffect, useRef, useState } from 'react';
import Dropdown from './Dropdown';
import IconButton from './IconButton';
import Modal, { ActionButton, useDismissGuard } from './Modal';
import FeedingPicker, { parseFeeding, wibInput } from './FeedingPicker';
import RecheckPicker from './RecheckPicker';
import { ACTION_TYPES, PARAMETERS, actionLabel, evaluationLabel, eventActor, personLabel, statusLabel, triggerLabel } from './TreatmentLog';
import { formatWib, nitraApi } from '../api';
import { startPolling } from '../polling';

function CreateTreatment({ type, pondId, role, identity, alerts, demo, onClose, onCreated }) {
  const field = type === 'field';
  const [operators, setOperators] = useState(demo ? [{userId:'DEMO-OP',username:'Demo operator'}] : []);
  const [loading, setLoading] = useState(field && !demo);
  const [directoryError, setDirectoryError] = useState('');
  const [retry, setRetry] = useState(0);
  const [assignee, setAssignee] = useState('');
  const [actionType, setActionType] = useState('recheck');
  const [alertId, setAlertId] = useState(() => field ? alerts.find(a=>a.parameterCode==='DO' && a.alertType==='actual')?.alertId || alerts.find(a=>a.parameterCode==='DO')?.alertId || '' : '');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const allowed = field ? role === 'manager' : ['manager', 'operator'].includes(role);
  const options = field ? alerts.filter(a=>a.parameterCode==='DO') : alerts;
  const initialAlert = useRef(alertId);
  const dirty = Boolean(assignee || notes || actionType !== 'recheck' || alertId !== initialAlert.current);
  const guard = useDismissGuard(onClose, dirty, busy);
  useEffect(() => {
    if (!field || !allowed || demo) return;
    const controller = new AbortController();
    setLoading(true); setDirectoryError('');
    nitraApi.operators(controller.signal).then(result => {
      if (!controller.signal.aborted) setOperators(result);
    }).catch(err => {if (!controller.signal.aborted) setDirectoryError(err.message);}).finally(() => {if (!controller.signal.aborted) setLoading(false);});
    return () => controller.abort();
  }, [field, allowed, demo, retry]);
  const close = () => { if (!lock.current) guard.request(); };
  async function save() {
    if (lock.current || !allowed || (field && !operators.some(item=>item.userId===assignee))) return;
    lock.current = true; setBusy(true); setError('');
    const body = {decisionType: field ? 'field_check' : 'manual_action', actionType: field ? 'recheck' : actionType, ...(field ? {assigneeId:assignee} : {}), ...(alertId ? {alertId} : {}), notes:notes.trim() || null};
    const alert = alerts.find(a=>a.alertId===alertId);
    try {
      const created = demo ? {actionId:`DEMO-${crypto.randomUUID()}`, createdAt:new Date().toISOString(), decisionType:body.decisionType, actionType:body.actionType, assigneeId:body.assigneeId || null, status:field?'assigned':'pending'} : await nitraApi.createAction(pondId, body);
      const username = operators.find(a=>a.userId===created.assigneeId)?.username || (created.assigneeId && created.assigneeId===identity?.userId ? identity.username : null);
      onCreated({...created, notes:body.notes, alertId:alertId || null, alertType:alert?.alertType, alertParameterCode:alert?.parameterCode, assigneeUsername:username, evaluationStatus:'pending', events:[{eventType:'created',status:created.status,actorRole:role,actorUserId:identity?.userId,actorUsername:identity?.username || (demo ? 'Demo manager' : null),notes:body.notes,createdAt:created.createdAt}]});
    } catch (err) {setError(err.message);}
    finally {lock.current = false; setBusy(false);}
  }
  return <Modal title={field?'Assign field check':'Record manual action'} detail={field?`Ask field staff to verify the dissolved oxygen reading at Pond ${pondId}.`:`Document a treatment or sensor recheck for Pond ${pondId}.`} onClose={close} confirmation={guard.confirmation} footer={<ActionButton className="btn-primary" disabled={!allowed || busy || (field && (!assignee || loading || !!directoryError))} onClick={save}>{busy?'Saving…':field?'Assign Field Check':'Save Action'}</ActionButton>}>
    {field ? <><Dropdown label="Assigned to" value={assignee} disabled={busy || loading || !!directoryError || !allowed} onChange={setAssignee} options={[{value: '', label: loading ? 'Loading operators…' : 'Select field operator'}, ...operators.map(item => ({value: item.userId, label: item.username}))]}/>{directoryError && <p className="form-error" role="alert">{directoryError} <IconButton label="Retry loading operators" onClick={()=>setRetry(n=>n+1)}/></p>}{!loading && !directoryError && !operators.length && <p className="modal-note">No active operators. Create an operator account using the invitation menu.</p>}</> : <Dropdown label="Action" value={actionType} disabled={busy || !allowed} onChange={setActionType} options={Object.entries(ACTION_TYPES).map(([value, label]) => ({value, label}))}/>}
    {!!options.length && <Dropdown label="Related alert" value={alertId} disabled={busy || !allowed} onChange={setAlertId} options={[{value: '', label: 'No linked alert'}, ...options.map(alert => ({value: alert.alertId, label: `${PARAMETERS[alert.parameterCode]?.label || alert.parameterCode} · ${alert.alertType} · ${formatWib(alert.triggeredAt)}`}))]}/>}
    <label className="field"><span>{field?'Instructions (optional)':'Post-treatment observation'}</span><textarea rows="2" maxLength={2000} disabled={busy || !allowed} value={notes} onChange={e=>setNotes(e.target.value)} placeholder={field?'Enter field check instructions':'Enter an observation; link measured results in the treatment log'}/></label>
    {!allowed && <p className="modal-note">Your account does not have permission for this action.</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
  </Modal>;
}

function TreatmentDetail({ action, pondId, identity, role, command: latestCommand, demo, demoReadings, onClose, onChanged, onCommand, onReadingSaved }) {
  const [olderCommand, setOlderCommand] = useState(null);
  const command = latestCommand || olderCommand;
  useEffect(() => {
    if (demo || latestCommand || !action.aeratorCommandId || !action.aeratorId) return;
    setOlderCommand(null);
    return startPolling(async signal => {
      try {
        const result = await nitraApi.command(pondId, action.aeratorId, action.aeratorCommandId, signal);
        if (!signal.aborted) setOlderCommand(result);
        return ['queued', 'dispatched'].includes(result.commandStatus) ? 5000 : null;
      } catch (err) {
        if (!signal.aborted) setOlderCommand(null);
        throw err;
      }
    }, { interval: 5000 });
  }, [demo, latestCommand, pondId, action.aeratorId, action.aeratorCommandId]);
  const [performedAt, setPerformedAt] = useState(()=>wibInput(action.performedAt || Date.now()));
  const initialTime = useRef(performedAt);
  const initialNotes = useRef(action.notes || '');
  const [readingDraft, setReadingDraft] = useState(false);
  const [notes, setNotes] = useState(action.notes || '');
  const [selection, setSelection] = useState('');
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState('');
  const [cancelConfirm, setCancelConfirm] = useState(false);
  const lock = useRef(false);
  const completed = action.status === 'completed';
  const cancelled = action.status === 'cancelled';
  const editable = demo || role === 'manager' || (role === 'operator' && (!action.assigneeId || action.assigneeId===identity?.userId));
  const canComplete = !action.aeratorCommandId || command?.commandStatus === 'executed';
  const canCancel = !action.aeratorCommandId || (command && !['queued','dispatched'].includes(command.commandStatus));
  const lateRecheck = completed && !action.recheckReadingId;
  const showRecheck = editable && !cancelled && (!completed || lateRecheck) && canComplete;
  const blocked = busy || recording;
  const editing = editable && !cancelled && (!completed || (lateRecheck && canComplete));
  const dirty = editing && (notes !== initialNotes.current || performedAt !== initialTime.current || Boolean(selection) || readingDraft);
  const guard = useDismissGuard(onClose, dirty, blocked);
  const close = () => { if (!lock.current && !recording) guard.request(); };
  const changeTime = value => {setPerformedAt(value);setSelection('');};
  async function save(status) {
    if (lock.current || recording || !editable || cancelled) return;
    if (status==='cancelled' && !cancelConfirm) {setCancelConfirm(true);return;}
    if (status==='completed' && (!canComplete || readingDraft)) return;
    setError('');
    let body;
    try {
      if (lateRecheck) {
        if (!selection) throw new Error('Select a validated recheck reading.');
        body = {recheckReadingId:selection};
      } else {
        body = {status, notes:notes.trim() || null};
        if (status==='completed') {
          const timestamp = action.performedAt && performedAt===wibInput(action.performedAt) ? action.performedAt : parseFeeding(performedAt,'Treatment time');
          if (!timestamp) throw new Error('Enter the time the treatment was performed.');
          body.performedAt = timestamp;
          if (selection) body.recheckReadingId = selection;
        }
      }
    } catch (err) {setError(err.message);return;}
    lock.current = true; setBusy(true);
    try {
      const result = demo ? {...action,...body, status:body.status || action.status, evaluationStatus:body.status==='cancelled'||body.status==='completed'||lateRecheck?'unavailable':'pending', updatedAt:new Date().toISOString()} : await nitraApi.updateAction(pondId,action.actionId,body);
      onChanged(action.actionId,result,body);
      onClose();
    } catch (err) {setError(err.message);}
    finally {lock.current = false;setBusy(false);}
  }
  const events = action.events || [];
  const cancellationFooter = cancelConfirm && editable && !completed && !cancelled;
  return <Modal title="Treatment details" detail={`Pond ${pondId} · ${actionLabel(action)}`} onClose={close} confirmation={guard.confirmation} className="treatment-modal" footer={<>{!editing && <ActionButton className="btn-primary" disabled={blocked} onClick={close}>Done</ActionButton>}{editing && lateRecheck && <ActionButton className="btn-primary" disabled={blocked || readingDraft || !selection || !canComplete} onClick={()=>save('completed')}>Link recheck</ActionButton>}{editable && !completed && !cancelled && <>{cancellationFooter ? <><ActionButton className="btn-secondary" disabled={blocked} onClick={()=>setCancelConfirm(false)}>Keep Treatment</ActionButton><ActionButton className="btn-secondary treatment-cancel-button" disabled={blocked || !canCancel} onClick={()=>save('cancelled')}>{busy?'Saving…':'Confirm Cancellation'}</ActionButton></> : <><ActionButton className="btn-secondary" disabled={blocked || !canCancel} onClick={()=>save('cancelled')}>Cancel Treatment</ActionButton><ActionButton className="btn-primary" disabled={blocked || readingDraft || !canComplete || !performedAt} onClick={()=>save('completed')}>{busy?'Saving…':'Record Result & Complete'}</ActionButton></>}</>}</>}>
    <dl className="command-audit treatment-summary"><dt>Action ID</dt><dd>{action.actionId}</dd><dt>Status</dt><dd>{statusLabel(action.status)}</dd><dt>Assigned to</dt><dd>{personLabel(action.assigneeUsername,action.assigneeId)}</dd><dt>Trigger</dt><dd>{triggerLabel(action)}{action.alertParameterCode?` · ${PARAMETERS[action.alertParameterCode]?.label || action.alertParameterCode}`:''}</dd><dt>Recorded at (WIB)</dt><dd>{formatWib(action.createdAt)}</dd><dt>Performed at (WIB)</dt><dd>{formatWib(action.performedAt)}</dd>{action.aeratorCommandId && <><dt>Aerator command</dt><dd>{latestCommand ? <button type="button" className="log-command" onClick={()=>guard.request(()=>onCommand(action.aeratorCommandId))} disabled={blocked}>{command?.commandStatus}</button> : command?.commandStatus || 'Unavailable'}</dd></>}{action.recheckReadingId && <><dt>Recheck reading</dt><dd>{action.recheckReadingId}</dd></>}<dt>Evaluation</dt><dd className={`treatment-evaluation ${action.evaluationStatus || ''}`}>{evaluationLabel(action)}</dd></dl>
    {action.evaluationStatus==='unavailable' && <p className="modal-note">{action.alertType==='actual' ? 'A validated post-treatment reading and an actual alert baseline are needed for evaluation.' : 'No actual alert baseline is linked. A recorded recheck does not establish treatment impact by itself.'}</p>}
    {!editable && <p className="modal-note">This action is assigned to another operator. You can review its history but cannot update it.</p>}
    {editable && !completed && !cancelled && <><label className="field"><span>Observation</span><textarea rows="2" maxLength={2000} value={notes} disabled={blocked} onChange={e=>setNotes(e.target.value)} placeholder="Record field observations"/></label><FeedingPicker label="Treatment time" value={performedAt} onChange={changeTime} disabled={blocked}/>{!canComplete && <p className="modal-note">The aerator command must be reported executed before this treatment can be completed. This does not by itself verify physical operation.</p>}</>}
    {(completed || cancelled || !editable) && action.notes && <div className="treatment-observation"><h3>Observation</h3><p>{action.notes}</p></div>}
    {showRecheck && <RecheckPicker pondId={pondId} action={action} performedAt={performedAt} identity={identity} demo={demo} demoReadings={demoReadings} disabled={busy} selection={selection} onSelection={setSelection} onRecorded={setRecording} onDraftChange={setReadingDraft} onReadingSaved={onReadingSaved}/>}
    {editable && !completed && !cancelled && !selection && canComplete && <p className="modal-note">You may complete the action without a recheck and link a validated reading later. Evaluation will remain unavailable until sufficient evidence exists.</p>}
    {cancelConfirm && <p className="aerator-warning" role="alert">Cancelling permanently marks this treatment as cancelled and saves the observation text. Unsaved treatment time or recheck selections will not be linked. Previously recorded readings are retained. This does not stop the aerator. Choose Keep Treatment to return without cancelling.</p>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <section className="treatment-events"><h3>Activity history</h3>{events.length ? <ol>{events.map((event,i)=><li key={`${event.createdAt}-${i}`}><strong>{statusLabel(event.status)}</strong><span>{eventActor(event)} · {event.actorRole?.replaceAll('_',' ')} · {formatWib(event.createdAt)} WIB</span>{event.notes && <p>{event.notes}</p>}</li>)}</ol> : <p className="modal-note">No activity records available.</p>}</section>
  </Modal>;
}

export default function TreatmentDialog({ modal, action, detailError, detailLoading, identity, role, data, demo, onClose, onCreated, onChanged, onDetails, onCommand, onReadingSaved }) {
  if (modal.type==='field' || modal.type==='manual') return <CreateTreatment type={modal.type} pondId={modal.pondId} role={role} identity={identity} alerts={data.alerts} demo={demo} onClose={onClose} onCreated={onCreated}/>;
  if (modal.type==='treatment-saved') return <Modal title="Treatment log preview" detail={modal.assigned?'The field check has been assigned.':'The manual action was added to the treatment log.'} onClose={onClose} footer={<><ActionButton className="btn-secondary" onClick={()=>onDetails(modal.actionId)}>View treatment</ActionButton><ActionButton className="btn-primary" onClick={onClose}>Done</ActionButton></>}><p>Post-treatment impact remains pending until the action is completed and sufficient reading evidence is available.</p></Modal>;
  if (!action) return <Modal title="Treatment details" detail={detailLoading ? 'Loading treatment details…' : detailError || 'This record is currently unavailable. Refresh the pond history and try again.'} onClose={onClose} footer={<ActionButton className="btn-primary" onClick={onClose}>Done</ActionButton>}/>;
  return <TreatmentDetail action={action} pondId={modal.pondId} role={role} identity={identity} command={data.aerator?.recentCommands?.find(item=>item.commandId===action.aeratorCommandId)} demo={demo} demoReadings={data.history} onClose={onClose} onChanged={onChanged} onCommand={onCommand} onReadingSaved={onReadingSaved}/>;
}
