import React, { useEffect, useState } from 'react';
import App from './App';
import { api, readSessionToken } from './api';
import waterDrop from './assets/nitra-water-drop.svg';
import pondArt from './assets/auth-ponds.svg';
import './auth.css';

const DEMO = import.meta.env.VITE_DEMO_MODE === 'true';
const TOKEN = 'nitra_access_token';
const EXPIRY = 'nitra_access_expiry';
function clearSession() { sessionStorage.removeItem(TOKEN); sessionStorage.removeItem(EXPIRY); }
function message(error) { return error instanceof TypeError ? 'Cannot connect to the API. Check that the backend is running.' : error.message; }

function AuthForm({ onLogin, notice }) {
  const [register, setRegister] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [code, setCode] = useState('');
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  function switchMode(value) { setRegister(value); setPassword(''); setConfirm(''); setCode(''); setError(''); setSuccess(''); setVisible(false); }
  async function submit(event) {
    event.preventDefault(); if (busy) return;
    setError(''); setSuccess('');
    if (register && !/^[a-z0-9][a-z0-9_.-]{2,79}$/.test(username.trim().toLowerCase())) { setError('Use 3–80 letters, numbers, dots, underscores or hyphens.'); return; }
    if (register && password !== confirm) { setError('Passwords do not match.'); return; }
    setBusy(true);
    try {
      const credentials = { username: username.trim().toLowerCase(), password };
      if (register) {
        await api('/auth/register', { method:'POST', body:{...credentials, invitationCode:code.trim()} });
        switchMode(false); setSuccess('Account created. Sign in with your new operator account.');
      } else {
        const token = await api('/auth/login', { method:'POST', body:credentials });
        sessionStorage.setItem(TOKEN, token.accessToken);
        sessionStorage.setItem(EXPIRY, String(Date.now() + token.expiresIn * 1000));
        try { onLogin(await api('/auth/me')); } catch (err) { clearSession(); throw err; }
      }
    } catch (err) { setError(message(err)); } finally { setBusy(false); }
  }
  return <main className="auth-layout">
    <aside className="auth-visual"><div className="auth-brand"><span className="brand-mark"><img src={waterDrop} alt="" width="24" height="26"/></span>Nitrá</div><img className="auth-art" src={pondArt} alt="Stylized aerial view of aquaculture ponds"/><div className="auth-story"><span>INTELLIGENT AQUACULTURE</span><h1>Better water.<br/>Smarter decisions.</h1><p>Monitor water quality, anticipate risk, and make informed decisions for sustainable aquaculture.</p></div></aside>
    <section className="auth-side"><div className="auth-form-wrap"><div className="auth-eyebrow">NITRÁ WORKSPACE</div><h2>{register?'Create your account':'Welcome back'}</h2><p className="auth-subtitle">{register?'Use the invitation code provided by your pond manager.':'Sign in to your pond monitoring dashboard.'}</p>
      {notice && !success && <p role="status" className="auth-notice">{notice}</p>}{success && <p role="status" className="auth-notice">{success}</p>}{error && <p role="alert" className="form-error">{error}</p>}
      <form onSubmit={submit} className="auth-form">
        {register && <label>Invitation code<input required value={code} onChange={e=>setCode(e.target.value)} minLength={43} maxLength={43} autoComplete="off" placeholder="Paste your invitation code"/></label>}
        <label>Username<input required minLength={3} maxLength={80} autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} placeholder="Enter your username"/></label>
        <label>Password<span className="auth-password"><input required type={visible?'text':'password'} minLength={register?12:1} maxLength={1024} autoComplete={register?'new-password':'current-password'} value={password} onChange={e=>setPassword(e.target.value)} placeholder={register?'At least 12 characters':'Enter your password'}/><button type="button" onClick={()=>setVisible(v=>!v)} aria-label={visible?'Hide password':'Show password'} title={visible?'Hide password':'Show password'}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{visible ? <><path d="M10.73 5.08A10.94 10.94 0 0 1 12 5c7 0 11 7 11 7a18.2 18.2 0 0 1-3.07 3.97M6.61 6.61C3.11 8.46 1 12 1 12s4 7 11 7a10.7 10.7 0 0 0 5.39-1.39"/><path d="M9.88 9.88a3 3 0 0 0 4.24 4.24M3 3l18 18"/></> : <><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12Z"/><circle cx="12" cy="12" r="3"/></>}</svg></button></span></label>
        {register && <label>Confirm password<input required type={visible?'text':'password'} autoComplete="new-password" value={confirm} onChange={e=>setConfirm(e.target.value)} minLength={12} maxLength={1024} placeholder="Repeat your password"/></label>}
        <button className="btn btn-primary auth-submit" disabled={busy}>{busy?'Please wait…':register?'Create account':'Sign in'}</button>
      </form><div className="auth-switch">{register?'Already have an account?':'Have an invitation code?'} <button disabled={busy} onClick={()=>switchMode(!register)}>{register?'Sign in':'Create an account'}</button></div><p className="auth-footnote">Authorized personnel only · Nitrá</p></div></section>
  </main>;
}

function Invitations({ onClose }) {
  const [items,setItems]=useState([]), [code,setCode]=useState(''), [error,setError]=useState(''), [busy,setBusy]=useState(false), [copied,setCopied]=useState(false);
  async function refresh(){ const data=await api('/auth/invitations'); setItems(data.invitations); }
  useEffect(()=>{refresh().catch(e=>setError(message(e)));},[]);
  useEffect(()=>{const close=e=>{if(e.key==='Escape')onClose();};window.addEventListener('keydown',close);return()=>window.removeEventListener('keydown',close);},[onClose]);
  async function act(path){setBusy(true);setError('');try{const result=await api(path,{method:'POST'});if(result.invitationCode){setCode(result.invitationCode);setCopied(false);}await refresh();}catch(e){setError(message(e));}finally{setBusy(false);}}
  return <div className="modal-overlay"><section className="modal invitation-modal" role="dialog" aria-modal="true" aria-labelledby="invite-title"><div className="modal-titlebar"><h2 id="invite-title">Manage invitations</h2><button className="icon-button" onClick={onClose} aria-label="Close invitations" autoFocus>×</button></div><p className="modal-explain">Create a single-use operator invitation. Each code expires after 24 hours. Share it privately; codes are only shown once.</p>{error&&<p role="alert" className="form-error">{error}</p>}<button className="btn btn-primary" disabled={busy} onClick={()=>act('/auth/invitations')}>Generate invitation</button>{code&&<div className="invite-code"><label>New invitation code<input readOnly value={code} onFocus={e=>e.target.select()}/></label><button className="btn" onClick={async()=>{try{await navigator.clipboard.writeText(code);setCopied(true);}catch{setError('Copy unavailable. Select and copy the code manually.');}}}>{copied?'Copied':'Copy'}</button></div>}<h3>Recent invitations</h3><div className="invite-list">{items.map(item=><div key={item.invitationId}><span><strong>{item.status}</strong><small>Expires {new Date(item.expiresAt).toLocaleString()}</small></span>{item.status==='active'&&<button className="btn" disabled={busy} onClick={()=>act(`/auth/invitations/${item.invitationId}/revoke`)}>Revoke</button>}</div>)}{!items.length&&<p>No invitations yet.</p>}</div></section></div>;
}

export default function AuthGate(){
  const [identity,setIdentity]=useState(null),[checking,setChecking]=useState(!DEMO&&!!readSessionToken()),[notice,setNotice]=useState(''),[failure,setFailure]=useState(''),[invites,setInvites]=useState(false),[retry,setRetry]=useState(0);
  function logout(reason=''){clearSession();setIdentity(null);setInvites(false);setChecking(false);setNotice(reason);setFailure('');}
  useEffect(()=>{if(DEMO)return;const expire=()=>logout('Your session expired. Please sign in again.');window.addEventListener('nitra:expired',expire);return()=>window.removeEventListener('nitra:expired',expire);},[]);
  useEffect(()=>{if(DEMO||!readSessionToken())return;const ctrl=new AbortController();setChecking(true);setFailure('');api('/auth/me',{signal:ctrl.signal}).then(user=>{if(!ctrl.signal.aborted)setIdentity(user);}).catch(err=>{if(!ctrl.signal.aborted){if(err.status===401)logout('Please sign in again.');else setFailure(message(err));}}).finally(()=>{if(!ctrl.signal.aborted)setChecking(false);});return()=>ctrl.abort();},[retry]);
  useEffect(()=>{if(!identity)return;const expires=Number(sessionStorage.getItem(EXPIRY));if(!expires)return;const timer=setTimeout(()=>logout('Your session expired. Please sign in again.'),Math.max(0,expires-Date.now()));return()=>clearTimeout(timer);},[identity]);
  if(DEMO)return <App/>;
  if(checking||failure)return <main className="auth-status"><p role="status">{failure||'Checking your session…'}</p>{failure&&<><button className="btn" onClick={()=>setRetry(x=>x+1)}>Retry</button><button className="btn" onClick={()=>logout()}>Sign out</button></>}</main>;
  if(!identity)return <AuthForm notice={notice} onLogin={user=>{setNotice('');setIdentity(user);}}/>;
  return <><App identity={identity} onLogout={()=>logout()} onInvitations={()=>setInvites(true)}/>{invites&&identity.role==='manager'&&<Invitations onClose={()=>setInvites(false)}/>}</>;
}
