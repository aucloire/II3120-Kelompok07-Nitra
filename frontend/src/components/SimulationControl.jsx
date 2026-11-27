import React, { useEffect, useState } from 'react';
import { api, formatWib } from '../api';
import { startPolling } from '../polling';

const MODES = [
  ['automatic', 'Automatic cycle'], ['stable', 'Stable conditions'],
  ['decline', 'Declining DO'], ['hold', 'Hold current conditions'], ['recover', 'Recovery'],
];

export default function SimulationControl({ onLogout }) {
  const [state, setState] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    if (busy) return;
    return startPolling(async signal => {
      try {
        // Never start telemetry from this page until the presenter permission is verified.
        const current = await api('/demo/control', { signal });
        if (signal.aborted) return null;
        setState(current);
        const tick = await api('/demo/tick', { method: 'POST', signal });
        if (signal.aborted) return null;
        if (tick.readingsAdded) {
          const updated = await api('/demo/control', { signal });
          if (!signal.aborted) setState(updated);
        }
        if (!signal.aborted) setError(tick.forecastUnavailable?.length ? `Forecast unavailable: ${tick.forecastUnavailable.join(', ')}` : '');
        return tick.nextPollMs;
      } catch (err) {
        if (!signal.aborted) {
          setError(err.message);
          if (err.status === 403 || err.status === 404) setState(null);
        }
        throw err;
      }
    }, { interval: 30000 });
  }, [busy, refresh]);

  async function change(body) {
    if (busy || !state) return;
    setBusy(true); setError('');
    try {
      const updated = await api('/demo/control', { method: 'PATCH', body });
      setState(updated);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <main style={{maxWidth: 680, margin: '48px auto', padding: '0 20px'}}>
    <header style={{display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 24}}>
      <div><h1>Nitrá</h1><p>Presenter controller</p></div>
      <a className="btn btn-secondary" href="/">Dashboard</a>
      <button type="button" className="btn btn-secondary" onClick={onLogout}>Sign out</button>
    </header>
    <section className="panel" style={{padding: 24}}>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!state ? <><p role="status">{error ? 'Presenter access unavailable.' : 'Checking presenter access…'}</p><button className="btn btn-secondary" onClick={()=>setRefresh(n=>n+1)}>Retry</button></> : <>
        <h2>Kolam A (Demo)</h2>
        <p className="modal-note">P001 · Synthetic telemetry · {state.paused ? 'Paused' : 'Running'}</p>
        <dl className="command-audit">
          <dt>Dissolved oxygen</dt><dd>{state.values.DO.toFixed(2)} mg/L</dd>
          <dt>pH</dt><dd>{state.values.PH.toFixed(2)}</dd>
          <dt>Temperature</dt><dd>{state.values.TEMPERATURE.toFixed(2)} °C</dd>
          <dt>Latest observation (WIB)</dt><dd>{formatWib(state.latestRecordedAt)}</dd>
        </dl>
        <fieldset disabled={busy} style={{border: 0, padding: 0, margin: '20px 0'}}>
          <legend>Water quality scenario</legend>
          {MODES.map(([value,label]) => <label key={value} style={{display:'block', marginTop:12}}><input type="radio" name="scenario" checked={state.mode===value} onChange={()=>change({mode:value})}/> {label}</label>)}
        </fieldset>
        <div style={{display:'flex', flexWrap:'wrap', gap:12}}>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={()=>change({paused:!state.paused})}>{state.paused ? 'Resume telemetry' : 'Pause telemetry'}</button>
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={()=>change({mode:'automatic',paused:false})}>Restore automatic operation</button>
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={()=>setRefresh(n=>n+1)}>Refresh</button>
        </div>
        <p className="modal-note" style={{marginTop:16}}>Changes affect subsequent five-minute synthetic observations. Pausing stops new observations. Recovery does not establish physical aerator effectiveness.</p>
      </>}
    </section>
  </main>;
}
