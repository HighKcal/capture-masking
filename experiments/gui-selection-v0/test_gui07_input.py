"""Windows input-only validation and intent ordering with synthetic sources."""

from dataclasses import replace
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from capture_input import CapturedInput
from fresh_controller import FreshController
from fresh_protocol import ProtocolError
from fresh_storage import Storage, StorageError


class InputIntentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / 'source.png'
        Image.new('RGB', (4, 3), (30, 80, 120)).save(self.source)
        self.sessions = self.root / 'sessions'
        self.events = []
        self.launch = Mock(side_effect=AssertionError('OFF must not launch an OCR worker'))
        self.broker = Mock(side_effect=AssertionError('OFF must not prepare a model'))

    def start(self, storage_factory=None):
        controller = FreshController(lambda *event: self.events.append(event),
                                     storage_factory=storage_factory or (lambda: Storage(self.sessions)),
                                     process_factory=self.launch, broker_factory=self.broker,
                                     analysis_mode='resident-ner')
        self.addCleanup(self.stop, controller)
        return controller

    def stop(self, controller):
        controller.shutdown()
        self.assertTrue(controller.finished.wait(5))

    def notice(self, kind, generation, intent):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            for name, gen, payload in self.events[:]:
                if name == kind and gen == generation and isinstance(payload, dict) and payload.get('intent') == intent:
                    return payload['value']
            time.sleep(.01)
        self.fail(f'Missing {kind} for generation {generation}, intent {intent}: {self.events!r}')

    def test_off_file_and_capture_only_publish_the_current_immutable_input(self):
        with patch.object(Storage, 'request', side_effect=AssertionError('OFF must not create a request')) as request:
            controller = self.start()
            self.assertTrue(controller.submit(self.source, 1, analyze=False, intent=10))
            original = self.notice('fresh_input_ready', 1, 10)
            self.assertTrue(self.notice('fresh_idle', 1, 10))
            self.assertEqual(original.kind, 'file')
            self.assertTrue(controller.can_copy_original(original, 1, 10))
            self.assertFalse(controller.can_copy_original(replace(original), 1, 10))
            self.assertEqual(original.rgb().tobytes(), bytes((30, 80, 120)) * 12)
            with self.assertRaises(ValueError):
                original.rgb().setflags(write=True)
            capture = CapturedInput.from_rgb(original.rgb(), '1' * 32, '2' * 64, {'rect': [0, 0, 4, 3]})
            self.assertTrue(controller.submit_capture(capture, 2, analyze=False, intent=11))
            self.assertFalse(controller.can_copy_original(original, 1, 10))
            cropped = self.notice('fresh_input_ready', 2, 11)
            self.assertTrue(self.notice('fresh_idle', 2, 11))
            self.assertTrue(controller.can_copy_original(cropped, 2, 11))
            self.assertEqual(cropped.kind, 'capture')
            self.assertNotEqual(cropped.image_id, original.image_id)
            self.assertEqual(cropped.rgb_sha256, original.rgb_sha256)
            provenance = cropped.input_info()
            provenance['metadata']['rect'][0] = 99
            self.assertEqual(cropped.input_info()['metadata']['rect'], [0, 0, 4, 3])
            self.assertEqual(list(self.sessions.glob('session-*/image-*/request-*')), [])
            self.launch.assert_not_called()
            self.broker.assert_not_called()
            request.assert_not_called()

    def test_off_to_on_while_cleanup_is_pending_preserves_latest_intent(self):
        active, release = threading.Event(), threading.Event()
        requests = []
        self.addCleanup(release.set)

        def analyze(controller, storage, work):
            requests.append(work.intent)
            if work.intent == 1:
                active.set()
                release.wait(5)
                self.assertTrue(controller.cancelled())

        with patch.object(FreshController, '_run', new=analyze):
            controller = self.start()
            self.assertTrue(controller.submit(self.source, 1, intent=1))
            self.assertTrue(active.wait(5))
            first = self.notice('fresh_input_ready', 1, 1)
            try:
                self.assertTrue(controller.set_analysis_enabled(False, 1, intent=2))
                self.assertTrue(controller.set_analysis_enabled(True, 1, intent=3))
                self.assertFalse(controller.can_copy_original(first, 1, 2))
                self.assertEqual(requests, [1])
            finally:
                release.set()
            resumed = self.notice('fresh_input_ready', 1, 3)
            self.assertTrue(self.notice('fresh_idle', 1, 3))
            self.assertEqual(resumed.image_id, first.image_id)
            self.assertEqual(requests, [1, 3])
            self.assertFalse(any(gen == 1 and isinstance(value, dict) and value.get('intent') == 2
                                 for _, gen, value in self.events))
            self.assertTrue(controller.set_analysis_enabled(False, 1, intent=4))
            off = self.notice('fresh_input_ready', 1, 4)
            self.assertTrue(controller.can_copy_original(off, 1, 4))
            self.assertTrue(controller.set_analysis_enabled(True, 1, intent=5, reuse_analysis=True))
            self.assertEqual(self.notice('fresh_input_ready', 1, 5).image_id, first.image_id)
            self.assertTrue(self.notice('fresh_idle', 1, 5))
            self.assertFalse(controller.can_copy_original(off, 1, 4))
            self.assertEqual(requests, [1, 3])

    def test_analysis_failure_allows_explicit_off_but_integrity_failure_blocks_it(self):
        for failure, allowed in [('ner_model_inference_failed', True), ('application_sources_changed', False),
                                 ('PARENT_SNAPSHOT_CHANGED', False), ('cleanup_failed', False)]:
            with self.subTest(failure=failure), patch.object(FreshController, '_run', side_effect=ProtocolError(failure)):
                self.events.clear()
                controller = self.start()
                try:
                    controller.submit(self.source, 1, intent=1)
                    analyzed_input = self.notice('fresh_input_ready', 1, 1)
                    self.assertEqual(self.notice('fresh_error', 1, 1), failure)
                    self.assertEqual(self.notice('fresh_idle', 1, 1), allowed)
                    self.assertFalse(controller.can_copy_original(analyzed_input, 1, 1))
                    self.assertEqual(controller.set_analysis_enabled(False, 1, intent=2), allowed)
                    if allowed:
                        verified = self.notice('fresh_input_ready', 1, 2)
                        self.assertEqual(verified.image_id, analyzed_input.image_id)
                        self.assertTrue(controller.can_copy_original(verified, 1, 2))
                finally:
                    self.stop(controller)

    def test_superseded_analysis_failure_uses_latest_off_intent_only_if_input_is_safe(self):
        for failure, allowed in [('ner_model_inference_failed', True), ('PARENT_SNAPSHOT_CHANGED', False)]:
            with self.subTest(failure=failure):
                self.events.clear()
                active, release = threading.Event(), threading.Event()

                def analyze(controller, _storage, _work):
                    active.set()
                    release.wait(5)
                    raise ProtocolError(failure)

                with patch.object(FreshController, '_run', new=analyze):
                    controller = self.start()
                    try:
                        self.assertTrue(controller.submit(self.source, 1, intent=1))
                        self.assertTrue(active.wait(5))
                        self.assertTrue(controller.set_analysis_enabled(False, 1, intent=2))
                        release.set()
                        self.assertEqual(self.notice('fresh_idle', 1, 2), allowed)
                        if allowed:
                            proof = self.notice('fresh_input_ready', 1, 2)
                            self.assertTrue(controller.can_copy_original(proof, 1, 2))
                        else:
                            self.assertEqual(self.notice('fresh_error', 1, 2), failure)
                            self.assertFalse(controller.set_analysis_enabled(False, 1, intent=3))
                    finally:
                        release.set()
                        self.stop(controller)

    def test_cancel_pending_analysis_keeps_the_current_input_without_off_permit(self):
        capture_started, release_capture = threading.Event(), threading.Event()

        class DelayedStorage(Storage):
            def capture(self, path):
                capture_started.set()
                release_capture.wait(5)
                return super().capture(path)

        controller = self.start(lambda: DelayedStorage(self.sessions))
        controller.submit(self.source, 1, intent=1)
        self.assertTrue(capture_started.wait(5))
        try:
            self.assertTrue(controller.cancel(intent=2))
        finally:
            release_capture.set()
        proof = self.notice('fresh_input_ready', 1, 2)
        self.assertEqual(self.notice('fresh_cancelled', 1, 2), 'cancelled')
        self.assertTrue(self.notice('fresh_idle', 1, 2))
        self.assertFalse(controller.can_copy_original(proof, 1, 2))
        self.launch.assert_not_called()
        self.broker.assert_not_called()

    def test_integrity_error_from_retried_snapshot_blocks_new_generation_off(self):
        active, release = threading.Event(), threading.Event()

        def analyze(_controller, _storage, _work):
            active.set()
            release.wait(5)
            raise ProtocolError('PARENT_SNAPSHOT_CHANGED')

        with patch.object(FreshController, '_run', new=analyze):
            controller = self.start()
            try:
                self.assertTrue(controller.submit(self.source, 1, intent=1))
                self.assertTrue(active.wait(5))
                self.assertTrue(controller.retry(2, intent=2))
                self.assertTrue(controller.set_analysis_enabled(False, 2, intent=3))
                release.set()
                self.assertEqual(self.notice('fresh_error', 2, 3), 'PARENT_SNAPSHOT_CHANGED')
                self.assertFalse(self.notice('fresh_idle', 2, 3))
                self.assertFalse(controller.set_analysis_enabled(False, 2, intent=4))
            finally:
                release.set()

    def test_off_rejects_invalid_input_and_locked_snapshot_tampering(self):
        invalid = self.root / 'invalid.png'
        invalid.write_bytes(b'not an RGB PNG')
        controller = self.start()
        controller.submit(invalid, 1, analyze=False, intent=1)
        self.assertEqual(self.notice('fresh_error', 1, 1), 'unsupported_format')
        self.assertFalse(self.notice('fresh_idle', 1, 1))
        self.assertFalse(controller.set_analysis_enabled(False, 1, intent=2))
        self.assertFalse(any(kind == 'fresh_input_ready' for kind, _, _ in self.events))
        self.stop(controller)
        storage = Storage(self.sessions)
        try:
            snapshot = storage.capture(self.source)
            with self.assertRaisesRegex(StorageError, 'snapshot_changed'):
                storage.validate_input(replace(snapshot))
            object.__setattr__(snapshot, 'rgb_sha256', '0' * 64)
            with self.assertRaisesRegex(StorageError, 'snapshot_changed'):
                storage.validate_input(snapshot)
        finally:
            storage.close()


if __name__ == '__main__':
    unittest.main()
