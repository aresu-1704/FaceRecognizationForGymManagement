"""Hàm dùng chung cho test: nạp ảnh mẫu (nếu có) và tạo ảnh tổng hợp."""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import numpy as np


def fixture_dir() -> Path | None:
    """Thư mục chứa lena.jpg + messi.jpg cho test nhận diện (không bắt buộc)."""
    candidates: list[Path] = []
    env = os.environ.get("FACEGATE_TEST_FIXTURES", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(Path(__file__).resolve().parent / "fixtures")
    for folder in candidates:
        if (folder / "lena.jpg").is_file() and (folder / "messi.jpg").is_file():
            return folder
    return None


def load_images() -> dict[str, np.ndarray] | None:
    folder = fixture_dir()
    if folder is None:
        return None
    lena = cv2.imread(str(folder / "lena.jpg"))
    messi = cv2.imread(str(folder / "messi.jpg"))
    if lena is None or messi is None:
        return None
    height = min(lena.shape[0], messi.shape[0])
    lena_s = cv2.resize(lena, (int(lena.shape[1] * height / lena.shape[0]), height))
    messi_s = cv2.resize(messi, (int(messi.shape[1] * height / messi.shape[0]), height))
    messi_big = cv2.resize(messi, None, fx=5.0, fy=5.0, interpolation=cv2.INTER_CUBIC)
    return {
        "lena": lena,
        "messi": messi,
        "messi_big": messi_big,  # đủ lớn để vượt ngưỡng kích thước khi đăng ký
        "group": np.hstack([lena_s, messi_s]),
        "blank": np.zeros_like(lena),
    }
