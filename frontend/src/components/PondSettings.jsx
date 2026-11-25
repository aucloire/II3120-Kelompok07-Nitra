import React, { useEffect, useState } from 'react';
import Dropdown from './Dropdown';
import IconButton from './IconButton';
import Modal, { ActionButton, useDismissGuard } from './Modal';
import FeedingPicker, { parseFeeding, wibInput } from './FeedingPicker';
import { nitraApi } from '../api';

const PARAMETERS = [
  { code: 'DO', label: 'Dissolved oxygen', unit: 'mg/L', min: 0, max: 40 },
  { code: 'TEMPERATURE', label: 'Temperature', unit: '°C', min: -5, max: 60 },
  { code: 'PH', label: 'Water pH', unit: null, min: 0, max: 14 },
  { code: 'SALINITY', label: 'Salinity', unit: 'ppt', min: 0, max: 70 },
];

const STAGES = ['Preparation', 'Nursery', 'Grow-out', 'Pre-harvest', 'Post-harvest'];

function cultivationDay(date) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return null;
  const today = wibInput(Date.now()).slice(0, 10);
  const parsed = new Date(`${date}T00:00:00Z`);
  if (!Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date || date > today) return null;
  return Math.round((Date.parse(today) - parsed.getTime()) / 86400000) + 1;
}

const inputValue = value => value == null ? '' : String(value);
function numberValue(value, precision = 3) {
  if (value === '') return null;
  if (!new RegExp(`^-?(?:\\d+(?:\\.\\d{1,${precision}})?|\\.\\d{1,${precision}})$`).test(value)) throw new Error(`Enter a number with at most ${precision} decimal places.`);
  return Number(value);
}

function createDraft(thresholds, context) {
  return {
    thresholds: Object.fromEntries(PARAMETERS.map(({ code }) => {
      const item = thresholds.find(row => row.parameterCode === code);
      return [code, { minValue: inputValue(item?.minValue), maxValue: inputValue(item?.maxValue) }];
    })),
    context: {
      cultureStage: inputValue(context?.cultureStage),
      stockingDate: inputValue(context?.stockingDate),
      feedingFrequencyPerDay: inputValue(context?.feedingFrequencyPerDay),
      estimatedBiomassKg: inputValue(context?.estimatedBiomassKg),
      lastFeedingAt: wibInput(context?.lastFeedingAt),
    },
  };
}

function getChanges(draft, baseline) {
  const thresholds = PARAMETERS.flatMap(({ code, label, min, max }) => {
    const next = draft.thresholds[code];
    const previous = baseline.thresholds[code];
    const minValue = numberValue(next.minValue);
    const maxValue = numberValue(next.maxValue);
    if (minValue === numberValue(previous.minValue) && maxValue === numberValue(previous.maxValue)) return [];
    if (minValue === null && maxValue === null) throw new Error(`${label}: enter at least one limit.`);
    if ([minValue, maxValue].some(value => value !== null && (!Number.isFinite(value) || value < min || value > max))) {
      throw new Error(`${label}: limits must be between ${min} and ${max}.`);
    }
    if (minValue !== null && maxValue !== null && minValue > maxValue) throw new Error(`${label}: minimum must not exceed maximum.`);
    return [{
      parameterCode: code,
      ...(minValue !== numberValue(previous.minValue) ? { minValue } : {}),
      ...(maxValue !== numberValue(previous.maxValue) ? { maxValue } : {}),
    }];
  });
  const context = {};
  const stage = draft.context.cultureStage.trim();
  if (stage !== baseline.context.cultureStage.trim()) context.cultureStage = stage || null;
  if (draft.context.stockingDate !== baseline.context.stockingDate) {
    if (draft.context.stockingDate && cultivationDay(draft.context.stockingDate) === null) throw new Error('Enter a valid stocking date that is not in the future.');
    context.stockingDate = draft.context.stockingDate || null;
  }
  if (draft.context.feedingFrequencyPerDay !== baseline.context.feedingFrequencyPerDay) {
    const value = draft.context.feedingFrequencyPerDay;
    if (value !== '' && (!/^\d{1,2}$/.test(value) || Number(value) > 24)) throw new Error('Feeding frequency must be a whole number from 0 to 24.');
    context.feedingFrequencyPerDay = value === '' ? null : Number(value);
  }
  const biomass = numberValue(draft.context.estimatedBiomassKg, 2);
  if (biomass !== numberValue(baseline.context.estimatedBiomassKg, 2)) {
    if (biomass !== null && (!Number.isFinite(biomass) || biomass < 0 || biomass > 99999999.99)) throw new Error('Enter a valid non-negative biomass.');
    context.estimatedBiomassKg = biomass;
  }
  if (draft.context.lastFeedingAt !== baseline.context.lastFeedingAt) {
    context.lastFeedingAt = parseFeeding(draft.context.lastFeedingAt);
  }
  return { thresholds, context };
}

export default function PondSettings({ pondId, role, demo, data, onClose, onSaved }) {
  const [baseline, setBaseline] = useState(() => demo ? createDraft(data.thresholds, data.context) : null);
  const [draft, setDraft] = useState(baseline);
  const [loading, setLoading] = useState(!demo);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const editable = role === 'manager';

  useEffect(() => {
    if (demo) return;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    Promise.all([nitraApi.thresholds(pondId, controller.signal), nitraApi.context(pondId, controller.signal)])
      .then(([thresholds, context]) => {
        if (controller.signal.aborted) return;
        const values = createDraft(thresholds.thresholds, context);
        setBaseline(values);
        setDraft(values);
      })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [pondId, demo, retry]);

  const changeBound = (code, field, value) => setDraft(previous => ({
    ...previous, thresholds: { ...previous.thresholds, [code]: { ...previous.thresholds[code], [field]: value } },
  }));
  const changeContext = (field, value) => setDraft(previous => ({ ...previous, context: { ...previous.context, [field]: value } }));
  const day = cultivationDay(draft?.context.stockingDate || '');
  const dirty = draft && JSON.stringify(draft) !== JSON.stringify(baseline);
  const guard = useDismissGuard(onClose, editable && dirty, saving);
  const close = () => guard.request();

  async function save(event) {
    event.preventDefault();
    if (!editable || saving || !draft || !baseline) return;
    setError('');
    let changes;
    try { changes = getChanges(draft, baseline); }
    catch (err) { setError(err.message); return; }
    setSaving(true);
    let thresholdsSaved = false;
    try {
      if (changes.thresholds.length) {
        const result = demo ? { thresholds: changes.thresholds.map(item => ({
          parameterCode: item.parameterCode,
          minValue: numberValue(draft.thresholds[item.parameterCode].minValue),
          maxValue: numberValue(draft.thresholds[item.parameterCode].maxValue),
          unit: PARAMETERS.find(parameter => parameter.code === item.parameterCode).unit,
        })) } : await nitraApi.updateThresholds(pondId, changes.thresholds);
        const saved = Object.fromEntries(result.thresholds.map(item => [item.parameterCode, { minValue: inputValue(item.minValue), maxValue: inputValue(item.maxValue) }]));
        const merge = previous => ({ ...previous, thresholds: { ...previous.thresholds, ...saved } });
        setBaseline(merge);
        setDraft(merge);
        thresholdsSaved = true;
        onSaved({ thresholds: result.thresholds });
      }
      if (Object.keys(changes.context).length) {
        const context = demo ? { ...data.context, ...changes.context, updatedAt: new Date().toISOString() } : await nitraApi.updateContext(pondId, changes.context);
        if (demo) context.cultivationDay = cultivationDay(context.stockingDate || '');
        setBaseline(previous => ({ ...previous, context: draft.context }));
        onSaved({ context });
      }
      onClose();
    } catch (err) {
      setError(`${thresholdsSaved ? 'Thresholds saved. Cultivation context could not be saved: ' : 'Could not save changes: '}${err.message}`);
    } finally { setSaving(false); }
  }

  const footer = editable && draft ? <>
    <ActionButton className="btn-secondary" disabled={saving} onClick={close}>Cancel</ActionButton>
    <button className="btn btn-primary" type="submit" form="pond-settings-form" disabled={saving || loading || !dirty}>{saving ? 'Saving…' : 'Save changes'}</button>
  </> : <ActionButton className="btn-primary" onClick={close}>Done</ActionButton>;

  return <Modal title={`${editable ? 'Edit' : 'View'} thresholds & context`} detail={`Configured limits and cultivation details for Pond ${pondId}.`} onClose={close} confirmation={guard.confirmation} footer={footer} className="settings-modal">
    {loading && <p role="status">Loading pond settings…</p>}
    {!loading && !draft && <IconButton label="Retry loading settings" onClick={() => setRetry(value => value + 1)}/>}
    {draft && <form id="pond-settings-form" className="settings-form" onSubmit={save}>
      <div className="settings-grid">
        {PARAMETERS.map(({ code, label, unit }) => <fieldset className="settings-threshold" key={code}>
          <legend>{label}{unit ? ` (${unit})` : ''}</legend>
          <div className="settings-bounds">
            {['minValue', 'maxValue'].map(field => <label className="field" key={field}>
              <span>{field === 'minValue' ? 'Min' : 'Max'}</span>
              <input type="text" inputMode="decimal" aria-label={`${label} ${field === 'minValue' ? 'minimum' : 'maximum'}`} placeholder="—" value={draft.thresholds[code][field]} disabled={!editable || saving} onChange={event => changeBound(code, field, event.target.value)}/>
            </label>)}
          </div>
        </fieldset>)}
      </div>
      <div className="settings-grid settings-context">
        <FeedingPicker dateOnly value={draft.context.stockingDate} disabled={!editable || saving} onChange={value => changeContext('stockingDate', value)}/>
        <div className="field"><span>Cultivation day</span><output className="readonly-value settings-doc">{day == null ? '—' : `Day ${day}`}</output></div>
        <Dropdown label="Cultivation stage" value={draft.context.cultureStage} disabled={!editable || saving} onChange={value => changeContext('cultureStage', value)} options={[{value: '', label: 'Not set'}, ...(draft.context.cultureStage && !STAGES.includes(draft.context.cultureStage) ? [{value: draft.context.cultureStage, label: `${draft.context.cultureStage} (existing)`}] : []), ...STAGES.map(stage => ({value: stage, label: stage}))]}/>
        <label className="field"><span>Biomass (kg)</span><input type="text" inputMode="decimal" value={draft.context.estimatedBiomassKg} placeholder="—" disabled={!editable || saving} onChange={event => changeContext('estimatedBiomassKg', event.target.value)}/></label>
        <label className="field"><span>Feeding frequency (per day)</span><input type="text" inputMode="numeric" maxLength={2} value={draft.context.feedingFrequencyPerDay} placeholder="—" disabled={!editable || saving} onChange={event => changeContext('feedingFrequencyPerDay', event.target.value)}/></label>
        <FeedingPicker value={draft.context.lastFeedingAt} disabled={!editable || saving} onChange={value => changeContext('lastFeedingAt', value)}/>
      </div>
      {editable && <p className="modal-note">Leave an unused limit blank. Each parameter needs at least one limit.</p>}
      {!editable && <p className="modal-note">Only managers can edit these settings.</p>}
      {demo && <p className="modal-note">Demo changes apply to this session only.</p>}
    </form>}
    {error && <p role="alert" className="form-error">{error}</p>}
  </Modal>;
}
