"""Test luồng camera/đăng ký/nhận diện bằng camera giả lập (tự bỏ qua nếu thiếu ảnh mẫu)."""

from __future__ import annotations

import time
import unittest
from unittest.mock import patch

from tests._qt import ensure_app

from PySide6.QtCore import QEventLoop, QTimer

from app.camera_worker import CameraWorker, LiveCameraWorker
from app.database import Person
from app.face_engine import FaceEngine
from tests._helpers import load_images


class FakeCapture:
    def __init__(self, frames, read_delay: float = 0.0):
        self.frames = frames
        self.index = 0
        self.released = False
        self.read_delay = read_delay

    def isOpened(self) -> bool:  # noqa: N802
        return True

    def read(self):
        if self.read_delay:
            time.sleep(self.read_delay)
        frame = self.frames[self.index % len(self.frames)]
        self.index += 1
        return True, frame.copy()

    def release(self) -> None:
        self.released = True


class CameraWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ensure_app()
        cls.images = load_images()
        if cls.images is None:
            raise unittest.SkipTest("Thiếu ảnh mẫu lena.jpg/messi.jpg (tests/fixtures hoặc FACEGATE_TEST_FIXTURES)")

    def _run(self, worker: CameraWorker, capture, timeout: float = 12.0, after_ms: int | None = None, action=None):
        out = {
            "registered": [],
            "recognized": [],
            "failed": [],
            "statuses": [],
            "frames": 0,
            "stopped": 0,
        }
        worker._open_capture = lambda index: capture  # noqa: SLF001 - cố tình giả lập camera
        worker.registered.connect(lambda emb: out["registered"].append(emb))
        worker.recognized.connect(lambda person, score, reason: out["recognized"].append((person, score, reason)))
        worker.failed.connect(lambda message: out["failed"].append(message))
        worker.status_changed.connect(lambda text: out["statuses"].append(text))
        worker.frame_ready.connect(lambda _image: out.__setitem__("frames", out["frames"] + 1))

        loop = QEventLoop()
        finished_at: list[float] = []

        def on_stopped():
            out["stopped"] += 1
            finished_at.append(time.monotonic())
            loop.quit()

        worker.stopped.connect(on_stopped)
        safety = QTimer()
        safety.setSingleShot(True)
        safety.timeout.connect(loop.quit)
        safety.start(int(timeout * 1000))

        started_at = time.monotonic()
        worker.start()
        if after_ms is not None and action is not None:
            QTimer.singleShot(after_ms, action)
        loop.exec()
        safety.stop()
        if worker.isRunning():
            worker.request_stop()
        worker.wait(4000)
        out["elapsed"] = (finished_at[0] if finished_at else time.monotonic()) - started_at
        out["released"] = capture.released
        out["capture"] = capture
        return out

    def _register(self, frame):
        capture = FakeCapture([frame])
        result = self._run(CameraWorker("register"), capture)
        return result, capture

    # ----------------------------------------------------------- đăng ký
    def test_register_success_then_camera_off(self):
        result, capture = self._register(self.images["lena"])
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["registered"]), 1)
        embedding = result["registered"][0]
        self.assertEqual(embedding.shape, (128,))
        self.assertAlmostEqual(float((embedding * embedding).sum()), 1.0, places=4)
        self.assertEqual(result["stopped"], 1)
        self.assertTrue(capture.released)
        self.assertIn("Đã quét thành công!", result["statuses"])
        self.assertLess(result["elapsed"], 4.0)

    def test_register_prefers_largest_face_when_multiple(self):
        import cv2

        frame = cv2.resize(self.images["group"], None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        capture = FakeCapture([frame])
        worker = CameraWorker("register")
        result = self._run(worker, capture)
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["registered"]), 1)
        embedding = result["registered"][0]
        # Lena có khuôn mặt lớn hơn (gần camera hơn) Messi phía sau -> phải đăng ký Lena.
        self.assertGreater(float(embedding @ self._lena_emb()), 0.8)
        self.assertGreater(
            float(embedding @ self._lena_emb()),
            float(embedding @ self._messi_emb()),
        )
        self.assertEqual(result["stopped"], 1)
        self.assertTrue(capture.released)

    def test_register_cancel_does_not_emit(self):
        capture = FakeCapture([self.images["lena"]], read_delay=0.15)
        worker = CameraWorker("register")
        result = self._run(worker, capture, after_ms=150, action=worker.request_stop)
        self.assertEqual(result["registered"], [])
        self.assertEqual(result["failed"], [])
        self.assertTrue(capture.released)
        self.assertLess(result["elapsed"], 3.0)

    # ----------------------------------------------------------- nhận diện
    def test_recognize_success_closes_camera_early(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["lena"]])
        worker = CameraWorker("recognize", window_sec=6.0, known_people=known, match_threshold=0.363)
        result = self._run(worker, capture)
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["recognized"]), 1)
        person, score, reason = result["recognized"][0]
        self.assertIsNotNone(person)
        self.assertEqual(person.id, 7)
        self.assertEqual(reason, "matched")
        self.assertGreaterEqual(score, 0.363)
        self.assertLess(result["elapsed"], 3.0)  # không đợi hết 6 giây
        self.assertTrue(capture.released)
        self.assertEqual(result["stopped"], 1)

    def test_recognize_unknown_face_times_out_with_no_match(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["messi_big"]])
        worker = CameraWorker("recognize", window_sec=0.8, known_people=known, match_threshold=0.363)
        result = self._run(worker, capture)
        self.assertEqual(result["failed"], [])
        person, score, reason = result["recognized"][0]
        self.assertIsNone(person)
        self.assertEqual(reason, "no_match")
        self.assertLess(score, 0.363)
        self.assertGreaterEqual(result["elapsed"], 0.75)
        self.assertLess(result["elapsed"], 3.0)
        self.assertTrue(capture.released)

    def test_recognize_no_face_times_out_with_no_face(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["blank"]])
        worker = CameraWorker("recognize", window_sec=0.7, known_people=known)
        result = self._run(worker, capture)
        person, score, reason = result["recognized"][0]
        self.assertIsNone(person)
        self.assertEqual(reason, "no_face")
        self.assertGreaterEqual(result["elapsed"], 0.65)
        self.assertTrue(capture.released)

    def test_recognize_cancel_emits_nothing(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["blank"]])
        worker = CameraWorker("recognize", window_sec=5.0, known_people=known)
        result = self._run(worker, capture, after_ms=450, action=worker.request_stop)
        self.assertEqual(result["recognized"], [])
        self.assertEqual(result["failed"], [])
        self.assertTrue(capture.released)
        self.assertLess(result["elapsed"], 3.0)

    # -------------------------------------------------------------- lỗi
    def test_camera_open_failure_emits_failed_and_stopped(self):
        worker = CameraWorker("recognize", window_sec=2.0, known_people=[])
        worker._open_capture = lambda index: None  # noqa: SLF001
        failed: list[str] = []
        loop = QEventLoop()
        worker.failed.connect(failed.append)
        worker.stopped.connect(loop.quit)
        QTimer.singleShot(4000, loop.quit)
        worker.start()
        loop.exec()
        worker.wait(2000)
        self.assertEqual(len(failed), 1)
        self.assertIn("Không thể mở camera", failed[0])

    def test_missing_model_emits_failed(self):
        worker = CameraWorker("register", detector_model="/khong/co/yunet.onnx")
        capture = FakeCapture([self.images["lena"]])
        result = self._run(worker, capture)
        self.assertEqual(len(result["failed"]), 1)
        self.assertIn("Không tìm thấy model", result["failed"][0])
        self.assertEqual(result["stopped"], 1)

    # ------------------------------------------------------- camera liên tục
    def _run_live(self, worker: LiveCameraWorker, capture, until, timeout: float = 8.0):
        out = {
            "registered": [],
            "recognized": [],
            "failed": [],
            "statuses": [],
            "frames": 0,
            "camera_ready": 0,
            "scanning_started": 0,
            "scanning_stopped": 0,
        }
        worker._open_capture = lambda index: capture  # noqa: SLF001
        loop = QEventLoop()
        stopped_at: list[float] = []

        def check_done(*_args):
            if until(out):
                loop.quit()

        worker.frame_ready.connect(lambda _image: (out.__setitem__("frames", out["frames"] + 1), check_done()))
        worker.scanning_started.connect(
            lambda: (out.__setitem__("scanning_started", out["scanning_started"] + 1), check_done())
        )
        worker.scanning_stopped.connect(
            lambda: (out.__setitem__("scanning_stopped", out["scanning_stopped"] + 1), check_done())
        )
        worker.registered.connect(lambda emb: (out["registered"].append(emb), check_done()))
        worker.recognized.connect(
            lambda person, score, reason: (
                out["recognized"].append((person, score, reason)),
                check_done(),
            )
        )
        worker.failed.connect(lambda message: (out["failed"].append(message), check_done()))
        worker.status_changed.connect(lambda text: (out["statuses"].append(text), check_done()))
        worker.camera_ready.connect(
            lambda: (out.__setitem__("camera_ready", out["camera_ready"] + 1), check_done())
        )
        worker.stopped.connect(lambda: (stopped_at.append(time.monotonic()), loop.quit()))

        safety = QTimer()
        safety.setSingleShot(True)
        safety.timeout.connect(loop.quit)
        safety.start(int(timeout * 1000))
        worker.start()
        loop.exec()
        safety.stop()
        was_running = worker.isRunning()
        out["mode_at_stop"] = worker._snapshot()[0]  # noqa: SLF001
        worker.request_stop()
        worker.wait(4000)
        deadline = time.monotonic() + 0.5
        while not stopped_at and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        out["was_running"] = was_running
        out["stopped"] = bool(stopped_at)
        out["released"] = capture.released
        return out

    def test_live_preview_streams_and_stays_running_until_stopped(self):
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker()
        result = self._run_live(worker, capture, lambda out: out["frames"] >= 3, timeout=4.0)
        self.assertEqual(result["failed"], [])
        self.assertTrue(result["was_running"])
        self.assertGreaterEqual(result["frames"], 3)
        self.assertTrue(result["released"])
        self.assertTrue(result["stopped"])

    def test_live_preview_does_not_run_face_detection(self):
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker()
        with patch.object(
            FaceEngine,
            "detect",
            side_effect=AssertionError("Không được detect khi chỉ xem trước"),
        ):
            result = self._run_live(worker, capture, lambda out: out["frames"] >= 5, timeout=4.0)
        self.assertEqual(result["failed"], [])
        self.assertGreaterEqual(result["frames"], 5)
        self.assertTrue(result["released"])

    def test_live_auto_monitor_does_not_run_face_detection_while_still(self):
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker()
        worker.start_auto_recognition([], 0.363, 5.0)
        with patch.object(
            FaceEngine,
            "detect",
            side_effect=AssertionError("Không được detect khi chưa có chuyển động"),
        ):
            result = self._run_live(worker, capture, lambda out: out["frames"] >= 5, timeout=5.0)
        self.assertEqual(result["failed"], [])
        self.assertGreaterEqual(result["frames"], 5)
        self.assertEqual(result["scanning_started"], 0)
        self.assertTrue(result["released"])

    def test_live_auto_motion_without_face_stops_quickly_and_does_not_report(self):
        import numpy as np

        white = np.full_like(self.images["blank"], 255)
        # Chuyển động (đổi sáng) nhưng không có khuôn mặt: phải dừng nhanh,
        # không gọi recognized/ghi log và trở lại giám sát chế độ tự động.
        pattern = [self.images["blank"], self.images["blank"], white]
        worker = LiveCameraWorker(known_people=[], window_sec=5.0)
        worker.start_auto_recognition([], 0.363, 5.0)
        result = self._run_live(
            worker,
            FakeCapture(pattern),
            lambda out: out["scanning_stopped"] >= 1,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["scanning_started"], 1)
        self.assertEqual(result["scanning_stopped"], 1)
        self.assertEqual(result["recognized"], [])
        self.assertEqual(result["mode_at_stop"], "auto")
        self.assertTrue(result["was_running"])
        self.assertTrue(result["released"])

    def test_live_auto_recognize_triggers_on_motion_and_returns_to_auto(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        pattern = [
            self.images["blank"],
            self.images["blank"],
            self.images["lena"],
            self.images["lena"],
            self.images["lena"],
        ]
        worker = LiveCameraWorker(known_people=known, window_sec=5.0, match_threshold=0.363)
        worker.start_auto_recognition(known, 0.363, 5.0)
        result = self._run_live(
            worker,
            FakeCapture(pattern),
            lambda out: len(out["recognized"]) >= 1,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["scanning_started"], 1)
        self.assertEqual(len(result["recognized"]), 1)
        person, score, reason = result["recognized"][0]
        self.assertIsNotNone(person)
        self.assertEqual(person.id, 7)
        self.assertEqual(reason, "matched")
        self.assertGreaterEqual(score, 0.363)
        self.assertEqual(result["mode_at_stop"], "auto")
        self.assertTrue(result["was_running"])
        self.assertTrue(result["released"])

    def test_live_auto_recognize_prefers_largest_face_after_motion(self):
        import cv2

        frame = cv2.resize(self.images["group"], None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        lena = Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())
        messi = Person(8, "Lionel Messi", "0987654321", "2026-01-01T00:00:00+07:00", self._messi_emb())
        pattern = [self.images["blank"], self.images["blank"], frame, frame, frame]
        worker = LiveCameraWorker(known_people=[lena, messi], window_sec=5.0)
        worker.start_auto_recognition([lena, messi], 0.363, 5.0)
        result = self._run_live(
            worker,
            FakeCapture(pattern),
            lambda out: len(out["recognized"]) >= 1,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["scanning_started"], 1)
        self.assertEqual(len(result["recognized"]), 1)
        person, _score, reason = result["recognized"][0]
        self.assertEqual(reason, "matched")
        self.assertIsNotNone(person)
        self.assertEqual(person.id, 7)
        self.assertTrue(result["was_running"])

    def test_live_auto_same_person_standing_still_is_not_reported_repeatedly(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        # Giữ nguyên khung hình có người sau khi đã nhận diện, kể cả sau thời gian cooldown.
        pattern = [self.images["blank"], self.images["blank"]] + [self.images["lena"]] * 80
        worker = LiveCameraWorker(known_people=known, window_sec=5.0)
        worker.start_auto_recognition(known, 0.363, 5.0)
        result = self._run_live(
            worker,
            FakeCapture(pattern),
            lambda out: len(out["recognized"]) >= 1 and out["frames"] >= 15,
            timeout=10.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["scanning_started"], 1)
        self.assertEqual(result["scanning_stopped"], 0)
        self.assertEqual(len(result["recognized"]), 1)
        self.assertEqual(result["recognized"][0][2], "matched")
        self.assertEqual(result["mode_at_stop"], "auto")
        self.assertTrue(result["was_running"])

    def test_live_recognize_session_ends_after_result_and_next_trigger_recognizes_again(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker(known_people=known, window_sec=5.0, match_threshold=0.363)
        worker.start_recognition(known, 0.363, 5.0)

        def until(out):
            if len(out["recognized"]) >= 1 and not out.get("retriggered"):
                out["retriggered"] = True
                # Phiên trước đã kết thúc và về xem trước; F9 lần nữa phải nhận diện lại.
                worker.start_recognition(known, 0.363, 5.0)
            return len(out["recognized"]) >= 2

        result = self._run_live(worker, capture, until, timeout=8.0)
        self.assertEqual(result["failed"], [])
        self.assertGreaterEqual(len(result["recognized"]), 2)
        for person, score, reason in result["recognized"][:2]:
            self.assertEqual(person.id, 7)
            self.assertEqual(reason, "matched")
            self.assertGreaterEqual(score, 0.363)
        # Sau khi nhận diện, camera vẫn mở (không tự tắt như chế độ một lần).
        self.assertTrue(result["was_running"])
        self.assertTrue(result["released"])
        self.assertTrue(result["stopped"])

    def test_live_recognize_without_face_times_out_with_no_face(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        worker = LiveCameraWorker(known_people=known, window_sec=0.6)
        worker.start_recognition(known, 0.363, 0.6)
        result = self._run_live(
            worker,
            FakeCapture([self.images["blank"]]),
            lambda out: len(out["recognized"]) >= 1,
            timeout=5.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["recognized"]), 1)
        person, _score, reason = result["recognized"][0]
        self.assertIsNone(person)
        self.assertEqual(reason, "no_face")
        self.assertTrue(result["was_running"])

    def test_live_recognize_same_person_standing_still_is_not_reported_repeatedly(self):
        known = [Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())]
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker(known_people=known, window_sec=5.0)
        worker.start_recognition(known, 0.363, 5.0)
        result = self._run_live(worker, capture, lambda out: out["frames"] >= 30, timeout=6.0)
        self.assertEqual(result["failed"], [])
        # Chỉ nhận diện đúng 1 lần cho tới khi có lệnh F9 mới.
        self.assertEqual(len(result["recognized"]), 1)
        self.assertEqual(result["recognized"][0][2], "matched")
        self.assertTrue(result["was_running"])

    def test_live_register_switches_to_preview_and_keeps_camera_open(self):
        capture = FakeCapture([self.images["messi_big"]])
        worker = LiveCameraWorker()
        worker.start_registration()
        result = self._run_live(
            worker,
            capture,
            lambda out: len(out["registered"]) >= 1 and out["frames"] >= 25,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        # Sau khi đăng ký xong tự về xem trước: không phát registered lần nữa, camera vẫn mở.
        self.assertEqual(len(result["registered"]), 1)
        self.assertEqual(result["registered"][0].shape, (128,))
        self.assertTrue(result["was_running"])
        self.assertTrue(result["released"])

    def test_live_register_prefers_largest_face_when_multiple(self):
        import cv2

        frame = cv2.resize(self.images["group"], None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        worker = LiveCameraWorker()
        worker.start_registration()
        result = self._run_live(
            worker,
            FakeCapture([frame]),
            lambda out: len(out["registered"]) >= 1 and out["frames"] >= 20,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["registered"]), 1)
        embedding = result["registered"][0]
        # Chỉ đăng ký khuôn mặt lớn nhất (Lena), bỏ qua Messi nhỏ phía sau.
        self.assertGreater(float(embedding @ self._lena_emb()), 0.8)
        self.assertGreater(
            float(embedding @ self._lena_emb()),
            float(embedding @ self._messi_emb()),
        )
        self.assertTrue(result["was_running"])
        self.assertTrue(result["released"])

    def test_live_recognize_prefers_largest_face_and_ignores_smaller_behind(self):
        import cv2

        frame = cv2.resize(self.images["group"], None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        lena = Person(7, "Nguyễn Văn An", "0912345678", "2026-01-01T00:00:00+07:00", self._lena_emb())
        messi = Person(8, "Lionel Messi", "0987654321", "2026-01-01T00:00:00+07:00", self._messi_emb())
        worker = LiveCameraWorker(known_people=[lena, messi], window_sec=5.0)
        worker.start_recognition([lena, messi], 0.363, 5.0)
        result = self._run_live(
            worker,
            FakeCapture([frame]),
            lambda out: len(out["recognized"]) >= 1,
            timeout=6.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["recognized"]), 1)
        person, _score, reason = result["recognized"][0]
        self.assertEqual(reason, "matched")
        # Lena ở bên trái có khuôn mặt lớn hơn (gần camera hơn) Messi ở phía sau.
        self.assertIsNotNone(person)
        self.assertEqual(person.id, 7)

        # Nếu chỉ có Messi (khuôn mặt nhỏ phía sau) trong CSDL thì không nhận diện nhầm.
        worker2 = LiveCameraWorker(known_people=[messi], window_sec=0.8)
        worker2.start_recognition([messi], 0.363, 0.8)
        result2 = self._run_live(
            worker2,
            FakeCapture([frame]),
            lambda out: len(out["recognized"]) >= 1,
            timeout=5.0,
        )
        self.assertEqual(result2["failed"], [])
        self.assertEqual(len(result2["recognized"]), 1)
        person2, _score2, reason2 = result2["recognized"][0]
        self.assertIsNone(person2)
        self.assertEqual(reason2, "no_match")

    def test_live_recognize_empty_database_reports_once_per_person(self):
        capture = FakeCapture([self.images["lena"]])
        worker = LiveCameraWorker(known_people=[], window_sec=0.5)
        worker.start_recognition([], 0.363, 0.5)
        result = self._run_live(
            worker,
            capture,
            lambda out: len(out["recognized"]) >= 1,
            timeout=5.0,
        )
        self.assertEqual(result["failed"], [])
        self.assertEqual(len(result["recognized"]), 1)
        person, score, reason = result["recognized"][0]
        self.assertIsNone(person)
        self.assertEqual(reason, "empty_database")
        self.assertTrue(result["was_running"])

    # ------------------------------------------------------------ helpers
    @classmethod
    def _lena_emb(cls):
        if not hasattr(cls, "_cached_lena_emb"):
            engine = cls._engine()
            face = max(engine.detect(cls.images["lena"]), key=lambda f: f[2] * f[3])
            cls._cached_lena_emb = engine.embed(cls.images["lena"], face)
        return cls._cached_lena_emb

    @classmethod
    def _messi_emb(cls):
        if not hasattr(cls, "_cached_messi_emb"):
            engine = cls._engine()
            face = max(engine.detect(cls.images["messi_big"]), key=lambda f: f[2] * f[3])
            cls._cached_messi_emb = engine.embed(cls.images["messi_big"], face)
        return cls._cached_messi_emb

    @classmethod
    def _engine(cls):
        if not hasattr(cls, "_cached_engine"):
            from app.config import SFACE_MODEL, YUNET_MODEL
            from app.face_engine import FaceEngine
            from app.paths import resource_dir

            models = resource_dir() / "assets" / "models"
            cls._cached_engine = FaceEngine(models / YUNET_MODEL, models / SFACE_MODEL)
        return cls._cached_engine


if __name__ == "__main__":
    unittest.main()
