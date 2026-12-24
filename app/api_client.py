"""Gọi Auth API cùng máy (GymManagement Auth API) để xác thực học viên.

Hợp đồng với ứng dụng Auth API:
- ``GET http://127.0.0.1:5088/api/health``
  -> ``{"status": "ok", "service": "GymManagement Auth API", "port": 5088}``
- ``POST http://127.0.0.1:5088/api/verify``
  Body: ``{"name": "Nguyễn Văn An", "phone_number": "0901234567"}``
  - HTTP 200 + JSON boolean ``true``  -> tìm thấy học viên, gói còn hiệu lực.
  - HTTP 200 + JSON boolean ``false`` -> không tìm thấy học viên / gói hết hạn.
  - HTTP 400/405/500 kèm ``{"error": "..."}`` -> lỗi khi xác minh.

Nếu cổng 5088 đã bị chiếm, Auth API lắng nghe lần lượt ở 5089..5098. Ứng dụng
tự dò cổng bằng ``/api/health`` trước mỗi lần xác thực (ưu tiên cổng vừa dùng),
không cần cấu hình URL/header. Chỉ kết nối loopback ``127.0.0.1`` và bỏ qua
proxy hệ thống để request luôn đi trực tiếp trong máy.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass

from PySide6.QtCore import QThread, Signal

API_HOST = "127.0.0.1"
API_DEFAULT_PORT = 5088
API_FALLBACK_PORTS: tuple[int, ...] = tuple(range(5089, 5099))
#: Thứ tự dò cổng: 5088 trước, sau đó 5089..5098.
API_PORTS: tuple[int, ...] = (API_DEFAULT_PORT,) + API_FALLBACK_PORTS
API_VERIFY_PATH = "/api/verify"
API_HEALTH_PATH = "/api/health"
API_SERVICE_NAME = "GymManagement Auth API"
API_USER_AGENT = "FaceGate/1.0"
API_HEALTH_TIMEOUT_SEC = 0.5
API_VERIFY_TIMEOUT_SEC = 10.0

OUTCOME_VERIFIED = "verified"      # Auth API trả về true
OUTCOME_UNVERIFIED = "unverified"  # Auth API trả về false
OUTCOME_ERROR = "error"            # Không gọi được / lỗi HTTP / phản hồi sai

UNVERIFIED_MESSAGE = "Không tìm thấy học viên hoặc gói đăng ký đã hết hạn."

_HTTP_FALLBACK_MESSAGES: dict[int, str] = {
    400: "Yêu cầu không hợp lệ.",
    404: "Không tìm thấy endpoint /api/verify.",
    405: "Phương thức không được hỗ trợ (cần POST).",
    500: "Lỗi xử lý phía Auth API.",
}

# Bỏ qua proxy hệ thống: Auth API luôn nằm cùng máy, chỉ gọi qua loopback.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass(frozen=True)
class VerifyResult:
    """Kết quả một lần gọi Auth API."""

    outcome: str
    detail: str
    http_status: int | None = None
    port: int | None = None

    @property
    def verified(self) -> bool:
        return self.outcome == OUTCOME_VERIFIED

    @property
    def unverified(self) -> bool:
        return self.outcome == OUTCOME_UNVERIFIED

    @property
    def error(self) -> bool:
        return self.outcome == OUTCOME_ERROR


def format_api_ports(ports=API_PORTS) -> str:
    """Định dạng danh sách cổng: (5088, 5089..5098) -> '5088–5098'."""
    values = tuple(int(port) for port in ports)
    if not values:
        return ""
    if len(values) > 1 and values == tuple(range(values[0], values[0] + len(values))):
        return f"{values[0]}–{values[-1]}"
    return ", ".join(str(port) for port in values)


def api_health_url(port: int = API_DEFAULT_PORT, host: str = API_HOST) -> str:
    return f"http://{host}:{int(port)}{API_HEALTH_PATH}"


def api_verify_url(port: int = API_DEFAULT_PORT, host: str = API_HOST) -> str:
    return f"http://{host}:{int(port)}{API_VERIFY_PATH}"


def build_verify_payload(name: str, phone: str) -> dict[str, str]:
    """Body gửi Auth API: đúng 2 trường name và phone_number."""
    return {"name": name, "phone_number": phone}


def _shorten(text, limit: int) -> str:
    compact = " ".join(str(text).split())
    if len(compact) > limit:
        return compact[: limit - 1] + "…"
    return compact


def _error_message_from_body(text: str) -> tuple[str, str]:
    """Tách (error, detail) từ body lỗi JSON; body không phải JSON thì trả về nguyên văn."""
    if not text:
        return "", ""
    try:
        data = json.loads(text)
    except ValueError:
        return _shorten(text, 180), ""
    if not isinstance(data, dict):
        return _shorten(text, 180), ""
    message = data.get("error")
    message = message.strip() if isinstance(message, str) else ""
    detail = data.get("detail")
    if isinstance(detail, str):
        detail = detail.strip()
    elif detail in (None, ""):
        detail = ""
    else:
        detail = str(detail)
    if not message:
        message = _shorten(text, 180)
    return message, detail


def classify_verify_response(
    status: int, body: str, port: int | None = None, host: str = API_HOST
) -> VerifyResult:
    """Chuyển (HTTP status, body) của ``POST /api/verify`` thành :class:`VerifyResult`."""
    status = int(status)
    text = (body or "").strip()
    prefix = f"{host}:{port} · " if port is not None else ""

    if status == 200:
        try:
            data = json.loads(text)
        except ValueError:
            snippet = _shorten(text, 100) if text else "rỗng"
            return VerifyResult(
                OUTCOME_ERROR,
                f"{prefix}HTTP 200 · Phản hồi không phải JSON hợp lệ: {snippet}",
                http_status=200,
                port=port,
            )
        if isinstance(data, bool):
            if data:
                return VerifyResult(
                    OUTCOME_VERIFIED, f"{prefix}HTTP 200 · true", http_status=200, port=port
                )
            return VerifyResult(
                OUTCOME_UNVERIFIED, f"{prefix}HTTP 200 · false", http_status=200, port=port
            )
        snippet = _shorten(text, 100) if text else "rỗng"
        return VerifyResult(
            OUTCOME_ERROR,
            f"{prefix}HTTP 200 · Phản hồi không hợp lệ (cần true/false): {snippet}",
            http_status=200,
            port=port,
        )

    message, detail = _error_message_from_body(text)
    if not message:
        message = _HTTP_FALLBACK_MESSAGES.get(status, f"Lỗi HTTP {status}.")
    combined = f"{prefix}HTTP {status} · {_shorten(message, 180)}"
    if detail:
        combined += f" ({_shorten(detail, 160)})"
    return VerifyResult(OUTCOME_ERROR, combined, http_status=status, port=port)


def check_api_health(
    port: int, timeout: float = API_HEALTH_TIMEOUT_SEC, host: str = API_HOST
) -> bool:
    """True nếu ``GET /api/health`` tại cổng này đúng là GymManagement Auth API."""
    request = urllib.request.Request(
        api_health_url(port, host),
        headers={"Accept": "application/json", "User-Agent": API_USER_AGENT},
        method="GET",
    )
    try:
        with _OPENER.open(request, timeout=float(timeout)) as response:
            status = int(getattr(response, "status", None) or response.getcode())
            if status != 200:
                return False
            raw = response.read(2048)
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001 - mọi lỗi dò cổng đều coi như không tìm thấy
        return False
    return (
        isinstance(data, dict)
        and data.get("status") == "ok"
        and data.get("service") == API_SERVICE_NAME
    )


def discover_api_port(
    host: str = API_HOST,
    ports=API_PORTS,
    timeout: float = API_HEALTH_TIMEOUT_SEC,
    preferred_port: int | None = None,
) -> int | None:
    """Tìm cổng đang chạy Auth API; thử ``preferred_port`` trước rồi theo thứ tự."""
    candidates = [int(port) for port in ports]
    if preferred_port in candidates:
        candidates.remove(preferred_port)
        candidates.insert(0, preferred_port)
    for port in candidates:
        if check_api_health(port, timeout=timeout, host=host):
            return port
    return None


def verify_on_port(
    port: int,
    name: str,
    phone: str,
    timeout: float = API_VERIFY_TIMEOUT_SEC,
    host: str = API_HOST,
) -> VerifyResult:
    """Gọi ``POST /api/verify`` trên đúng một cổng đã biết (không dò lại)."""
    data = json.dumps(build_verify_payload(name, phone), ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        api_verify_url(port, host),
        data=data,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": API_USER_AGENT,
        },
        method="POST",
    )
    base = f"{host}:{int(port)}"
    try:
        with _OPENER.open(request, timeout=float(timeout)) as response:
            status = int(getattr(response, "status", None) or response.getcode())
            raw = response.read(8192)
        body = raw.decode("utf-8", "replace") if raw else ""
        return classify_verify_response(status, body, port=int(port), host=host)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            raw = exc.read(8192)
            body = raw.decode("utf-8", "replace") if raw else ""
        except Exception:  # noqa: BLE001 - chỉ để lấy nội dung lỗi
            body = ""
        return classify_verify_response(int(exc.code), body, port=int(port), host=host)
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return VerifyResult(
                OUTCOME_ERROR,
                f"{base} · Quá thời gian chờ ({float(timeout):g}s)",
                port=int(port),
            )
        return VerifyResult(
            OUTCOME_ERROR,
            f"{base} · Không kết nối được: {_shorten(reason, 140)}",
            port=int(port),
        )
    except (TimeoutError, socket.timeout):
        return VerifyResult(
            OUTCOME_ERROR,
            f"{base} · Quá thời gian chờ ({float(timeout):g}s)",
            port=int(port),
        )
    except Exception as exc:  # noqa: BLE001 - không để thread chết im lặng
        return VerifyResult(
            OUTCOME_ERROR,
            f"{base} · Lỗi gọi Auth API: {_shorten(exc, 140)}",
            port=int(port),
        )


class AuthApiClient:
    """Client gọi Auth API cùng máy, tự dò cổng 5088 -> 5089..5098.

    Giữ lại cổng vừa dùng để lần sau thử trước; nếu cổng đó không còn phản hồi
    đúng ``/api/health`` thì tự dò lại toàn bộ danh sách.
    """

    def __init__(
        self,
        host: str = API_HOST,
        ports=API_PORTS,
        health_timeout: float = API_HEALTH_TIMEOUT_SEC,
        request_timeout: float = API_VERIFY_TIMEOUT_SEC,
    ):
        self.host = host
        self.ports: tuple[int, ...] = tuple(int(port) for port in ports)
        self.health_timeout = float(health_timeout)
        self.request_timeout = float(request_timeout)
        self._last_port: int | None = None

    @property
    def last_port(self) -> int | None:
        return self._last_port

    def discover(self) -> int | None:
        port = discover_api_port(
            host=self.host,
            ports=self.ports,
            timeout=self.health_timeout,
            preferred_port=self._last_port,
        )
        if port is not None:
            self._last_port = port
        return port

    def no_server_message(self) -> str:
        return (
            f"Không tìm thấy {API_SERVICE_NAME} tại {self.host} "
            f"(đã thử cổng {format_api_ports(self.ports)})."
        )

    def verify(self, name: str, phone: str) -> VerifyResult:
        """Dò cổng rồi gọi ``POST /api/verify``; không bao giờ raise ra ngoài."""
        port = self.discover()
        if port is None:
            return VerifyResult(OUTCOME_ERROR, self.no_server_message())
        return verify_on_port(
            port, name, phone, timeout=self.request_timeout, host=self.host
        )


class AuthVerifyWorker(QThread):
    """Thread gọi Auth API cho 1 học viên; phát ``done(VerifyResult)``."""

    done = Signal(object)

    def __init__(
        self,
        name: str,
        phone: str,
        client: AuthApiClient | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._name = name
        self._phone = phone
        self._client = client or AuthApiClient()

    def run(self) -> None:
        try:
            result = self._client.verify(self._name, self._phone)
        except Exception as exc:  # noqa: BLE001 - không để thread chết im lặng
            result = VerifyResult(OUTCOME_ERROR, f"Lỗi gọi Auth API: {_shorten(exc, 140)}")
        self.done.emit(result)
