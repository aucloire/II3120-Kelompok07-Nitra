import React, { useEffect } from 'react';
import Icon from './Icons';

export default function Modal({ title, detail, children, onClose, footer, className = '' }) {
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

export function ActionButton({ children, onClick, disabled, className = '', icon }) {
  return <button type="button" className={`btn ${className}`} onClick={onClick} disabled={disabled}>{icon&&<Icon name={icon} size={icon==='bolt-white'?16:15}/>} {children}</button>;
}
