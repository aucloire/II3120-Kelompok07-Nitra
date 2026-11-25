import React from 'react';
import sprite from '../assets/figma-icons.svg';

const drawings = {
  chevron: <path d="m6 9 6 6 6-6" />,
  arrow: <path d="M12 5v14m-7-7 7 7 7-7" />,
  x: <path d="M18 6 6 18M6 6l12 12" />,
  sliders: <><path d="M4 7h16M4 12h16M4 17h16"/><path d="M9 4v6M15 9v6M9 14v6"/></>,
  user: <><circle cx="12" cy="8" r="3"/><path d="M5.5 20v-2.5A6.5 6.5 0 0 1 12 11a6.5 6.5 0 0 1 6.5 6.5V20"/></>,
  alert: <><path d="m10.3 3.6-8 14A2.5 2.5 0 0 0 4.5 21h15a2.5 2.5 0 0 0 2.2-3.4l-8-14a2 2 0 0 0-3.4 0Z"/><path d="M12 9v5m0 4h.01"/></>,
  drop: <path d="M12 2s-7 8-7 12a7 7 0 1 0 14 0c0-4-7-12-7-12Z" />,
  thermometer: <><path d="M10 14V5a2 2 0 0 1 4 0v9a4 4 0 1 1-4 0Z"/><path d="M12 8v9"/></>,
  beaker: <><path d="M9 2h6m-5 0v7l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V2"/><path d="M7.5 15h9"/></>,
  waves: <><path d="M2 8c3-3 5 3 8 0s5-3 8 0 3 0 4 0M2 13c3-3 5 3 8 0s5-3 8 0 3 0 4 0M2 18c3-3 5 3 8 0s5-3 8 0 3 0 4 0"/></>,
  bolt: <path d="m13 2-8 11h6l-1 9 9-12h-6l0-8Z" />,
  power: <><path d="M12 2v10"/><path d="M6 5a9 9 0 1 0 12 0"/></>,
  plus: <path d="M12 5v14M5 12h14" />,
  lock: <><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></>,
  check: <path d="m4 12 5 5L20 6" />,
  clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/></>,
  edit: <><path d="m15 5 4 4M4 20l5-.9L20 8a2.8 2.8 0 0 0-4-4L5 15 4 20Z"/></>,
  refresh: <><path d="M3 11a9 9 0 0 1 16-5l2 3M21 13a9 9 0 0 1-16 5l-2-3"/><path d="M21 3v6h-6M3 21v-6h6"/></>,
};

/** Line icon shapes match the 16/18/24px Figma icon slots. */
const FIGMA_ICONS = { chevron:16, sliders:16, user:17, alert:24, arrow:16, drop:18, thermometer:18, beaker:18, waves:18, bolt:18, power:18, lock:12, plus:16 };

export default function Icon({ name, size = 16, strokeWidth = 1.8, className = '' }) {
  if (FIGMA_ICONS[name]) return <svg className={className} width={size} height={size} viewBox={`0 0 ${FIGMA_ICONS[name]} ${FIGMA_ICONS[name]}`} aria-hidden="true"><use href={`${sprite}#${name}`} /></svg>;
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={strokeWidth} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{drawings[name] || drawings.info}</svg>;
}
