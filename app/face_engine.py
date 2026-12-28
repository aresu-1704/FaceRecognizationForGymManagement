"""Bọc YuNet (phát hiện khuôn mặt) + SFace (trích xuất đặc trưng) của OpenCV.

- YuNet : cv2.FaceDetectorYN  – phát hiện khuôn mặt + 5 điểm landmark.
- SFace : cv2.FaceRecognizerSF – căn chỉnh (alignCrop) và trích vector 128 chiều.

Cả 2 model đều là file ONNX đóng gói sẵn trong assets/models, không cần
Internet hay cài đặt thêm gì khi chạy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from app.config import (
    DETECT_NMS_THRESHOLD,
    DETECT_SCORE_THRESHOLD,
    DETECT_TOP_K,
    MATCH_THRESHOLD,
)


class FaceEngineError(RuntimeError):
    """Lỗi khi tải model hoặc trích xuất đặc trưng."""


class FaceEngine:
    def __init__(
        self,
        detector_model: Path | str,
        recognizer_model: Path | str,
        detect_threshold: float = DETECT_SCORE_THRESHOLD,
        nms_threshold: float = DETECT_NMS_THRESHOLD,
        top_k: int = DETECT_TOP_K,
        match_threshold: float = MATCH_THRESHOLD,
    ):
        self.detector_path = Path(detector_model)
        self.recognizer_path = Path(recognizer_model)
        self.detect_threshold = float(detect_threshold)
        self.match_threshold = float(match_threshold)
        self._input_size: tuple[int, int] | None = None
        self._detector = None
        self._recognizer = None

        for path, label in ((self.detector_path, "YuNet"), (self.recognizer_path, "SFace")):
            if not path.is_file():
                raise FaceEngineError(f"Không tìm thấy model {label}: {path}")

        try:
            self._detector = cv2.FaceDetectorYN.create(
                str(self.detector_path),
                "",
                (320, 320),
                self.detect_threshold,
                float(nms_threshold),
                int(top_k),
            )
        except cv2.error as exc:
            raise FaceEngineError(f"Không tải được model YuNet: {exc}") from exc

        try:
            self._recognizer = cv2.FaceRecognizerSF.create(str(self.recognizer_path), "")
        except cv2.error as exc:
            raise FaceEngineError(f"Không tải được model SFace: {exc}") from exc

    # ------------------------------------------------------------- detection
    def detect(self, frame_bgr: np.ndarray) -> np.ndarray:
        """Trả về mảng (N, 15): x, y, w, h, 5 landmark (x,y), score."""
        if frame_bgr is None or frame_bgr.size == 0:
            return np.empty((0, 15), dtype=np.float32)
        h, w = frame_bgr.shape[:2]
        try:
            if self._input_size != (w, h):
                self._detector.setInputSize((w, h))
                self._input_size = (w, h)
            _retval, faces = self._detector.detect(frame_bgr)
        except cv2.error as exc:
            raise FaceEngineError(f"Lỗi phát hiện khuôn mặt: {exc}") from exc
        if faces is None:
            return np.empty((0, 15), dtype=np.float32)
        faces = np.asarray(faces, dtype=np.float32).reshape(-1, 15)
        if faces.shape[0] == 0:
            return faces
        # Lọc bỏ box quá nhỏ / điểm tin cậy thấp (phòng trường hợp model trả về rác).
        mask = (
            (faces[:, 2] >= 12)
            & (faces[:, 3] >= 12)
            & (faces[:, 14] >= self.detect_threshold - 1e-4)
        )
        return faces[mask]

    # ------------------------------------------------------------- embedding
    def embed(self, frame_bgr: np.ndarray, face_row: np.ndarray) -> np.ndarray:
        """Căn chỉnh khuôn mặt và trả về vector đặc trưng 128 chiều đã chuẩn hoá L2."""
        try:
            aligned = self._recognizer.alignCrop(frame_bgr, np.asarray(face_row, dtype=np.float32))
            if aligned is None or aligned.size == 0:
                raise FaceEngineError("Không căn chỉnh được khuôn mặt.")
            feature = self._recognizer.feature(aligned)
        except cv2.error as exc:
            raise FaceEngineError(f"Lỗi trích xuất đặc trưng khuôn mặt: {exc}") from exc
        vector = np.asarray(feature, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if vector.size == 0 or norm < 1e-6:
            raise FaceEngineError("Không trích xuất được đặc trưng khuôn mặt.")
        return vector / norm

    def best_match(
        self,
        query: np.ndarray,
        known: Sequence[object],
        match_threshold: float | None = None,
    ) -> tuple[object | None, float]:
        """So khớp cosine với danh sách Person; trả về (person khớp nhất | None, điểm số)."""
        threshold = self.match_threshold if match_threshold is None else float(match_threshold)
        if not known:
            return None, 0.0
        query_vec = np.asarray(query, dtype=np.float32).reshape(-1)
        qn = float(np.linalg.norm(query_vec))
        if qn < 1e-6:
            return None, 0.0
        query_vec = query_vec / qn
        dim = query_vec.shape[0]
        valid = []
        vectors = []
        for person in known:
            emb = np.asarray(getattr(person, "embedding", None), dtype=np.float32).reshape(-1)
            if emb.shape[0] != dim:
                continue
            n = float(np.linalg.norm(emb))
            if n < 1e-6:
                continue
            valid.append(person)
            vectors.append(emb / n)
        if not valid:
            return None, 0.0
        matrix = np.stack(vectors).astype(np.float32)
        sims = matrix @ query_vec
        idx = int(np.argmax(sims))
        score = float(sims[idx])
        if score >= threshold:
            return valid[idx], score
        return None, score
