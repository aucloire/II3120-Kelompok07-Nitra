import React, { useEffect, useId, useRef, useState } from 'react';
import Icon from './Icons';

export default function Dropdown({ label, value, options, onChange, disabled = false }) {
  const id = useId();
  const root = useRef(null);
  const list = useRef(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const expanded = open && !disabled && options.length > 0;
  const selected = options.findIndex(option => option.value === value);
  const show = () => { setActive(Math.max(0, selected)); setOpen(true); };
  const choose = index => {
    if (options[index]) onChange(options[index].value);
    setOpen(false);
  };

  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);

  useEffect(() => {
    if (!expanded) return;
    const close = event => { if (!root.current?.contains(event.target)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [expanded]);

  useEffect(() => {
    if (!expanded || !list.current) return;
    const item = list.current.children[active];
    if (!item) return;
    if (item.offsetTop < list.current.scrollTop) list.current.scrollTop = item.offsetTop;
    else if (item.offsetTop + item.offsetHeight > list.current.scrollTop + list.current.clientHeight) list.current.scrollTop = item.offsetTop + item.offsetHeight - list.current.clientHeight;
  }, [expanded, active]);

  function handleKey(event) {
    if (event.key === 'Escape' && expanded) {
      event.preventDefault(); event.stopPropagation(); setOpen(false); return;
    }
    if (event.key === 'Tab') { setOpen(false); return; }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!expanded) show();
      else setActive(index => Math.max(0, Math.min(options.length - 1, index + (event.key === 'ArrowDown' ? 1 : -1))));
    } else if (expanded && ['Home', 'End'].includes(event.key)) {
      event.preventDefault(); setActive(event.key === 'Home' ? 0 : options.length - 1);
    } else if (expanded && ['Enter', ' '].includes(event.key)) {
      event.preventDefault(); choose(active);
    } else if (event.key.length === 1 && event.key !== ' ' && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const index = options.findIndex(option => String(option.label).toLowerCase().startsWith(event.key.toLowerCase()));
      if (index >= 0) { event.preventDefault(); setActive(index); setOpen(true); }
    }
  }

  return <div className="field dropdown-field" ref={root}>
    <span id={`${id}-label`}>{label}</span>
    <button type="button" role="combobox" className="dropdown-trigger" aria-labelledby={`${id}-label ${id}-value`} aria-controls={expanded ? `${id}-options` : undefined} aria-expanded={expanded} aria-haspopup="listbox" aria-activedescendant={expanded && options[active] ? `${id}-option-${active}` : undefined} disabled={disabled || !options.length} onClick={() => expanded ? setOpen(false) : show()} onKeyDown={handleKey} onBlur={event => { if (event.relatedTarget && !root.current?.contains(event.relatedTarget)) setOpen(false); }}>
      <span id={`${id}-value`}>{options[selected]?.label ?? 'Select an option'}</span><Icon name="chevron" size={16}/>
    </button>
    {expanded && <div id={`${id}-options`} ref={list} role="listbox" aria-labelledby={`${id}-label`} className="dropdown-options">
      {options.map((option, index) => <div id={`${id}-option-${index}`} role="option" aria-selected={index === selected} className={`dropdown-option${index === active ? ' active' : ''}`} key={option.value} onMouseDown={event => event.preventDefault()} onClick={() => choose(index)}><span>{option.label}</span>{index === selected && <Icon name="check" size={14}/>}</div>)}
    </div>}
  </div>;
}
