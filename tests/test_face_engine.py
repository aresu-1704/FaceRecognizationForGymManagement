"""Test model YuNet + SFace thật (tự bỏ qua nếu thiếu ảnh mẫu).

Cách chạy có test nhận diện:
    FACEGATE_TEST_FIXTURES=/duong/dan/chua/lena.jpg,va/messi.jpg python -m unittest
(Thư mục cần có lena.jpg và messi.jpg, ví dụ tải từ
 https://raw.githubusercontent.com/opencv/opencv/master/samples/data/lena.jpg và messi5.jpg.)
"""

import os
import unittest
from dataclasses import dataclass

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np

from app.config import SFACE_MODEL, YUNET_MODEL
from app.face_engine import FaceEngine, FaceEngineError
from app.paths import resource_dir
from tests._helpers import load_images

_DETECTOR = resource_dir() / "assets" / "models" / YUNET_MODEL
_RECOGNIZER = resource_dir() / "assets" / "models" / SFACE_MODEL


@dataclass
class _DummyPerson:
    id: int
    full_name: str
    embedding: np.ndarray


class FaceEngineErrorTests(unittest.TestCase):
    def test_missing_model_raises(self):
        with self.assertRaises(FaceEngineError):
            FaceEngine("/khong/ton/tai/yunet.onnx", _RECOGNIZER)
        with self.assertRaises(FaceEngineError):
            FaceEngine(_DETECTOR, "/khong/ton/tai/sface.onnx")

    def test_best_match_empty_known(self):
        engine = FaceEngine(_DETECTOR, _RECOGNIZER)
        person, score = engine.best_match(np.ones(128, dtype=np.float32), [])
        self.assertIsNone(person)
        self.assertEqual(score, 0.0)


class FaceEngineWithImagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = load_images()
        if cls.images is None:
            raise unittest.SkipTest("Thiếu ảnh mẫu lena.jpg/messi.jpg (đặt trong tests/fixtures hoặc FACEGATE_TEST_FIXTURES)")
        cls.engine = FaceEngine(_DETECTOR, _RECOGNIZER)
        lena_faces = cls.engine.detect(cls.images["lena"])
        messi_faces = cls.engine.detect(cls.images["messi_big"])
        cls.lena_face = max(lena_faces, key=lambda f: f[2] * f[3])
        cls.messi_face = max(messi_faces, key=lambda f: f[2] * f[3])
        cls.lena_emb = cls.engine.embed(cls.images["lena"], cls.lena_face)
        cls.messi_emb = cls.engine.embed(cls.images["messi_big"], cls.messi_face)

    def test_detects_single_faces(self):
        self.assertEqual(len(self.engine.detect(self.images["lena"])), 1)
        self.assertEqual(len(self.engine.detect(self.images["messi_big"])), 1)
        self.assertEqual(len(self.engine.detect(self.images["blank"])), 0)

    def test_detects_multiple_faces(self):
        self.assertEqual(len(self.engine.detect(self.images["group"])), 2)

    def test_embedding_normalized_float32(self):
        for emb in (self.lena_emb, self.messi_emb):
            self.assertEqual(emb.shape, (128,))
            self.assertEqual(emb.dtype, np.float32)
            self.assertAlmostEqual(float(np.linalg.norm(emb)), 1.0, places=4)

    def test_self_match_and_cross_match(self):
        person = _DummyPerson(1, "Nguyễn Văn An", self.lena_emb)
        matched, score = self.engine.best_match(self.lena_emb, [person])
        self.assertIsNotNone(matched)
        self.assertEqual(matched.id, 1)
        self.assertGreater(score, 0.99)

        matched, score = self.engine.best_match(self.messi_emb, [person])
        self.assertIsNone(matched)
        self.assertLess(score, 0.363)

    def test_threshold_is_respected(self):
        person = _DummyPerson(1, "Nguyễn Văn An", self.lena_emb)
        strict = FaceEngine(_DETECTOR, _RECOGNIZER, match_threshold=0.9999)
        # vector hơi lệch -> cosine < 0.9999
        noisy = self.lena_emb + 0.05 * self.messi_emb
        matched, score = strict.best_match(noisy, [person])
        self.assertIsNone(matched)
        self.assertLess(score, 0.9999)

    def test_embed_deterministic_after_normalization(self):
        again = self.engine.embed(self.images["lena"], self.lena_face)
        np.testing.assert_allclose(again, self.lena_emb, atol=1e-5)


if __name__ == "__main__":
    unittest.main()
