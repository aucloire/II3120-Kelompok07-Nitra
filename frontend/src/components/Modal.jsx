import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Icon from './Icons';

export function useDismissGuard(onClose, dirty, blocked) {
  const [destination, setDestination] = useState(null);
  const keep = () => setDestination(null);
  const request = (next = onClose) => {
    if (blocked) return;
    if (destination) { keep(); return; }
    if (dirty) setDestination(() => next);
    else next();
  };
  return {
    request,
    confirmation: destination ? { keep, discard: () => { if (!blocked) destination(); } } : null,
  };
}

export default function Modal({ title, detail, children, onClose, footer, className = '', confirmation = null }) {
  const panel = useRef(null);
  const keepButton = useRef(null);
  const closeRef = useRef(onClose);
  const previousFocus = useRef(null);
  closeRef.current = onClose;

  useEffect(() => {
    const previous = document.activeElement;
    const dialog = panel.current;
    const focusable = () => [...dialog.querySelectorAll('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled), a[href], [tabindex]')]
      .filter(element => element.tabIndex >= 0 && element.getClientRects().length);
    dialog.focus({ preventScroll: true });
    const handler = event => {
      if (event.defaultPrevented || [...document.querySelectorAll('.modal-overlay [role="dialog"]')].at(-1) !== dialog) return;
      if (event.key === 'Escape') { event.preventDefault(); closeRef.current(); }
      if (event.key !== 'Tab') return;
      const items = focusable();
      const index = items.indexOf(document.activeElement);
      if (!items.length) { event.preventDefault(); dialog.focus(); }
      else if (event.shiftKey && index <= 0) { event.preventDefault(); items.at(-1).focus(); }
      else if (!event.shiftKey && (index < 0 || index === items.length - 1)) { event.preventDefault(); items[0].focus(); }
    };
    document.addEventListener('keydown', handler);
    return () => {
      document.removeEventListener('keydown', handler);
      if (previous?.isConnected && !document.activeElement?.closest('.modal-overlay')) previous.focus({ preventScroll: true });
    };
  }, []);

  const confirming = Boolean(confirmation);
  useEffect(() => {
    if (confirming) {
      previousFocus.current = document.activeElement;
      keepButton.current?.focus({ preventScroll: true });
    } else if (previousFocus.current?.isConnected) {
      previousFocus.current.focus({ preventScroll: true });
      previousFocus.current = null;
    }
  }, [confirming]);

  return createPortal(<div className="modal-overlay" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={confirming ? 'Discard unsaved changes?' : title} className={`modal ${className}`}>
      <div className="modal-titlebar"><h2>{confirming ? 'Discard unsaved changes?' : title}</h2><button type="button" className="icon-button modal-x" aria-label="Close dialog" onClick={onClose}><Icon name="x"/></button></div>
      <div hidden={confirming}>
        {detail && <p className="modal-detail">{detail}</p>}
        <div className="modal-content">{children}</div>
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
      {confirmation && <><div className="modal-content"><p role="status">Unsaved input will be lost. Changes or readings already saved will remain recorded.</p></div><div className="modal-footer"><button ref={keepButton} type="button" className="btn btn-primary" onClick={confirmation.keep}>Keep editing</button><ActionButton className="btn-secondary" onClick={confirmation.discard}>Discard changes</ActionButton></div></>}
    </div>
  </div>, document.body);
}

export function ActionButton({ children, onClick, disabled, className = '', icon }) {
  return <button type="button" className={`btn ${className}`} onClick={onClick} disabled={disabled}>{icon && <Icon name={icon} size={icon === 'bolt-white' ? 16 : 15}/>} {children}</button>;
}
