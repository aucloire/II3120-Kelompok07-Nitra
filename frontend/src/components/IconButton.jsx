import React from 'react';
import Icon from './Icons';

export default function IconButton({ name = 'refresh', label, onClick, disabled = false }) {
  return <button type="button" className="btn compact-icon-button" aria-label={label} title={label} onClick={onClick} disabled={disabled}><Icon name={name} size={16}/></button>;
}
