"""Tài khoản quản trị cố định của FaceGate.

Chỉ quản trị viên (đăng nhập bằng tài khoản bên dưới) mới được xem
**Danh sách** người dùng và **Cài đặt** (cấu hình API, camera...).
Phiên đăng nhập chỉ lưu trong bộ nhớ: khởi động lại ứng dụng sẽ tự đăng xuất.
"""

from __future__ import annotations

import hmac

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "010605"


def verify_admin_credentials(username: str, password: str) -> bool:
    """Trả về True nếu đúng cặp tài khoản/mật khẩu quản trị cố định."""
    user = str(username or "").strip()
    pwd = str(password or "")
    user_ok = hmac.compare_digest(user.encode("utf-8"), ADMIN_USERNAME.encode("utf-8"))
    pwd_ok = hmac.compare_digest(pwd.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
    return bool(user_ok and pwd_ok)
