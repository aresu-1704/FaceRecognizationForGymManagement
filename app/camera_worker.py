"""Luồng camera + nhận diện (chạy nền, không làm treo giao diện).

Hai chế độ:
- "register"  : mở camera, tìm đúng 1 khuôn mặt đủ lớn và ổn định vài frame,
                trích embedding SFace rồi phát `registered(embedding)` và TẮT CAMERA.
- "recognize" : mở camera, quét tối đa `window_sec` giây. Nếu khớp 1 người trong
                CSDL (2 frame liên tiếp) -> phát `recognized(person, score, "matched")`
                và tắt camera. Hết giờ -> phát `recognized(None, best_score, reason)`
                với reason = "no_face" | "no_match" rồi tắt camera.

Luôn phát `stopped()` sau khi camera đã được giải phóng (kể cả khi lỗi / hủy).
Có thể hủy giữa chừng bằng `request_stop()`.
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

            if len(faces) > 1:
                stable = 0
                self._emit_status("Chỉ để một khuôn mặt trong khung hình.")
                self._publish(frame, faces, [_COLOR_DANGER] * len(faces))
                continue

            face = faces[0]
            if float(face[2]) < REGISTER_MIN_FACE_WIDTH:
                stable = 0
                self._emit_status("Lại gần camera hơn để khuôn mặt rõ hơn.")
                self._publish(frame, faces, [_COLOR_WARNING])
                continue

            stable += 1
            if stable < REGISTER_STABLE_FRAMES:
                self._emit_status("Giữ yên, đang quét khuôn mặt…")
                self._publish(frame, faces, [_COLOR_WARNING])
                continue

            # Đủ số frame ổn định -> trích đặc trưng và kết thúc.
            try:
                embedding = engine.embed(frame, face)
            except FaceEngineError as exc:
                stable = 0
                self._emit_status(str(exc))
                self._publish(frame, faces, [_COLOR_DANGER])
                continue

            self._emit_status("Đã quét thành công!")
            self._publish(frame, faces, [_COLOR_SUCCESS])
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
                for idx, face in enumerate(faces):
                    if float(min(face[2], face[3])) < 32:
                        continue  # khuôn mặt quá nhỏ để so khớp đáng tin cậy
                    try:
                        embedding = engine.embed(frame, face)
                    except FaceEngineError:
                        continue
                    person, score = engine.best_match(embedding, self.known_people)
                    if score > best_sim:
                        best_sim = score
                        best_idx = idx
                        best_person = person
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
