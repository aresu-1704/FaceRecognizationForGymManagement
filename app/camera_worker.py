"""Luồng camera + nhận diện (chạy nền, không làm treo giao diện).

- ``LiveCameraWorker``: luồng camera **chạy liên tục** cho ứng dụng. Có thể đổi
  chế độ bất cứ lúc nào (xem trước / nhận diện tự động / quét đăng ký) mà không
  đóng camera; tự nhận diện khi có người mới và tự chờ người tiếp theo.
- ``CameraWorker``: chế độ một lần (mở camera -> quét -> tắt camera), giữ lại để
  tương thích với tích hợp cũ và test.
"""

from __future__ import annotations

import sys
import threading
import time

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from app.config import (
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    DISPLAY_MAX_WIDTH,
    MATCH_THRESHOLD,
    RECOGNITION_CONFIRM_FRAMES,
    REGISTER_MIN_FACE_WIDTH,
    REGISTER_STABLE_FRAMES,
    SFACE_MODEL,
    YUNET_MODEL,
)
from app.face_engine import FaceEngine, FaceEngineError
from app.paths import resource_dir

# Màu BGR cho overlay (khớp bảng màu giao diện)
_COLOR_NEUTRAL = (212, 234, 94)   # teal nhạt
_COLOR_WARNING = (36, 191, 251)   # hổ phách
_COLOR_SUCCESS = (153, 211, 52)   # xanh lá
_COLOR_DANGER = (133, 113, 251)   # đỏ hồng

_REASON_NO_FACE = "no_face"
_REASON_NO_MATCH = "no_match"


def camera_error_message(camera_index: int) -> str:
    return (
        f"Không thể mở camera (index {camera_index}). "
        "Hãy kiểm tra camera đang cắm/được bật, không bị ứng dụng khác chiếm dụng, "
        "và ứng dụng có quyền truy cập camera."
    )


def _draw_face_box(image: np.ndarray, face: np.ndarray, color: tuple[int, int, int], thickness: int = 3) -> None:
    """Vẽ khung bo góc kiểu 'scan' quanh khuôn mặt (chỉ hình, không có chữ)."""
    h_img, w_img = image.shape[:2]
    x, y, w, h = [int(round(float(v))) for v in face[:4]]
    x = max(0, min(x, w_img - 1))
    y = max(0, min(y, h_img - 1))
    w = max(1, min(w, w_img - x - 1))
    h = max(1, min(h, h_img - y - 1))
    x2, y2 = x + w, y + h
    arm = max(8, int(min(w, h) * 0.22))

    # Khung mờ 1px
    overlay = image.copy()
    cv2.rectangle(overlay, (x, y), (x2, y2), color, 1, cv2.LINE_AA)
    cv2.addWeighted(overlay, 0.45, image, 0.55, 0, image)

    # 4 góc đậm
    corners = (
        ((x, y + arm), (x, y), (x + arm, y)),
        ((x2 - arm, y), (x2, y), (x2, y + arm)),
        ((x, y2 - arm), (x, y2), (x + arm, y2)),
        ((x2 - arm, y2), (x2, y2), (x2, y2 - arm)),
    )
    for p1, p2, p3 in corners:
        cv2.line(image, p1, p2, color, thickness, cv2.LINE_AA)
        cv2.line(image, p2, p3, color, thickness, cv2.LINE_AA)


def _largest_face_index(faces) -> int:
    """Chỉ số khuôn mặt lớn nhất theo diện tích (người gần camera nhất)."""
    best_idx = -1
    best_area = -1.0
    for idx, face in enumerate(faces):
        area = float(face[2]) * float(face[3])
        if area > best_area:
            best_area = area
            best_idx = idx
    return best_idx


def _largest_usable_face_index(faces, min_size: float = 32.0) -> int:
    """Chỉ số khuôn mặt lớn nhất (gần camera nhất) đủ lớn để nhận diện.

    Khi khung hình có nhiều người, ưu tiên người đứng gần camera nhất và bỏ
    qua các khuôn mặt nhỏ phía sau để tránh nhận diện nhầm người ở xa.
    """
    best_idx = -1
    best_area = -1.0
    for idx, face in enumerate(faces):
        width = float(face[2])
        height = float(face[3])
        if min(width, height) < min_size:
            continue
        area = width * height
        if area > best_area:
            best_area = area
            best_idx = idx
    return best_idx


def _to_qimage(frame_bgr: np.ndarray) -> QImage:
    h, w = frame_bgr.shape[:2]
    max_w = DISPLAY_MAX_WIDTH
    if w > max_w:
        new_h = max(1, int(round(h * max_w / w)))
        frame_bgr = cv2.resize(frame_bgr, (max_w, new_h), interpolation=cv2.INTER_AREA)
    rgb = np.ascontiguousarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
    h, w = rgb.shape[:2]
    # .copy() để QImage sở hữu vùng nhớ riêng trước khi numpy giải phóng mảng.
    return QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888).copy()


class CameraWorker(QThread):
    frame_ready = Signal(QImage)
    status_changed = Signal(str)
    progress = Signal(float)              # số giây còn lại (chế độ recognize)
    registered = Signal(object)           # embedding np.ndarray (128,)
    recognized = Signal(object, float, str)  # (Person | None, score, reason)
    failed = Signal(str)
    stopped = Signal()

    def __init__(
        self,
        mode: str,
        camera_index: int = 0,
        window_sec: float = 10.0,
        known_people: list | None = None,
        match_threshold: float = MATCH_THRESHOLD,
        detector_model: str | None = None,
        recognizer_model: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        if mode not in ("register", "recognize"):
            raise ValueError(f"Chế độ không hợp lệ: {mode}")
        self.mode = mode
        self.camera_index = int(camera_index)
        self.window_sec = float(window_sec)
        self.known_people = list(known_people or [])
        self.match_threshold = float(match_threshold)
        models_dir = resource_dir() / "assets" / "models"
        self.detector_model = detector_model or str(models_dir / YUNET_MODEL)
        self.recognizer_model = recognizer_model or str(models_dir / SFACE_MODEL)
        self._cancel = threading.Event()
        self._last_status: str | None = None

    # ------------------------------------------------------------------ API
    def request_stop(self) -> None:
        """Yêu cầu dừng sớm; vòng lặp sẽ thoát và nhả camera ở finally."""
        self._cancel.set()

    # -------------------------------------------------------------- internal
    def _emit_status(self, text: str) -> None:
        if text != self._last_status:
            self._last_status = text
            self.status_changed.emit(text)

    def _publish(self, frame_bgr: np.ndarray, faces: np.ndarray, colors: list[tuple[int, int, int]]) -> None:
        canvas = frame_bgr.copy()
        for i, face in enumerate(faces):
            color = colors[i] if i < len(colors) else _COLOR_NEUTRAL
            _draw_face_box(canvas, face, color)
        self.frame_ready.emit(_to_qimage(canvas))

    def _open_capture(self, index: int):
        """Mở camera theo backend phù hợp với từng hệ điều hành, có fallback."""
        if sys.platform.startswith("win"):
            backends: list[int | None] = [cv2.CAP_DSHOW, cv2.CAP_MSMF, None]
        elif sys.platform == "darwin":
            backends = [cv2.CAP_AVFOUNDATION, None]
        else:
            backends = [cv2.CAP_V4L2, None]

        for backend in backends:
            cap = None
            try:
                cap = cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend)
                if not cap.isOpened():
                    cap.release()
                    continue
                try:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:  # noqa: BLE001 - một số backend không hỗ trợ vài thuộc tính
                    pass
                # Đọc thử vài frame đầu để chắc chắn camera thực sự hoạt động.
                for _ in range(6):
                    ok, frame = cap.read()
                    if ok and frame is not None and getattr(frame, "size", 0) > 0:
                        return cap
                    time.sleep(0.05)
                cap.release()
            except Exception:  # noqa: BLE001 - thử backend kế tiếp
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:  # noqa: BLE001
                        pass
        return None

    # --------------------------------------------------------------- thread
    def run(self) -> None:
        cap = None
        try:
            self._emit_status("Đang mở camera…")
            engine = FaceEngine(
                self.detector_model,
                self.recognizer_model,
                match_threshold=self.match_threshold,
            )
            if self._cancel.is_set():
                return
            cap = self._open_capture(self.camera_index)
            if cap is None:
                self.failed.emit(camera_error_message(self.camera_index))
                return
            if self._cancel.is_set():
                return
            if self.mode == "register":
                self._run_register(cap, engine)
            else:
                self._run_recognize(cap, engine)
        except FaceEngineError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - không để thread chết im lặng
            self.failed.emit(f"Lỗi không mong muốn khi xử lý camera: {exc}")
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:  # noqa: BLE001
                    pass
            self.stopped.emit()

    def _read_frame(self, cap, last_good: float) -> tuple[np.ndarray | None, float]:
        """Đọc frame; trả về (frame, last_good) hoặc (None, last_good) nếu camera lỗi."""
        consecutive = 0
        while not self._cancel.is_set():
            try:
                ok, frame = cap.read()
            except Exception:  # noqa: BLE001
                ok, frame = False, None
            now = time.monotonic()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return frame, now
            consecutive += 1
            if consecutive >= 30 or (now - last_good) > 2.5:
                self.failed.emit("Không đọc được hình ảnh từ camera. Camera có thể đã bị ngắt kết nối.")
                return None, last_good
            time.sleep(0.02)
        return None, last_good

    # ------------------------------------------------------------- register
    def _run_register(self, cap, engine: FaceEngine) -> None:
        stable = 0
        last_good = time.monotonic()
        while not self._cancel.is_set():
            raw, last_good = self._read_frame(cap, last_good)
            if raw is None:
                return
            frame = cv2.flip(raw, 1)
            faces = engine.detect(frame)

            if len(faces) == 0:
                stable = 0
                self._emit_status("Đưa khuôn mặt vào giữa khung hình.")
                self._publish(frame, faces, [])
                continue

            # Nhiều khuôn mặt: ưu tiên khuôn mặt lớn nhất (gần camera nhất).
            face_idx = _largest_face_index(faces)
            face = faces[face_idx]
            colors = [_COLOR_NEUTRAL] * len(faces)
            if float(face[2]) < REGISTER_MIN_FACE_WIDTH:
                stable = 0
                self._emit_status("Lại gần camera hơn để khuôn mặt rõ hơn.")
                colors[face_idx] = _COLOR_WARNING
                self._publish(frame, faces, colors)
                continue

            stable += 1
            if stable < REGISTER_STABLE_FRAMES:
                self._emit_status("Giữ yên, đang quét khuôn mặt…")
                colors[face_idx] = _COLOR_WARNING
                self._publish(frame, faces, colors)
                continue

            # Đủ số frame ổn định -> trích đặc trưng và kết thúc.
            try:
                embedding = engine.embed(frame, face)
            except FaceEngineError as exc:
                stable = 0
                self._emit_status(str(exc))
                colors[face_idx] = _COLOR_DANGER
                self._publish(frame, faces, colors)
                continue

            self._emit_status("Đã quét thành công!")
            colors[face_idx] = _COLOR_SUCCESS
            self._publish(frame, faces, colors)
            if not self._cancel.is_set():
                self.registered.emit(embedding)
            return

    # ------------------------------------------------------------ recognize
    def _run_recognize(self, cap, engine: FaceEngine) -> None:
        deadline = time.monotonic() + self.window_sec
        last_good = time.monotonic()
        saw_face = False
        best_score = 0.0
        confirm_id: int | None = None
        confirm_count = 0

        while not self._cancel.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            raw, last_good = self._read_frame(cap, last_good)
            if raw is None:
                return
            frame = cv2.flip(raw, 1)
            faces = engine.detect(frame)
            colors = [_COLOR_NEUTRAL] * len(faces)

            if len(faces) == 0:
                confirm_id = None
                confirm_count = 0
                self._emit_status("Đang tìm khuôn mặt trong khung hình…")
            else:
                saw_face = True
                best_person = None
                best_sim = -1.0
                best_idx = -1
                # Nhiều khuôn mặt: chỉ nhận diện khuôn mặt lớn nhất (gần camera nhất).
                largest_idx = _largest_usable_face_index(faces)
                if largest_idx >= 0:
                    try:
                        embedding = engine.embed(frame, faces[largest_idx])
                    except FaceEngineError:
                        pass
                    else:
                        best_idx = largest_idx
                        best_person, best_sim = engine.best_match(embedding, self.known_people)
                if best_sim > best_score:
                    best_score = best_sim

                if best_person is not None and best_idx >= 0:
                    colors[best_idx] = _COLOR_WARNING
                    person_id = getattr(best_person, "id", None)
                    if confirm_id == person_id:
                        confirm_count += 1
                    else:
                        confirm_id = person_id
                        confirm_count = 1
                    if confirm_count >= RECOGNITION_CONFIRM_FRAMES:
                        colors[best_idx] = _COLOR_SUCCESS
                        name = getattr(best_person, "full_name", "")
                        self._emit_status(f"Xin chào {name}!" if name else "Nhận diện thành công!")
                        self.progress.emit(max(0.0, deadline - time.monotonic()))
                        self._publish(frame, faces, colors)
                        if not self._cancel.is_set():
                            self.recognized.emit(best_person, max(0.0, best_sim), "matched")
                        return
                    self._emit_status("Đang xác minh khuôn mặt…")
                else:
                    confirm_id = None
                    confirm_count = 0
                    self._emit_status("Khuôn mặt chưa có trong dữ liệu — tiếp tục quét…")

            self.progress.emit(max(0.0, deadline - time.monotonic()))
            self._publish(frame, faces, colors)

        if self._cancel.is_set():
            return
        self.progress.emit(0.0)
        reason = _REASON_NO_MATCH if saw_face else _REASON_NO_FACE
        self.recognized.emit(None, max(0.0, best_score), reason)


class LiveCameraWorker(QThread):
    """Luồng camera chạy liên tục, không tự tắt sau mỗi lần quét.

    Chế độ hoạt động có thể đổi bất cứ lúc nào từ UI thread:
    - ``preview``   : chỉ phát khung hình camera (đăng ký chờ bấm nút / trang khác).
    - ``recognize`` : tự động phát hiện người mới trong khung hình, nhận diện khi
                      khớp 2 frame liên tiếp rồi phát ``recognized``; camera vẫn
                      tiếp tục chạy và chờ người dùng tiếp theo.
    - ``register``  : quét khuôn mặt cho tới khi đủ frame ổn định, phát
                      ``registered`` rồi tự trở về ``preview``.

    Luôn phát ``stopped()`` khi luồng kết thúc (ứng dụng đóng / đổi camera).
    """

    frame_ready = Signal(QImage)
    status_changed = Signal(str)
    registered = Signal(object)
    recognized = Signal(object, float, str)
    failed = Signal(str)
    camera_ready = Signal()
    stopped = Signal()

    # Số frame liên tiếp không có mặt để coi là người dùng đã rời khung hình.
    _REARM_ABSENCE_FRAMES = 6

    def __init__(
        self,
        camera_index: int = 0,
        match_threshold: float = MATCH_THRESHOLD,
        window_sec: float = 10.0,
        known_people: list | None = None,
        detector_model: str | None = None,
        recognizer_model: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._camera_index = int(camera_index)
        models_dir = resource_dir() / "assets" / "models"
        self._detector_model = detector_model or str(models_dir / YUNET_MODEL)
        self._recognizer_model = recognizer_model or str(models_dir / SFACE_MODEL)
        self._lock = threading.Lock()
        self._mode = "preview"
        self._mode_serial = 0
        self._known_people = list(known_people or [])
        self._match_threshold = float(match_threshold)
        self._window_sec = float(window_sec)
        self._cancel = threading.Event()
        self._last_status: str | None = None
        self._seen_serial = -1
        self._failure_active = False

        # Trạng thái chỉ worker thread dùng.
        self._register_serial = -1
        self._register_stable = 0
        self._recognize_serial = -1
        self._recognize_armed = True
        self._recognize_confirm_id = None
        self._recognize_confirm_count = 0
        self._recognize_next_id = None
        self._recognize_next_count = 0
        self._recognize_absence = 0
        self._recognize_face_since: float | None = None
        self._recognize_best_score = 0.0
        self._recognize_last_person_id = None

    # ------------------------------------------------------------------ API
    def request_stop(self) -> None:
        """Dừng hẳn luồng camera và giải phóng thiết bị."""
        self._cancel.set()

    def show_preview(self) -> None:
        """Chỉ phát khung hình camera, không nhận diện / không quét đăng ký."""
        with self._lock:
            if self._mode != "preview":
                self._mode = "preview"
                self._mode_serial += 1

    def start_registration(self) -> None:
        """Bắt đầu quét khuôn mặt để đăng ký (chỉ khi người dùng bấm nút)."""
        with self._lock:
            self._mode = "register"
            self._mode_serial += 1

    def start_recognition(
        self,
        people: list | None = None,
        match_threshold: float | None = None,
        window_sec: float | None = None,
    ) -> None:
        """Bật chế độ tự động nhận diện liên tục."""
        with self._lock:
            self._mode = "recognize"
            self._mode_serial += 1
            if people is not None:
                self._known_people = list(people)
            if match_threshold is not None:
                self._match_threshold = float(match_threshold)
            if window_sec is not None:
                self._window_sec = float(window_sec)

    def update_recognition(
        self,
        people: list | None = None,
        match_threshold: float | None = None,
        window_sec: float | None = None,
    ) -> None:
        """Cập nhật danh sách người / ngưỡng / thời gian chờ mà không reset phiên."""
        with self._lock:
            if people is not None:
                self._known_people = list(people)
            if match_threshold is not None:
                self._match_threshold = float(match_threshold)
            if window_sec is not None:
                self._window_sec = float(window_sec)

    # -------------------------------------------------------------- internal
    def _snapshot(self):
        with self._lock:
            return (
                self._mode,
                self._mode_serial,
                list(self._known_people),
                self._match_threshold,
                self._window_sec,
            )

    def _switch_to_preview(self, serial: int) -> None:
        with self._lock:
            if self._mode_serial == serial and self._mode != "preview":
                self._mode = "preview"
                self._mode_serial += 1

    def _emit_status(self, text: str) -> None:
        if text != self._last_status:
            self._last_status = text
            self.status_changed.emit(text)

    def _report_failure(self, message: str) -> None:
        # Chỉ báo một lần cho tới khi camera mở lại được (tránh spam khi đang thử lại).
        if self._failure_active:
            return
        self._failure_active = True
        self.failed.emit(message)

    def _publish(self, frame_bgr: np.ndarray, faces, colors: list[tuple[int, int, int]]) -> None:
        canvas = frame_bgr.copy()
        for i, face in enumerate(faces):
            color = colors[i] if i < len(colors) else _COLOR_NEUTRAL
            _draw_face_box(canvas, face, color)
        self.frame_ready.emit(_to_qimage(canvas))

    @staticmethod
    def _open_capture(index: int):
        if sys.platform.startswith("win"):
            backends: list[int | None] = [cv2.CAP_DSHOW, cv2.CAP_MSMF, None]
        elif sys.platform == "darwin":
            backends = [cv2.CAP_AVFOUNDATION, None]
        else:
            backends = [cv2.CAP_V4L2, None]

        for backend in backends:
            cap = None
            try:
                cap = cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend)
                if not cap.isOpened():
                    cap.release()
                    continue
                try:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:  # noqa: BLE001
                    pass
                for _ in range(6):
                    ok, frame = cap.read()
                    if ok and frame is not None and getattr(frame, "size", 0) > 0:
                        return cap
                    time.sleep(0.05)
                cap.release()
            except Exception:  # noqa: BLE001
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:  # noqa: BLE001
                        pass
        return None

    def _read_live_frame(self, cap) -> np.ndarray | None:
        consecutive = 0
        while not self._cancel.is_set():
            try:
                ok, frame = cap.read()
            except Exception:  # noqa: BLE001
                ok, frame = False, None
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return frame
            consecutive += 1
            if consecutive >= 30:
                return None
            time.sleep(0.02)
        return None

    # --------------------------------------------------------------- thread
    def run(self) -> None:
        cap = None
        try:
            self._emit_status("Đang mở camera…")
            try:
                engine = FaceEngine(
                    self._detector_model,
                    self._recognizer_model,
                    match_threshold=self._match_threshold,
                )
            except FaceEngineError as exc:
                self.failed.emit(str(exc))
                return

            while not self._cancel.is_set():
                if cap is None:
                    cap = self._open_capture(self._camera_index)
                    if cap is None:
                        self._report_failure(camera_error_message(self._camera_index))
                        if self._cancel.wait(2.0):
                            break
                        continue
                    self._failure_active = False
                    self.camera_ready.emit()
                    self._emit_status("Camera đang hoạt động.")

                raw = self._read_live_frame(cap)
                if raw is None:
                    if self._cancel.is_set():
                        break
                    try:
                        cap.release()
                    except Exception:  # noqa: BLE001
                        pass
                    cap = None
                    self._report_failure(
                        "Không đọc được hình ảnh từ camera. Camera có thể đã bị ngắt kết nối."
                    )
                    if self._cancel.wait(1.0):
                        break
                    continue

                frame = cv2.flip(raw, 1)
                mode, serial, people, threshold, window = self._snapshot()
                if serial != self._seen_serial:
                    self._seen_serial = serial
                    self._last_status = None
                if mode == "register":
                    self._run_live_register(frame, engine, serial)
                elif mode == "recognize":
                    self._run_live_recognize(frame, engine, serial, people, threshold, window)
                else:
                    self._run_live_preview(frame)
        except Exception as exc:  # noqa: BLE001 - không để thread chết im lặng
            self.failed.emit(f"Lỗi không mong muốn khi xử lý camera: {exc}")
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:  # noqa: BLE001
                    pass
            self.stopped.emit()

    # --------------------------------------------------------------- modes
    def _run_live_preview(self, frame: np.ndarray) -> None:
        self._emit_status("Camera đang hoạt động.")
        self._publish(frame, [], [])

    def _run_live_register(self, frame: np.ndarray, engine: FaceEngine, serial: int) -> None:
        if self._register_serial != serial:
            self._register_serial = serial
            self._register_stable = 0

        faces = engine.detect(frame)

        if len(faces) == 0:
            self._register_stable = 0
            self._emit_status("Đưa khuôn mặt vào giữa khung hình.")
            self._publish(frame, faces, [])
            return

        # Nhiều khuôn mặt: ưu tiên khuôn mặt lớn nhất (gần camera nhất), bỏ qua
        # các khuôn mặt nhỏ phía sau khi đăng ký.
        face_idx = _largest_face_index(faces)
        face = faces[face_idx]
        colors = [_COLOR_NEUTRAL] * len(faces)
        if float(face[2]) < REGISTER_MIN_FACE_WIDTH:
            self._register_stable = 0
            self._emit_status("Lại gần camera hơn để khuôn mặt rõ hơn.")
            colors[face_idx] = _COLOR_WARNING
            self._publish(frame, faces, colors)
            return

        self._register_stable += 1
        if self._register_stable < REGISTER_STABLE_FRAMES:
            self._emit_status("Giữ yên, đang quét khuôn mặt…")
            colors[face_idx] = _COLOR_WARNING
            self._publish(frame, faces, colors)
            return

        try:
            embedding = engine.embed(frame, face)
        except FaceEngineError as exc:
            self._register_stable = 0
            self._emit_status(str(exc))
            colors[face_idx] = _COLOR_DANGER
            self._publish(frame, faces, colors)
            return

        self._register_stable = 0
        self._emit_status("Đã quét thành công!")
        colors[face_idx] = _COLOR_SUCCESS
        self._publish(frame, faces, colors)
        if self._cancel.is_set() or self._snapshot()[1] != serial:
            return
        self._switch_to_preview(serial)
        self.registered.emit(embedding)

    def _match_faces(
        self,
        engine: FaceEngine,
        frame: np.ndarray,
        faces,
        people: list,
        threshold: float,
    ):
        # Nhiều khuôn mặt: ưu tiên khuôn mặt lớn nhất (gần camera nhất), bỏ qua
        # các khuôn mặt nhỏ phía sau.
        idx = _largest_usable_face_index(faces)
        if idx < 0:
            return None, -1.0, -1
        try:
            embedding = engine.embed(frame, faces[idx])
        except FaceEngineError:
            return None, -1.0, idx
        person, score = engine.best_match(embedding, people, match_threshold=threshold)
        return person, score, idx

    def _run_live_recognize(
        self,
        frame: np.ndarray,
        engine: FaceEngine,
        serial: int,
        people: list,
        threshold: float,
        window: float,
    ) -> None:
        if self._recognize_serial != serial:
            self._recognize_serial = serial
            self._recognize_armed = True
            self._recognize_confirm_id = None
            self._recognize_confirm_count = 0
            self._recognize_next_id = None
            self._recognize_next_count = 0
            self._recognize_absence = 0
            self._recognize_face_since = None
            self._recognize_best_score = 0.0
            self._recognize_last_person_id = None

        faces = engine.detect(frame)
        colors = [_COLOR_NEUTRAL] * len(faces)
        now = time.monotonic()

        if len(faces) == 0:
            self._recognize_confirm_id = None
            self._recognize_confirm_count = 0
            self._recognize_face_since = None
            best_person, best_sim, best_idx = None, -1.0, -1
        else:
            best_person, best_sim, best_idx = self._match_faces(
                engine, frame, faces, people, threshold
            )

        if self._recognize_armed:
            if len(faces) == 0:
                self._recognize_absence = 0
                self._recognize_next_id = None
                self._recognize_next_count = 0
                self._emit_status("Đang tìm khuôn mặt trong khung hình…")
                self._publish(frame, faces, colors)
                return

            if not people:
                self._recognize_armed = False
                self._recognize_last_person_id = None
                self._recognize_absence = 0
                self._emit_status("Chưa có dữ liệu sinh trắc trong ứng dụng.")
                self._publish(frame, faces, colors)
                if not self._cancel.is_set() and self._snapshot()[1] == serial:
                    self.recognized.emit(None, 0.0, "empty_database")
                return

            if best_sim > self._recognize_best_score:
                self._recognize_best_score = best_sim

            if best_person is not None and best_idx >= 0:
                colors[best_idx] = _COLOR_WARNING
                person_id = getattr(best_person, "id", None)
                if self._recognize_confirm_id == person_id:
                    self._recognize_confirm_count += 1
                else:
                    self._recognize_confirm_id = person_id
                    self._recognize_confirm_count = 1
                if self._recognize_confirm_count >= RECOGNITION_CONFIRM_FRAMES:
                    colors[best_idx] = _COLOR_SUCCESS
                    name = getattr(best_person, "full_name", "")
                    self._emit_status(f"Xin chào {name}!" if name else "Nhận diện thành công!")
                    self._publish(frame, faces, colors)
                    self._recognize_armed = False
                    self._recognize_last_person_id = person_id
                    self._recognize_absence = 0
                    self._recognize_confirm_id = None
                    self._recognize_confirm_count = 0
                    self._recognize_next_id = None
                    self._recognize_next_count = 0
                    self._recognize_face_since = None
                    if not self._cancel.is_set() and self._snapshot()[1] == serial:
                        self.recognized.emit(best_person, max(0.0, best_sim), "matched")
                    return
                self._emit_status("Đang xác minh khuôn mặt…")
            else:
                self._recognize_confirm_id = None
                self._recognize_confirm_count = 0
                if self._recognize_face_since is None:
                    self._recognize_face_since = now
                if now - self._recognize_face_since >= window:
                    self._recognize_armed = False
                    self._recognize_last_person_id = None
                    self._recognize_absence = 0
                    self._recognize_next_id = None
                    self._recognize_next_count = 0
                    self._recognize_face_since = None
                    self._emit_status("Khuôn mặt chưa có trong dữ liệu — chờ người dùng tiếp theo…")
                    self._publish(frame, faces, colors)
                    if not self._cancel.is_set() and self._snapshot()[1] == serial:
                        self.recognized.emit(None, max(0.0, self._recognize_best_score), "no_match")
                    return
                self._emit_status("Khuôn mặt chưa có trong dữ liệu — tiếp tục quét…")
        else:
            # Đã có kết quả cho người hiện tại: chỉ nhận diện lại khi người đó rời đi
            # hoặc một người khác (đã đăng ký) xuất hiện.
            if best_person is not None and best_idx >= 0:
                person_id = getattr(best_person, "id", None)
                if person_id == self._recognize_last_person_id:
                    # Vẫn là người vừa được nhận diện -> chưa cho quét lại.
                    self._recognize_absence = 0
                    self._recognize_next_id = None
                    self._recognize_next_count = 0
                else:
                    self._recognize_absence = 0
                    colors[best_idx] = _COLOR_WARNING
                    if self._recognize_next_id == person_id:
                        self._recognize_next_count += 1
                    else:
                        self._recognize_next_id = person_id
                        self._recognize_next_count = 1
                    if self._recognize_next_count >= RECOGNITION_CONFIRM_FRAMES:
                        colors[best_idx] = _COLOR_SUCCESS
                        name = getattr(best_person, "full_name", "")
                        self._emit_status(f"Xin chào {name}!" if name else "Nhận diện thành công!")
                        self._publish(frame, faces, colors)
                        self._recognize_last_person_id = person_id
                        self._recognize_absence = 0
                        self._recognize_next_id = None
                        self._recognize_next_count = 0
                        if not self._cancel.is_set() and self._snapshot()[1] == serial:
                            self.recognized.emit(best_person, max(0.0, best_sim), "matched")
                        return
            else:
                self._recognize_next_id = None
                self._recognize_next_count = 0
                # Người vừa được nhận diện phải thực sự rời khung hình thì mới cho
                # nhận diện lại. Vẫn đếm vắng mặt dù trong khung còn khuôn mặt khác
                # (người phía sau, ảnh nền, khuôn mặt quá nhỏ...) để không bị kẹt
                # ở trạng thái "đã nhận diện rồi".
                still_current_unknown = (
                    self._recognize_last_person_id is None and best_idx >= 0
                )
                if still_current_unknown:
                    self._recognize_absence = 0
                else:
                    self._recognize_absence += 1
                    if self._recognize_absence >= self._REARM_ABSENCE_FRAMES:
                        self._recognize_armed = True
                        self._recognize_last_person_id = None
                        self._recognize_absence = 0
                        self._recognize_confirm_id = None
                        self._recognize_confirm_count = 0
                        self._recognize_next_id = None
                        self._recognize_next_count = 0
                        self._recognize_face_since = None
                        self._recognize_best_score = 0.0
                        self._emit_status("Đang tìm khuôn mặt trong khung hình…")
                        self._publish(frame, faces, colors)
                        return
            self._emit_status("Đã ghi nhận kết quả. Đang chờ người dùng tiếp theo…")

        self._publish(frame, faces, colors)
