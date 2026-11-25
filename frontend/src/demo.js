/** Figma review fixture only. Enable with VITE_DEMO_MODE=true; NEVER label as live sensor data. */
const at = (day, hour, minute) => `2026-11-${String(day).padStart(2, '0')}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00+07:00`;
const now = at(13, 17, 41);
const parameters = [
  ['DO', 4.8, 'mg/L', 'normal', 3.6, 'warning'],
  ['TEMPERATURE', 29.4, '°C', 'normal', 29.6, 'normal'],
  ['PH', 7.8, null, 'normal', 7.9, 'normal'],
  ['SALINITY', 18.4, 'ppt', 'normal', 18.5, 'normal'],
];
const doSamples = [6.1, 6.2, 6.05, 6.0, 6.15, 5.95, 6.0, 5.8, 5.85, 5.75, 5.55, 5.6, 5.4, 5.25, 5.28, 5.05, 4.95, 4.9, 4.8];
const wave = { TEMPERATURE: [29.2,29.3,29.2,29.3,29.4,29.3,29.4,29.4,29.3,29.4,29.5,29.4], PH: [7.6,7.6,7.7,7.8,7.8,7.7,7.8,7.9,7.8], SALINITY: [18.1,18.2,18.1,18.2,18.3,18.4,18.3,18.4] };

export const demoPonds = [{ pondId: 'P001', pondName: 'Main Shrimp Pond', commodity: 'Shrimp' }];

export function makeDemoData(pondId = 'P001', parameterCode = 'DO', range = '6H') {
  const [first] = demoPonds;
  const values = parameterCode === 'DO' ? doSamples : (wave[parameterCode] || []);
  return {
    pond: { ...first, pondId },
    readings: parameters.map(([code, value, unit, status]) => ({ parameterCode: code, value, unit, recordedAt: now, sourceType: 'simulation', validationStatus: 'valid', freshnessStatus: 'fresh', parameterStatus: status })),
    predictions: parameters.map(([code, , unit, , value, status]) => ({ parameterCode: code, predictedValue: value, unit, generatedAt: now, targetAt: at(13, 18, 41), horizonMinutes: 60, modelVersion: 'Random Forest (Figma sample)', predictionStatus: 'valid', riskStatus: status })),
    thresholds: [
      { parameterCode: 'DO', minValue: 4.0, maxValue: null, unit: 'mg/L' },
      { parameterCode: 'TEMPERATURE', minValue: 26, maxValue: 32, unit: '°C' },
      { parameterCode: 'PH', minValue: 7, maxValue: 8.5, unit: null },
      { parameterCode: 'SALINITY', minValue: 15, maxValue: 25, unit: 'ppt' },
    ],
    history: values.map((value, index) => ({
      readingId: `DEMO-${index}`, parameterCode, value, unit: parameters.find(x => x[0] === parameterCode)?.[2] ?? null,
      recordedAt: new Date(new Date(now).getTime() - (values.length - 1 - index) * ((range === '7D' ? 7 * 24 : range === '24H' ? 24 : 6) * 60 * 60 * 1000 / Math.max(1, values.length - 1))).toISOString(),
      sourceType: 'simulation', validationStatus: 'valid',
    })),
    alerts: [{ alertId: 'DEMO-ALERT', alertType: 'predictive', parameterCode: 'DO', severity: 'warning', triggeredAt: now, targetAt: at(13,18,41), status: 'active' }],
    recommendations: [{ recommendationId: 'DEMO-REC', status: 'available', actionType: 'evaluate_aeration', reason: 'Forecast DO 3.6 mg/L within 60 minutes', description: 'Re-check DO and prepare aeration', relatedAlertIds: ['DEMO-ALERT'] }],
    context: { pondId, cultureStage: 'Grow-out', stockingDate: new Date(Date.now() + 7 * 3600000 - 41 * 86400000).toISOString().slice(0, 10), cultivationDay: 42, feedingFrequencyPerDay: 3, estimatedBiomassKg: 850, lastFeedingAt: now, commodity: 'Shrimp', aeratorStatus: 'off', aeratorStatusSource: 'manual_report' },
    devices: [{ deviceId: 'ESP32', connectionStatus: 'unknown', isActive: true, lastSeenAt: now, dataFreshnessStatus: 'fresh', statusBasis: 'iot_reading_activity' }],
    aerator: { aeratorId: 'AER-001', connectionStatus: 'connected', reportedState: 'off', lastReportedAt: at(13,21,27), confirmationLevel: 'controller_reported', physicalStateVerified: false },
    actions: [
      {actionId:'ACT-002',createdAt:at(13,21,27),decisionType:'approve_aeration',actionType:'aeration',status:'pending',evaluationStatus:'pending',notes:'Forecast alert',alertId:'DEMO-ALERT'},
      {actionId:'ACT-001',createdAt:at(13,17,55),decisionType:'field_check',actionType:'recheck',status:'completed',evaluationStatus:'unavailable',notes:'DO confirmed at 4.7 mg/L',alertId:'DEMO-ALERT'},
      {actionId:'ACT-000',createdAt:at(12,22,14),decisionType:'approve_aeration',actionType:'aeration',status:'completed',evaluationStatus:'improved',evaluationBeforeValue:3.8,evaluationAfterValue:4.6,alertId:'DEMO-OLD'},
    ],
  };
}
