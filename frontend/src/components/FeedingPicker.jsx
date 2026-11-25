import React, { useState } from 'react';
import Icon from './Icons';

const pad = n => String(n).padStart(2, '0');
const dateKey = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
export const wibInput = value => value == null || value === '' ? '' : new Date(new Date(value).getTime() + 25200000).toISOString().slice(0, 16);
export function parseFeeding(value, label = 'Last feeding') {
  if (!value) return null;
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) throw new Error(`Enter ${label.toLowerCase()} as YYYY-MM-DD and HH:mm (WIB).`);
  const date = new Date(`${value}+07:00`);
  if (!Number.isFinite(date.getTime()) || wibInput(date) !== value) throw new Error(`Enter a valid ${label.toLowerCase()} date and time.`);
  if (date.getTime() > Date.now()) throw new Error(`${label} must not be in the future.`);
  return date.toISOString();
}

export default function FeedingPicker({ value, onChange, disabled, dateOnly = false, label = dateOnly ? 'Stocking date' : 'Last feeding' }) {
  const [open, setOpen] = useState(false);
  const today = wibInput(Date.now()).slice(0, 10);
  const [date = '', time = ''] = value.split('T');
  const [month, setMonth] = useState(() => today.slice(0, 7));
  const [year, monthNumber] = month.split('-').map(Number);
  const first = new Date(Date.UTC(year, monthNumber - 1, 1));
  const days = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const offset = (first.getUTCDay() + 6) % 7;
  const title = first.toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' });
  const update = (d, t) => onChange(dateOnly ? d : d || t ? `${d}T${t}` : '');
  const shift = n => {
    const next = new Date(Date.UTC(year, monthNumber - 1 + n, 1));
    setMonth(dateKey(next.getUTCFullYear(), next.getUTCMonth(), 1).slice(0, 7));
  };
  const toggle = () => {
    if (!open) setMonth(/^\d{4}-(0[1-9]|1[0-2])-\d{2}$/.test(date) && date <= today ? date.slice(0, 7) : today.slice(0, 7));
    setOpen(!open);
  };
  return <div className={`field ${dateOnly ? 'settings-stocking' : 'settings-feeding'}`}>
    <span>{label} (WIB)</span>
    <div className={`feeding-fields ${dateOnly ? 'date-only' : ''}`}>
      <input type="text" aria-label={`${label} date (YYYY-MM-DD)`} placeholder="YYYY-MM-DD" maxLength={10} value={date} disabled={disabled} onChange={e => update(e.target.value, time)}/>
      {!dateOnly && <input type="text" aria-label={`${label} time (HH:mm)`} placeholder="HH:mm" maxLength={5} value={time} disabled={disabled} onChange={e => update(date, e.target.value)}/>}
      <button type="button" className="feeding-trigger" aria-label={`Choose ${label.toLowerCase()}${dateOnly ? '' : ' date and time'}`} aria-expanded={open && !disabled} disabled={disabled} onClick={toggle}><Icon name="clock"/></button>
      <button type="button" className="feeding-shortcut" disabled={disabled} onClick={() => { onChange(dateOnly ? today : wibInput(Date.now())); setOpen(false); }}>{dateOnly ? 'Today' : 'Now'}</button>
    </div>
    {open && !disabled && <div className="feeding-calendar">
      <div className="feeding-month">
        <button type="button" aria-label="Previous month" onClick={() => shift(-1)}><Icon name="chevron" className="feeding-prev"/></button>
        <strong>{title}</strong>
        <button type="button" aria-label="Next month" disabled={month >= today.slice(0, 7)} onClick={() => shift(1)}><Icon name="chevron" className="feeding-next"/></button>
      </div>
      <div className="feeding-days">
        {['Mo','Tu','We','Th','Fr','Sa','Su'].map(day => <span key={day}>{day}</span>)}
        {Array.from({ length: offset }, (_, i) => <span key={`blank-${i}`}/>)}
        {Array.from({ length: days }, (_, i) => {
          const key = dateKey(year, monthNumber - 1, i + 1);
          return <button type="button" key={key} aria-label={key} aria-pressed={date === key} disabled={key > today} className={date === key ? 'selected' : key === today ? 'today' : ''} onClick={() => update(key, time)}>{i + 1}</button>;
        })}
      </div>
      {!dateOnly && <div className="feeding-time">
        <span>Time (WIB)</span>
        <div className="feeding-time-options">
          {Array.from({ length: 24 }, (_, h) => <button type="button" key={h} aria-pressed={time.slice(0, 2) === pad(h)} className={time.slice(0, 2) === pad(h) ? 'selected' : ''} onClick={() => update(date || today, `${pad(h)}:${/^\d{2}:\d{2}$/.test(time) ? time.slice(3) : '00'}`)}>{pad(h)}</button>)}
        </div>
        <span>Minutes</span>
        <div className="feeding-time-options minutes">
          {[0, 15, 30, 45].map(m => <button type="button" key={m} aria-pressed={time.slice(3) === pad(m)} className={time.slice(3) === pad(m) ? 'selected' : ''} onClick={() => update(date || today, `${/^\d{2}:\d{2}$/.test(time) ? time.slice(0, 2) : '00'}:${pad(m)}`)}>{pad(m)}</button>)}
        </div>
      </div>}
      <div className="feeding-actions"><button type="button" className="feeding-shortcut" onClick={() => { onChange(''); setOpen(false); }}>Clear</button><button type="button" className="btn btn-primary" onClick={() => setOpen(false)}>Done</button></div>
    </div>}
  </div>;
}
