import React, { useEffect, useId, useRef, useState } from 'react';
import IconButton from './IconButton';
import { api, formatWib } from '../api';
import Icon from './Icons';
import Modal, { ActionButton } from './Modal';

const EMPTY = { notifications: [], unreadCount: 0, limit: 100 };
const PARAMETERS = { DO: 'Dissolved oxygen', TEMPERATURE: 'Temperature', PH: 'Water pH', SALINITY: 'Salinity' };
const STATUS = { queued: 'requested', dispatched: 'dispatched', executed: 'reported executed', failed: 'failed', expired: 'expired' };

function NotificationItem({ item, busy, activate, canOpenPond }) {
  const descriptionId = useId();
  const command = item.kind === 'command';
  const treatment = item.kind === 'treatment';
  const assigned = treatment && item.treatmentEvent === 'assigned';
  const warning = command ? ['failed', 'expired'].includes(item.commandStatus) : !treatment && item.alertStatus === 'active';
  const title = command ? `Aerator ${item.targetState.toUpperCase()} · ${STATUS[item.commandStatus] || item.commandStatus}` : treatment ? (assigned ? 'New field check assigned' : 'Treatment completed') : `${PARAMETERS[item.parameterCode] || item.parameterCode} · ${item.alertType === 'predictive' ? 'Predicted risk' : 'Threshold warning'}`;
  const action = canOpenPond ? (treatment ? (assigned ? 'View assignment' : 'View treatment') : 'Open pond') : 'Mark as read';
  return <button type="button" disabled={busy || (!canOpenPond && item.read)} onClick={() => activate(item, canOpenPond)} aria-label={`${title} · ${action}${item.read ? '' : ' · Unread'}`} aria-describedby={descriptionId} className={`notification-item${item.read ? '' : ' notification-unread'}`}>
    <span className={`notification-icon${warning ? ' notification-warning' : ''}`}><Icon name={command ? 'power' : treatment ? 'check' : 'alert'} size={18}/></span>
    <span className="notification-copy" id={descriptionId}>
      <span className="notification-title"><strong>{title}</strong>{!item.read && <span className="notification-dot" aria-hidden="true"/>}</span>
      <span className="notification-location">Pond {item.pondId} · {item.pondName}{command ? ` · ${item.aeratorId}` : ''}</span>
      {command ? <><span className="notification-line">Requested by {item.requestedBy || 'Unknown user'}{item.requesterRole ? ` · ${item.requesterRole.replaceAll('_', ' ')}` : ''}</span><span className="notification-line">{item.reason}</span><small className="notification-command-id">{item.commandId}</small></> : treatment ? <><span className="notification-line">{assigned ? 'Assigned by' : 'Completed by'} {item.actorUsername || 'Authorized user'}{!assigned && item.assigneeUsername ? ` · Assigned to ${item.assigneeUsername}` : ''}</span><span className="notification-line">{item.reason || (assigned ? 'Review the assigned field check.' : 'Review the recorded result.')}</span><small>Current status: {item.treatmentStatus?.replaceAll('_', ' ') || 'Unavailable'}</small></> : <span className="notification-line">{item.alertStatus === 'resolved' ? 'Resolved' : 'Active'}{item.targetAt ? ` · Forecast for ${formatWib(item.targetAt)} WIB` : ''}</span>}
      <small>{formatWib(item.createdAt)} WIB</small>
    </span>
    {canOpenPond ? <Icon name="chevron" className="notification-chevron" size={16}/> : !item.read && <Icon name="check" size={16}/>}
  </button>;
}

export default function Notifications({ role, ponds, onOpenPond, onOpenTreatment }) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('all');
  const [feed, setFeed] = useState(EMPTY);
  const [activity, setActivity] = useState(EMPTY);
  const [activityKind, setActivityKind] = useState(null);
  const list = useRef(null);
  const [error, setError] = useState('');
  const [activityError, setActivityError] = useState('');
  const [writeError, setWriteError] = useState('');
  const [ready, setReady] = useState(false);
  const [activityReady, setActivityReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const pending = useRef(false);
  const generation = useRef(0);
  const bell = useRef(null);
  const activityMode = open && (filter === 'treatment' || (filter === 'command' && role === 'manager'));

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    const poll = async () => {
      const version = generation.current;
      try {
        const next = await api('/notifications', { signal: controller.signal });
        if (!controller.signal.aborted && version === generation.current && !pending.current) {
          setFeed(next); setReady(true); setError('');
        }
      } catch (err) {
        if (!controller.signal.aborted && version === generation.current) setError(err.message);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 15000);
      }
    };
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [refresh]);

  useEffect(() => {
    if (!activityMode) return;
    setActivityKind(filter);
    setActivity(EMPTY); setActivityReady(false); setActivityError('');
    const controller = new AbortController();
    let timer;
    const poll = async () => {
      const version = generation.current;
      try {
        const next = await api(`/notifications?kind=${filter}` , { signal: controller.signal });
        if (!controller.signal.aborted && version === generation.current && !pending.current) {
          setActivity(next); setActivityReady(true); setActivityError('');
        }
      } catch (err) {
        if (!controller.signal.aborted && version === generation.current) setActivityError(err.message);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 15000);
      }
    };
    poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [activityMode, filter, refresh]);

  const markRead = async ids => {
    if (!ids.length || pending.current) return false;
    pending.current = true;
    generation.current += 1;
    setBusy(true); setWriteError('');
    const marked = new Set(ids);
    const update = previous => {
      const notifications = previous.notifications.map(item => marked.has(item.notificationId) ? {...item, read: true} : item);
      return {...previous, notifications, unreadCount: notifications.filter(item => !item.read).length};
    };
    try {
      await api('/notifications/read', { method: 'POST', body: {notificationIds: ids} });
      setFeed(update); setActivity(update);
      return true;
    } catch (err) { setWriteError(err.message); return false; }
    finally {
      pending.current = false;
      setBusy(false); setRefresh(value => value + 1);
    }
  };

  const close = () => { setOpen(false); bell.current?.focus(); };
  const activate = async (item, canOpenPond) => {
    if (pending.current || (!item.read && !await markRead([item.notificationId]))) return;
    if (!canOpenPond) return;
    close();
    if (item.kind === 'treatment') onOpenTreatment(item.pondId, item.actionId);
    else onOpenPond(item.pondId);
  };
  const matchesActivity = activityKind === filter;
  const current = activityMode ? (matchesActivity ? activity : EMPTY) : feed;
  const visible = filter === 'unread' ? current.notifications.filter(item => !item.read) : current.notifications;
  const unread = visible.filter(item => !item.read).map(item => item.notificationId);
  const currentError = activityMode ? (matchesActivity ? activityError : '') : error;
  const loaded = activityMode ? matchesActivity && activityReady : ready;
  useEffect(() => { if (list.current) list.current.scrollTop = 0; }, [filter]);

  return <>
    <button ref={bell} type="button" className="btn notification-trigger" aria-label={`Notifications${ready ? `, ${feed.unreadCount} unread recent events` : ', status unavailable'}`} title="Notifications" aria-expanded={open} onClick={() => {setFilter('all'); setOpen(true); setRefresh(value => value + 1);}}>
      <Icon name="bell" size={18}/>{ready && feed.unreadCount > 0 && <span className="notification-count">{feed.unreadCount > 99 ? '99+' : feed.unreadCount}</span>}
    </button>
    {open && <Modal title="Notifications" detail="Water quality alerts, aerator activity and treatment updates across ponds." className="notification-modal" onClose={close} footer={<><ActionButton className="btn-secondary" disabled={busy || !unread.length} onClick={() => markRead(unread)}>Mark visible as read</ActionButton><ActionButton className="btn-primary" onClick={close}>Done</ActionButton></>}>
      <div className="notification-tabs" role="group" aria-label="Filter notifications">{[['all', 'All'], ['unread', 'Unread'], ['treatment', role === 'operator' ? 'Assignments' : 'Treatments'], ...(role === 'manager' ? [['command', 'Aerator activity']] : [])].map(([value, label]) => <button key={value} type="button" aria-pressed={filter === value} className={filter === value ? 'selected' : ''} onClick={() => setFilter(value)}>{label}</button>)}</div>
      <div className="notification-toolbar"><span>{loaded ? `${current.unreadCount} unread · Latest ${current.limit} events` : 'Loading events…'}</span><IconButton label="Refresh notifications" disabled={busy} onClick={() => setRefresh(value => value + 1)}/></div>
      {currentError && <p className="form-error" role="alert">Unable to refresh: {currentError}</p>}{writeError && <p className="form-error" role="alert">{writeError}</p>}
      <div ref={list} className="notification-list" aria-busy={!loaded && !currentError}>{visible.map(item => <NotificationItem key={item.notificationId} item={item} busy={busy} activate={activate} canOpenPond={ponds.some(pond => pond.pondId === item.pondId)}/>)}{!loaded && !currentError && <p className="notification-empty" role="status">Loading events…</p>}{loaded && !visible.length && <p className="notification-empty">{filter === 'unread' ? 'You are all caught up.' : 'No events recorded yet.'}</p>}</div>
    </Modal>}
  </>;
}
