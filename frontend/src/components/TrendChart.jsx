import React, { useMemo, useState, useEffect } from 'react';
import IconButton from './IconButton';
import { formatWib, formatThreshold } from '../api';

const LABELS = { DO: 'Dissolved Oxygen', TEMPERATURE: 'Temperature', PH: 'pH', SALINITY: 'Salinity' };
const SHORT = { DO: 'DO', TEMPERATURE: 'Temperature', PH: 'pH', SALINITY: 'Salinity' };
const PARAMS = ['DO', 'TEMPERATURE', 'PH', 'SALINITY'];
const WINDOWS = [{ value: '6H', label: 'Last 6H' }, { value: '24H', label: '24H' }, { value: '7D', label: '7D' }];

function curvePath(points) {
  if (!points.length) return '';
  const slopes = points.slice(1).map((p, i) => {
    const dx = p.x - points[i].x;
    return dx > 0 ? (p.y - points[i].y) / dx : null;
  });
  const tangents = points.map((_, i) => {
    const before = slopes[i - 1], after = slopes[i];
    if (i === 0) return after ?? 0;
    if (i === points.length - 1) return before ?? 0;
    if (before == null || after == null || before * after <= 0) return 0;
    return 2 / (1 / before + 1 / after);
  });
  let path = `M${points[0].x},${points[0].y}`;
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1], b = points[i];
    const dx = b.x - a.x, slope = slopes[i - 1];
    if (dx <= 0 || slope === 0 || points.length < 3) {
      path += ` L${b.x},${b.y}`;
      continue;
    }
    let m0 = tangents[i - 1], m1 = tangents[i];
    const length = Math.hypot(m0 / slope, m1 / slope);
    if (length > 3) {
      m0 *= 3 / length;
      m1 *= 3 / length;
    }
    path += ` C${a.x + dx / 3},${a.y + m0 * dx / 3} ${b.x - dx / 3},${b.y - m1 * dx / 3} ${b.x},${b.y}`;
  }
  return path;
}

function chartInfo(history, forecast, threshold, demo = false, window) {
  const readings = (history || []).filter(x => x.validationStatus === 'valid' && Number.isFinite(x.value) && !Number.isNaN(new Date(x.recordedAt).getTime())).sort((a,b) => new Date(a.recordedAt) - new Date(b.recordedAt));
  if (!readings.length) return null;
  const vals = readings.map(x => x.value);
  const forecastUsable = forecast?.predictionStatus === 'valid' && Number.isFinite(forecast.predictedValue) && (demo || (forecast?.targetAt && new Date(forecast.targetAt).getTime() > Date.now()));
  const start = demo ? Date.parse(readings[0].recordedAt) : Date.parse(window?.from || readings[0].recordedAt);
  const end = demo ? Date.parse(readings.at(-1).recordedAt) : Date.parse(window?.to || new Date().toISOString());
  const target = Date.parse(forecast?.targetAt);
  const predicted = forecastUsable && target > end && target > Date.parse(readings.at(-1).recordedAt) ? forecast.predictedValue : null;
  const bounds = [ ...vals, ...(predicted == null ? [] : [predicted]), threshold?.minValue, threshold?.maxValue ].filter(Number.isFinite);
  const low = Math.min(...bounds), high = Math.max(...bounds);
  const span = Math.max(high - low, 0.4);
  const magnitude = 10 ** Math.floor(Math.log10(span / 4));
  const step = [1, 2, 2.5, 5, 10].map(n => n * magnitude).find(n => n >= span / 4) || 10 * magnitude;
  const min = Math.floor(low / step) * step;
  const max = Math.max(min + 4 * step, Math.ceil(high / step) * step);
  const ticks = Array.from({ length: Math.round((max - min) / step) + 1 }, (_, i) => max - i * step);
  const x0 = 35, right = 833;
  const axisEnd = predicted == null ? end : target;
  const toX = t => x0 + (Math.max(start, Math.min(axisEnd, t)) - start) / Math.max(1, axisEnd - start) * (right - x0);
  const x1 = toX(end);
  const y0 = 14, y1 = 223;
  const toY = v => y1 - ((v - min) / (max - min)) * (y1 - y0);
  const points = readings.map((x,i) => ({ x: toX(Date.parse(x.recordedAt)), y: toY(x.value), v:x.value, t:x.recordedAt, sourceType:x.sourceType }));
  const last = points.at(-1);
  const predictionPoint = predicted == null ? null : { x: toX(target), y: toY(predicted), v: predicted, t:forecast.targetAt };
  const segments = [[]];
  for (const point of points) {
    const previous = segments.at(-1).at(-1);
    if (import.meta.env.VITE_HOSTED_DEMO === 'true' && !demo && previous?.sourceType === 'simulation' && point.sourceType === 'simulation' && Date.parse(point.t) - Date.parse(previous.t) > 330000) segments.push([]);
    segments.at(-1).push(point);
  }
  const curve = segments.map(curvePath).join(' ');
  const area = segments.map(segment => `${curvePath(segment)} L${segment.at(-1).x},${y1} L${segment[0].x},${y1} Z`).join(' ');
  return { readings, points, last, predictionPoint, curve, area, isolated: segments.filter(segment => segment.length === 1).map(segment => segment[0]), min, max, ticks, right, toY, x0, x1, y0, y1, threshold: threshold?.minValue, upperThreshold: threshold?.maxValue, start, end, toX };
}

export default function TrendChart({ demo = false, parameter, onParameter, range, onRange, history, prediction, threshold, loading, error, window, onRetry }) {
  const info = useMemo(() => chartInfo(history, prediction, threshold, demo, window), [history, prediction, threshold, demo, window]);
  const [inspection, setInspection] = useState(null);
  useEffect(() => setInspection(null), [parameter, range]);
  const selectable = info ? [...info.points, ...(info.predictionPoint ? [{...info.predictionPoint, forecast:true}] : [])] : [];
  const inspected = inspection == null ? null : selectable.find(p => p.t === inspection.t && p.v === inspection.v && Boolean(p.forecast) === Boolean(inspection.forecast));
  function inspectPointer(event) {
    const svg = event.currentTarget;
    const matrix = svg.getScreenCTM();
    if (!matrix || !selectable.length) return;
    const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY;
    const local = point.matrixTransform(matrix.inverse());
    if (local.x < info.x0 || local.x > info.right || local.y < info.y0 || local.y > info.y1) { setInspection(null); return; }
    const x = local.x;
    const nearest = selectable.reduce((best, p) => {
      const distance = Math.abs(p.x - x), bestDistance = Math.abs(best.x - x);
      return distance < bestDistance || (distance === bestDistance && Math.abs(p.y - local.y) < Math.abs(best.y - local.y)) ? p : best;
    });
    setInspection({ t: nearest.t, v: nearest.v, forecast: nearest.forecast });
  }
  function inspectKey(event) {
    if (event.key==='Escape') { setInspection(null); return; }
    if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key) || !selectable.length) return;
    event.preventDefault();
    const index = inspected ? selectable.indexOf(inspected) : selectable.length-1;
    const next = event.key==='Home'?0:event.key==='End'?selectable.length-1:Math.max(0,Math.min(selectable.length-1,index+(event.key==='ArrowLeft'?-1:1)));
    setInspection({ t: selectable[next].t, v: selectable[next].v, forecast: selectable[next].forecast });
  }
  const forecastLabel = prediction?.modelVersion ? `AI Forecast (${prediction.modelVersion})` : 'AI Forecast';
  return (
    <section className="panel trend-panel" id="trend-analysis" aria-label="Water quality trends">
      <div className="trend-heading"><div><h2>Water quality trends</h2><p>Recorded history and available forecast</p></div></div>
      <div className="chart-toolbar">
        <div className="parameter-tabs" role="group" aria-label="Select water parameter">
          {PARAMS.map(p => <button key={p} type="button" className={parameter===p?'selected':''} aria-pressed={parameter===p} onClick={()=>onParameter(p)}>{LABELS[p]}</button>)}
        </div>
        <div className="range-tabs" role="group" aria-label="Choose time range">
          {WINDOWS.map(item => <button key={item.value} type="button" className={range===item.value?'selected':''} aria-pressed={range===item.value} onClick={()=>onRange(item.value)}>{item.label}</button>)}
        </div>
      </div>
      <div className="chart-space">
        {error ? <div className="chart-empty" role="status">History unavailable. <IconButton label="Retry loading chart" onClick={onRetry}/></div> : info ? <>
          <div className="chart-param-caption">{SHORT[parameter]} {history?.[0]?.unit ? `(${history[0].unit})` : ''}</div>
          <svg className="trend-svg" viewBox="0 0 839 257" role="img" tabIndex={0} aria-label={`${LABELS[parameter]} history. Hover or drag to inspect readings; use arrow keys when focused.`} preserveAspectRatio="none" onPointerMove={inspectPointer} onPointerDown={event=>{event.preventDefault();if(event.pointerType!=='mouse')event.currentTarget.setPointerCapture(event.pointerId);inspectPointer(event);}} onPointerUp={event=>{if(event.currentTarget.hasPointerCapture(event.pointerId))event.currentTarget.releasePointerCapture(event.pointerId);setInspection(null);}} onPointerLeave={()=>setInspection(null)} onPointerCancel={()=>setInspection(null)} onKeyDown={inspectKey} onBlur={()=>setInspection(null)}>
            <defs>
              <linearGradient id="observed-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#dcecef" stopOpacity=".55"/><stop offset="1" stopColor="#dcecef" stopOpacity=".35"/></linearGradient>
            </defs>
            {info.ticks.map((v,i)=>{let y=info.toY(v);return <g key={i}><line x1="35" x2={info.right} y1={y} y2={y} stroke="#dfe9eb" strokeWidth="1"/><text x="5" y={y+4} fontSize="11" fill="#526a73">{v.toFixed(1)}</text></g>})}
            <path d={info.area} fill="url(#observed-fill)"/>
            {info.isolated.map(point => <circle key={point.t} cx={point.x} cy={point.y} r="2.5" fill="#2b7288"/>)}
            {info.predictionPoint && <rect x={info.last.x} y={info.y0} width={info.right-info.last.x} height={info.y1-info.y0} fill="#e8f2f3"/>}
            {Number.isFinite(info.threshold) && <>
              <rect x="35" y={info.toY(info.threshold)} width={info.right-info.x0} height={Math.max(0,info.y1-info.toY(info.threshold))} fill="#fbe9e0" opacity=".62" />
              <line x1="35" x2={info.right} y1={info.toY(info.threshold)} y2={info.toY(info.threshold)} stroke="#bf7e69" strokeWidth="1" strokeDasharray="5 5" />
              <rect x="42" y={info.toY(info.threshold)-25} width="137" height="21" rx="4" fill="#fff0e7" />
              <text x="48" y={info.toY(info.threshold)-10} fontSize="10" fill="#955038">Safe threshold {formatThreshold(info.threshold)} {threshold?.unit||''}</text>
            </>}
            {Number.isFinite(info.upperThreshold) && <>
              <rect x="35" y={info.y0} width={info.right-info.x0} height={Math.max(0,info.toY(info.upperThreshold)-info.y0)} fill="#fbe9e0" opacity=".62"/>
              <line x1="35" x2={info.right} y1={info.toY(info.upperThreshold)} y2={info.toY(info.upperThreshold)} stroke="#bf7e69" strokeDasharray="5 5"/>
              <text x="48" y={Math.max(12,info.toY(info.upperThreshold)-5)} fontSize="10" fill="#955038">Upper limit {formatThreshold(info.upperThreshold)} {threshold?.unit||''}</text>
            </>}
            <path fill="none" stroke="#2a7288" strokeWidth="2.5" strokeLinecap="round" d={info.curve} strokeLinejoin="round" />
            {!info.predictionPoint && <circle cx={info.last.x} cy={info.last.y} r="4" fill="#2b7288" stroke="#fff" strokeWidth="1.6" />}
            {info.predictionPoint && <>
              <line x1={info.last.x} y1={info.y0} x2={info.last.x} y2={info.y1} stroke="#7e9ba6" strokeDasharray="3 5" />
              <polyline fill="none" stroke="#e17a00" strokeWidth="2.5" strokeLinecap="round" strokeDasharray="6 5" points={`${info.last.x},${info.last.y} ${info.predictionPoint.x},${info.predictionPoint.y}`} />
              <circle cx={info.last.x} cy={info.last.y} r="3.7" fill="#2b7288" stroke="#fff" strokeWidth="1.6" />
              <circle cx={info.predictionPoint.x} cy={info.predictionPoint.y} r="4" fill="#e17a00" stroke="#fff" strokeWidth="1.5" />
              <rect x={Math.max(info.x0,Math.min(info.right-78,info.last.x-39))} y="17" width="78" height="21" rx="5" fill="#e0eff1"/><text x={Math.max(info.x0+39,Math.min(info.right-39,info.last.x))} y="31" fontSize="10" textAnchor="middle" fill="#205061" fontWeight="600">{demo ? "Now" : "Last"} ({formatWib(info.readings.at(-1)?.recordedAt, {hour:'2-digit',minute:'2-digit'})})</text>
              <rect x={info.predictionPoint.x-74} y={Math.min(222,info.predictionPoint.y+12)} width="69" height="20" rx="4" fill="#fbe7d2" /><text x={info.predictionPoint.x-40} y={Math.min(235,info.predictionPoint.y+26)} fontSize="10" textAnchor="middle" fill="#945109" fontWeight="700">{info.predictionPoint.v.toFixed(1)} {prediction?.unit||''}</text>
            </>}
            {Array.from({length:7}, (_,i)=>{const t=info.start+(info.end-info.start)*i/6; const x=info.toX(t);if(info.predictionPoint && info.right-x<42)return null;return <text key={i} x={x} y="245" textAnchor={i===0?'start':i===6?'end':'middle'} fontSize="10" fill="#536a75">{formatWib(t,range==='7D'?{day:'numeric',month:'short'}:{hour:'2-digit',minute:'2-digit'})}</text>})}
            {info.predictionPoint && <text x={info.right} y="245" fontSize="10" textAnchor="end" fill="#995000" fontWeight="600">{formatWib(prediction.targetAt,{hour:'2-digit',minute:'2-digit'})}</text>}
            {inspected && <g pointerEvents="none">
              <line x1={inspected.x} x2={inspected.x} y1={info.y0} y2={info.y1} stroke="#506670" strokeWidth="1" strokeDasharray="4 4"/>
              <circle cx={inspected.x} cy={inspected.y} r="9" fill={inspected.forecast?'#e17a00':'#2c6e7f'} opacity=".18"/>
              <circle cx={inspected.x} cy={inspected.y} r="5" fill={inspected.forecast?'#e17a00':'#2c6e7f'} stroke="#fff" strokeWidth="2"/>
              <g transform={`translate(${Math.max(35,Math.min(info.right-200,inspected.x-100))} ${inspected.y>=info.y0+64?inspected.y-60:inspected.y+13})`}>
                <rect width="200" height="46" rx="6" fill="#163e49"/>
                <text x="100" y="17" textAnchor="middle" fill="#dcecef" fontSize="11">{formatWib(inspected.t)} WIB</text>
                <text x="100" y="34" textAnchor="middle" fill="#fff" fontSize="12" fontWeight="600">{inspected.forecast?'Forecast':inspected.sourceType==='simulation'?'Synthetic':inspected.sourceType==='iot'?'Sensor':inspected.sourceType==='manual'?'Manual':'Recorded'} · {inspected.v.toFixed(1)} {inspected.forecast?prediction?.unit:history?.[0]?.unit}</text>
              </g>
            </g>}
          </svg>

        </> : <div className="chart-empty" role="status">{loading ? 'Loading measurement history…' : 'No validated measurements available for this range.'}</div>}
      </div>
      <div className="chart-legend">
        <span title={!demo && history?.length===100 ? "Showing up to 100 readings from the API" : undefined}><i className="legend-swatch actual" />Recorded Data</span>
        <span><i className="legend-swatch forecast" />{forecastLabel}</span>
        <span><i className="legend-swatch threshold" />Configured Threshold</span>
        <span className="legend-tz">Time shown in WIB</span>
      </div>
    </section>
  );
}
