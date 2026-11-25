import React, { useMemo } from 'react';
import { formatWib } from '../api';

const LABELS = { DO: 'Dissolved Oxygen', TEMPERATURE: 'Temperature', PH: 'pH', SALINITY: 'Salinity' };
const SHORT = { DO: 'DO', TEMPERATURE: 'Temperature', PH: 'pH', SALINITY: 'Salinity' };
const PARAMS = ['DO', 'TEMPERATURE', 'PH', 'SALINITY'];
const WINDOWS = [{ value: '6H', label: 'Last 6H' }, { value: '24H', label: '24H' }, { value: '7D', label: '7D' }];

function chartInfo(history, forecast, threshold, demo = false) {
  const readings = (history || []).filter(x => x.validationStatus === 'valid' && Number.isFinite(x.value) && !Number.isNaN(new Date(x.recordedAt).getTime())).sort((a,b) => new Date(a.recordedAt) - new Date(b.recordedAt));
  if (!readings.length) return null;
  const vals = readings.map(x => x.value);
  const forecastUsable = forecast?.predictionStatus === 'valid' && Number.isFinite(forecast.predictedValue) && (demo || (forecast?.targetAt && new Date(forecast.targetAt).getTime() > Date.now()));
  const predicted = forecastUsable ? forecast.predictedValue : null;
  const bounds = [ ...vals, ...(predicted == null ? [] : [predicted]), threshold?.minValue, threshold?.maxValue ].filter(Number.isFinite);
  let min = Math.min(...bounds), max = Math.max(...bounds);
  const pad = Math.max((max - min) * 0.25, 0.3);
  min = Math.floor((min - pad) * 2) / 2;
  max = Math.ceil((max + pad) * 2) / 2;
  if (max <= min) max = min + 1;
  const x0 = 35, x1 = predicted == null ? 770 : 684;
  const y0 = 14, y1 = 221;
  const toY = v => y1 - ((v - min) / (max - min)) * (y1 - y0);
  const points = readings.map((x,i) => ({ x: x0 + (readings.length === 1 ? 0 : i/(readings.length-1)) * (x1-x0), y: toY(x.value), v:x.value, t:x.recordedAt }));
  const last = points.at(-1);
  const predictionPoint = predicted == null ? null : { x: 770, y: toY(predicted), v: predicted, t:forecast.targetAt };
  return { readings, points, last, predictionPoint, min, max, toY, x0, x1, y0, y1, threshold: threshold?.minValue };
}

export default function TrendChart({ demo = false, parameter, onParameter, range, onRange, history, prediction, threshold, loading }) {
  const info = useMemo(() => chartInfo(history, prediction, threshold, demo), [history, prediction, threshold, demo]);
  const forecastLabel = prediction?.modelVersion ? `AI Forecast (${prediction.modelVersion})` : 'AI Forecast';
  return (
    <section className="panel trend-panel" id="trend-analysis" aria-label="Water quality trends">
      <div className="trend-heading"><div><h2>Water quality trends</h2><p>Measured readings and 60-minute AI forecast</p></div></div>
      <div className="chart-toolbar">
        <div className="parameter-tabs" role="group" aria-label="Select water parameter">
          {PARAMS.map(p => <button key={p} type="button" className={parameter===p?'selected':''} aria-pressed={parameter===p} onClick={()=>onParameter(p)}>{LABELS[p]}</button>)}
        </div>
        <div className="range-tabs" role="group" aria-label="Choose time range">
          {WINDOWS.map(item => <button key={item.value} type="button" className={range===item.value?'selected':''} aria-pressed={range===item.value} onClick={()=>onRange(item.value)}>{item.label}</button>)}
        </div>
      </div>
      <div className="chart-space">
        {info ? <>
          <div className="chart-param-caption">{SHORT[parameter]} {history?.[0]?.unit ? `(${history[0].unit})` : ''}</div>
          <svg className="trend-svg" viewBox="0 0 804 257" role="img" aria-label={`${LABELS[parameter]} history, forecast and configured safety threshold`} preserveAspectRatio="none">
            <defs>
              <linearGradient id="observed-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#dcecef" stopOpacity=".75"/><stop offset="1" stopColor="#dcecef" stopOpacity=".18"/></linearGradient>
            </defs>
            {Array.from({length:5},(_,i)=>{let v=info.max-(info.max-info.min)*i/4;let y=info.toY(v);return <g key={i}><line x1="35" x2="796" y1={y} y2={y} stroke="#dfe9eb" strokeWidth="1"/><text x="5" y={y+4} fontSize="11" fill="#526a73">{v.toFixed(1)}</text></g>})}
            <path d={`M${info.x0},${info.y1} L${info.points.map(p=>`${p.x},${p.y}`).join(' L')} L${info.last.x},${info.y1} Z`} fill="url(#observed-fill)"/>
            {info.predictionPoint && <rect x={info.last.x} y={info.y0} width={804-info.last.x} height={info.y1-info.y0} fill="#e4f0f2" opacity=".82"/>}
            {Number.isFinite(info.threshold) && <>
              <rect x="35" y={info.toY(info.threshold)} width="761" height={Math.max(0,info.y1-info.toY(info.threshold))} fill="#fff0e7" opacity=".62" />
              <line x1="35" x2="796" y1={info.toY(info.threshold)} y2={info.toY(info.threshold)} stroke="#bf7e69" strokeWidth="1" strokeDasharray="5 5" />
              <rect x="42" y={info.toY(info.threshold)-25} width="137" height="21" rx="4" fill="#fff0e7" />
              <text x="48" y={info.toY(info.threshold)-10} fontSize="10" fill="#955038">Safe threshold {info.threshold.toFixed(1)} {threshold?.unit||''}</text>
            </>}
            <polyline fill="none" stroke="#2a7288" strokeWidth="2.5" points={info.points.map(p=>`${p.x},${p.y}`).join(' ')} strokeLinejoin="round" />
            {info.predictionPoint && <>
              <line x1={info.last.x} y1={info.y0} x2={info.last.x} y2={info.y1} stroke="#7e9ba6" strokeDasharray="3 5" />
              <polyline fill="none" stroke="#e17a00" strokeWidth="2.5" strokeLinecap="round" strokeDasharray="6 5" points={`${info.last.x},${info.last.y} ${info.predictionPoint.x},${info.predictionPoint.y}`} />
              <circle cx={info.last.x} cy={info.last.y} r="3.7" fill="#2b7288" stroke="#fff" strokeWidth="1.6" />
              <circle cx={info.predictionPoint.x} cy={info.predictionPoint.y} r="4" fill="#e17a00" stroke="#fff" strokeWidth="1.5" />
              <rect x={info.last.x-38} y="17" width="78" height="21" rx="5" fill="#e0eff1"/><text x={info.last.x+1} y="31" fontSize="10" textAnchor="middle" fill="#205061" fontWeight="600">Now ({formatWib(info.readings.at(-1)?.recordedAt, {hour:'2-digit',minute:'2-digit'})})</text>
              <rect x={info.predictionPoint.x-74} y={Math.min(222,info.predictionPoint.y+12)} width="69" height="20" rx="4" fill="#fbe7d2" /><text x={info.predictionPoint.x-40} y={Math.min(235,info.predictionPoint.y+26)} fontSize="10" textAnchor="middle" fill="#945109" fontWeight="700">{info.predictionPoint.v.toFixed(1)} {prediction?.unit||''}</text>
            </>}
            {Array.from({length:7}, (_,i)=>{const idx=Math.round(i*(info.readings.length-1)/6); const x=info.x0+(info.x1-info.x0)*i/6;return <text key={i} x={x} y="245" textAnchor={i===0?'start':i===6?'end':'middle'} fontSize="10" fill="#536a75">{formatWib(info.readings[idx]?.recordedAt,range==='7D'?{day:'numeric',month:'short'}:{hour:'2-digit',minute:'2-digit'})}</text>})}
            {info.predictionPoint && <text x="796" y="245" fontSize="10" textAnchor="end" fill="#995000" fontWeight="600">{formatWib(prediction.targetAt,{hour:'2-digit',minute:'2-digit'})}</text>}
          </svg>
        </> : <div className="chart-empty" role="status">{loading ? 'Loading measurement history…' : 'No validated measurements available for this range.'}</div>}
      </div>
      <div className="chart-legend">
        <span><i className="legend-swatch actual" />Measured Data</span>
        <span><i className="legend-swatch forecast" />{forecastLabel}</span>
        <span><i className="legend-swatch threshold" />Safe Threshold</span>
        <span className="legend-tz">Time shown in WIB</span>
      </div>
    </section>
  );
}
