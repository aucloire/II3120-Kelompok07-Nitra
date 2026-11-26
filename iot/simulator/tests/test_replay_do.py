import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager

import httpx

from iot.simulator.replay_do import (
    DATASET, KEY_VARIABLE, POND_ID, SOURCE_ID, build_payload, load_dataset, replay,
)
from iot.simulator.send_readings import IngestError


@contextmanager
def replay_key():
    previous = os.environ.get(KEY_VARIABLE)
    os.environ[KEY_VARIABLE] = 'test-synthetic-key-001'
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(KEY_VARIABLE, None)
        else:
            os.environ[KEY_VARIABLE] = previous


class DOReplayTests(unittest.TestCase):
    def test_dataset_and_scenario(self):
        values = load_dataset()
        self.assertEqual(len(values), 37)
        self.assertGreater(values[0], 4)
        self.assertLess(min(values), 4)
        self.assertGreater(values[-1], 4)

    def test_invalid_cadence_and_value(self):
        for replacement in ('301,6.35', '300,NaN', '300,40.1', '300,6.1234'):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'invalid.csv'
                path.write_text(DATASET.read_text().replace('300,6.35', replacement), encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_dataset(path)

    def test_only_do_and_simulation_identity(self):
        body = build_payload(4.25, datetime(2026, 11, 26, tzinfo=timezone.utc))
        self.assertEqual(body['sourceType'], 'simulation')
        self.assertEqual(body['sourceIdentifier'], SOURCE_ID)
        self.assertNotIn('deviceId', body)
        self.assertEqual(body['measurements'], [{'parameterCode': 'DO', 'value': 4.25, 'unit': 'mg/L'}])
        with self.assertRaises(ValueError):
            build_payload(4.25, datetime(2026, 11, 26))

    def test_preview_no_http(self):
        def no_client(**kwargs):
            self.fail('Preview attempted to create HTTP client')
        self.assertEqual(replay(client_factory=no_client), 0)

    def test_remote_target_rejected(self):
        with self.assertRaises(ValueError):
            replay(base_url='https://example.com')

    def test_full_replay_and_cadence(self):
        sent, sleeps = [], []
        def handler(request):
            self.assertEqual(request.url.path, f'/api/v1/ponds/{POND_ID}/readings')
            self.assertEqual(request.headers['X-Device-Key'], 'test-synthetic-key-001')
            sent.append(json.loads(request.content))
            return httpx.Response(201, json={
                'readingId': str(len(sent)), 'validationStatus': 'valid',
                'receivedAt': '2026-11-26T00:00:00Z',
            })
        with replay_key():
            self.assertEqual(replay(send=True, interval_seconds=5, sleep=sleeps.append,
                                    client_factory=lambda **kw: httpx.Client(transport=httpx.MockTransport(handler), **kw)), 0)
        self.assertEqual(len(sent), 37)
        self.assertEqual(sleeps, [5] * 36)
        self.assertEqual([r['measurements'][0]['value'] for r in sent], load_dataset())
        self.assertTrue(all(r['sourceType'] == 'simulation' and len(r['measurements']) == 1 for r in sent))

    def test_uncertain_delivery_not_retried(self):
        calls = []
        def handler(request):
            calls.append(request)
            raise httpx.ReadTimeout('uncertain', request=request)
        with replay_key():
            with self.assertRaises(IngestError):
                replay(send=True, sleep=lambda _: None,
                       client_factory=lambda **kw: httpx.Client(transport=httpx.MockTransport(handler), **kw))
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
