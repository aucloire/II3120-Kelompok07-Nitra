import React, { useState } from 'react';
import { formatWib } from '../api';
import { ActionButton } from './Modal';

export const PARAMETERS = {
  DO: { label: 'Dissolved oxygen', unit: 'mg/L', min: 0, max: 40 },
  TEMPERATURE: { label: 'Temperature', unit: '°C', min: -5, max: 60 },
  PH: { label: 'Water pH', unit: null, min: 0, max: 14 },
  SALINITY: { label: 'Salinity', unit: 'ppt', min: 0, max: 70 },
};
export const ACTION_TYPES = { recheck: 'Field Sensor Recheck', aeration: 'Manual Aeration', other: 'Other Water Quality Treatment' };
export const statusLabel = value => ({ pending: 'Pending', assigned: 'Assigned', in_progress: 'In progress', completed: 'Completed', cancelled: 'Cancelled', improved: 'Improved', unchanged: 'Unchanged', worsened: 'Worsened' }[value] || value || '—');
export const personLabel = (username, id) => username || (id ? `User ${id.slice(0, 8)}` : 'Unassigned');
export const eventActor = event => event?.actorUsername || (event?.actorUserId ? personLabel(null, event.actorUserId) : event?.actorRole?.replaceAll('_', ' ') || '—');
export const actionLabel = action => {
  if (action.aeratorCommandId || action.decisionType === 'confirm_aerator_command') return `Turn ${action.actionType === 'aeration_shutdown' ? 'OFF' : 'ON'} Aerator ${action.aeratorId || ''}`.trim();
  return ACTION_TYPES[action.actionType] || action.actionType?.replaceAll('_', ' ') || action.decisionType?.replaceAll('_', ' ') || '—';
};
const evaluationFormatter = new Intl.NumberFormat('en-US', { maximumFractionDigits: 3 });
export const valueLabel = (value, code) => value == null ? '—' : `${evaluationFormatter.format(value)}${PARAMETERS[code]?.unit ? ` ${PARAMETERS[code].unit}` : ''}`;
export function evaluationLabel(action) {
  if (action.evaluationStatus === 'pending') return 'Pending evaluation';
  if (action.evaluationStatus === 'unavailable') return 'Evaluation unavailable';
  if (action.evaluationBeforeValue != null && action.evaluationAfterValue != null) return `${statusLabel(action.evaluationStatus)} · ${valueLabel(action.evaluationBeforeValue, action.evaluationParameterCode)} → ${valueLabel(action.evaluationAfterValue, action.evaluationParameterCode)}`;
  return statusLabel(action.evaluationStatus);
}
export const triggerLabel = action => action.alertType === 'actual' ? 'Actual Alert' : action.alertType === 'predictive' ? 'Predictive Alert' : action.alertId ? 'Linked Alert' : 'Manual Action';

export default function TreatmentLog({ actions, myActions, role, alerts, commands, loading, canRecord, onRecord, onDetails }) {
  const [filter, setFilter] = useState(role === 'operator' ? 'mine' : 'all');
  const mine = role === 'operator' && filter === 'mine';
  const visible = mine ? myActions : actions;
  return <section className="panel log-panel">
    <div className="log-title"><h2>Treatment &amp; evaluation log</h2><div className="log-tools">{role === 'operator' && <div className="log-filter" role="group" aria-label="Treatment filter">{[['mine', 'My assignments'], ['all', 'All']].map(([value, label]) => <button type="button" key={value} aria-pressed={filter===value} onClick={()=>setFilter(value)}>{label}</button>)}</div>}<ActionButton className="btn-secondary" icon="plus" onClick={onRecord} disabled={!canRecord}>Record Manual Action</ActionButton></div></div>
    <div className="log-scroll"><table><thead><tr><th>Action ID</th><th>Timestamp (WIB)</th><th>Trigger Type</th><th>Decision / Command</th><th>Executor / Status</th><th>Post-Treatment Impact</th></tr></thead><tbody>
      {visible.length ? visible.map(action => {
        const alert = alerts.find(item => item.alertId === action.alertId);
        const command = commands.find(item=>item.commandId===action.aeratorCommandId);
        const executor = action.assigneeUsername || (action.assigneeId ? personLabel(null, action.assigneeId) : eventActor(action.events?.at(-1)));
        const executorStatus = [executor !== '—' ? executor : command?.actor?.username, statusLabel(action.status), command?.commandStatus].filter(Boolean).join(' · ');
        return <tr key={action.actionId}>
          <td className="action-id"><button type="button" className="log-command" title={action.actionId} onClick={() => onDetails(action.actionId)}>{action.actionId}</button></td>
          <td>{formatWib(action.createdAt)}</td>
          <td>{triggerLabel({...action, alertType: action.alertType || alert?.alertType})}</td>
          <td className="action-decision" title={actionLabel(action)}>{actionLabel(action)}</td>
          <td title={executorStatus}>{executorStatus}</td>
          <td className={action.evaluationStatus === 'improved' ? 'improved' : action.evaluationStatus === 'worsened' ? 'worsened' : ''} title={evaluationLabel(action)}>{evaluationLabel(action)}</td>
        </tr>;
      }) : <tr><td colSpan="6" className="empty-row">{loading ? 'Loading treatment history…' : mine ? 'No assignments for you in this pond.' : 'No treatment actions recorded for this pond.'}</td></tr>}
    </tbody></table></div>
  </section>;
}
