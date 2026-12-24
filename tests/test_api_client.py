import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from app.api_client import (
    API_DEFAULT_PORT,
    API_FALLBACK_PORTS,
    API_HEALTH_PATH,
    API_HEALTH_TIMEOUT_SEC,
    API_HOST,
    API_PORTS,
    API_SERVICE_NAME,
    API_VERIFY_PATH,
    API_VERIFY_TIMEOUT_SEC,
    OUTCOME_ERROR,
    OUTCOME_UNVERIFIED,
    OUTCOME_VERIFIED,
    AuthApiClient,
    VerifyResult,
    api_health_url,
    api_verify_url,
    build_verify_payload,
    check_api_health,
    classify_verify_response,
    discover_api_port,
    format_api_ports,
)

SERVICE = "GymManagement Auth API"


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class _AuthHandler(BaseHTTPRequestHandler):
    """Auth API giả lập đúng hợp đồng /api/health + /api/verify."""

    received: list[dict] = []
    slow_delay = 0.6

    def do_GET(self):  # noqa: N802 - API http.server
        port = self.server.server_address[1]
        if self.path == API_HEALTH_PATH:
            self._send_json(
                200,
                {"status": "ok", "service": SERVICE, "port": port},
            )
        elif self.path == "/api/health-wrong-service":
            self._send_json(200, {"status": "ok", "service": "Other App", "port": port})
        elif self.path == "/api/health-bad-status":
            self._send_json(200, {"status": "down", "service": SERVICE, "port": port})
        elif self.path == "/api/health-http-error":
            self._send_json(500, {"status": "ok", "service": SERVICE, "port": port})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802 - API http.server
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            payload = None
        type(self).received.append(
            {
                "path": self.path,
                "method": "POST",
                "headers": {key.lower(): value for key, value in self.headers.items()},
                "raw": raw,
                "json": payload,
            }
        )
        if self.path != API_VERIFY_PATH:
            self._send_json(404, {"error": "not found"})
            return
        phone = payload.get("phone_number") if isinstance(payload, dict) else None
        if phone == "0900000000":
            self._send_raw(200, b"true")
        elif phone == "0900000001":
            self._send_raw(200, b"false")
        elif phone == "0900000400":
            self._send_json(
                400,
                {"error": "Thiếu trường phone_number.", "fields": ["name", "phone_number"]},
            )
        elif phone == "0900000401":
            self._send_json(400, {"error": "JSON không hợp lệ."})
        elif phone == "0900000405":
            self._send_json(405, {"error": "Phương thức không được hỗ trợ."})
        elif phone == "0900000500":
            self._send_json(
                500,
                {"error": "Không thể xác minh dữ liệu học viên.", "detail": "database is locked"},
            )
        elif phone == "0900000502":
            self._send_raw(502, b"Bad Gateway")
        elif phone == "0900000200":
            self._send_json(200, {"ok": True})
        elif phone == "0900000999":
            self._send_raw(200, b"not json")
        elif phone == "0900000002":
            self._send_raw(200, b'"true"')
        elif phone == "0900000099":
            time.sleep(type(self).slow_delay)
            self._send_raw(200, b"true")
        else:
            self._send_json(404, {"error": "Không tìm thấy học viên."})

    def _send_raw(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, data) -> None:
        self._send_raw(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def log_message(self, *args):  # noqa: D102 - tắt log test
        pass


class _ForeignHandler(BaseHTTPRequestHandler):
    """Một dịch vụ khác chiếm cổng (health không đúng service)."""

    def do_GET(self):  # noqa: N802
        if self.path == API_HEALTH_PATH:
            body = json.dumps(
                {"status": "ok", "service": "Some Other App", "port": self.server.server_address[1]}
            ).encode("utf-8")
            self.send_response(200)
        else:
            body = b'{"error": "not found"}'
            self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        body = b'{"error": "not found"}'
        self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # noqa: D102
        pass


class _ServerMixin:
    def _start(self, handler) -> tuple[ThreadingHTTPServer, int]:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        self._servers.append(server)
        return server, int(server.server_address[1])

    def _stop(self, server: ThreadingHTTPServer) -> None:
        server.shutdown()
        server.server_close()
        if server in self._servers:
            self._servers.remove(server)

    def setUp(self):
        self._servers: list[ThreadingHTTPServer] = []
        _AuthHandler.received.clear()
        _AuthHandler.slow_delay = 0.6

    def tearDown(self):
        for server in list(self._servers):
            server.shutdown()
            server.server_close()
        self._servers.clear()


class ConstantsAndPayloadTests(unittest.TestCase):
    def test_default_loopback_ports_and_paths(self):
        self.assertEqual(API_HOST, "127.0.0.1")
        self.assertEqual(API_DEFAULT_PORT, 5088)
        self.assertEqual(API_FALLBACK_PORTS, tuple(range(5089, 5099)))
        self.assertEqual(API_PORTS, tuple(range(5088, 5099)))
        self.assertEqual(len(API_PORTS), 11)
        self.assertEqual(API_VERIFY_PATH, "/api/verify")
        self.assertEqual(API_HEALTH_PATH, "/api/health")
        self.assertEqual(API_SERVICE_NAME, "GymManagement Auth API")
        self.assertGreater(API_HEALTH_TIMEOUT_SEC, 0)
        self.assertGreater(API_VERIFY_TIMEOUT_SEC, 0)
        self.assertEqual(API_VERIFY_TIMEOUT_SEC, 10.0)

    def test_urls_always_loopback(self):
        self.assertEqual(api_verify_url(), "http://127.0.0.1:5088/api/verify")
        self.assertEqual(api_health_url(5098), "http://127.0.0.1:5098/api/health")
        client = AuthApiClient()
        self.assertEqual(client.host, "127.0.0.1")
        self.assertEqual(client.ports, tuple(range(5088, 5099)))

    def test_format_api_ports(self):
        self.assertEqual(format_api_ports(), "5088–5098")
        self.assertEqual(format_api_ports((5088,)), "5088")
        self.assertEqual(format_api_ports((5088, 5089, 5090)), "5088–5090")
        self.assertEqual(format_api_ports((5088, 5090)), "5088, 5090")

    def test_payload_has_exact_contract_fields(self):
        payload = build_verify_payload("Nguyễn Văn An", "0901234567")
        self.assertEqual(payload, {"name": "Nguyễn Văn An", "phone_number": "0901234567"})
        self.assertEqual(list(payload.keys()), ["name", "phone_number"])
        self.assertNotIn("phone", payload)
        self.assertNotIn("event", payload)


class ClassifyVerifyResponseTests(unittest.TestCase):
    def test_http_200_true_is_verified(self):
        for body in ("true", " true\n", "  true  "):
            with self.subTest(body=body):
                result = classify_verify_response(200, body, port=5088)
                self.assertIsInstance(result, VerifyResult)
                self.assertEqual(result.outcome, OUTCOME_VERIFIED)
                self.assertTrue(result.verified)
                self.assertFalse(result.unverified)
                self.assertFalse(result.error)
                self.assertEqual(result.http_status, 200)
                self.assertEqual(result.port, 5088)
                self.assertEqual(result.detail, "127.0.0.1:5088 · HTTP 200 · true")

    def test_http_200_false_is_unverified(self):
        result = classify_verify_response(200, "false", port=5089)
        self.assertEqual(result.outcome, OUTCOME_UNVERIFIED)
        self.assertTrue(result.unverified)
        self.assertFalse(result.verified)
        self.assertFalse(result.error)
        self.assertEqual(result.detail, "127.0.0.1:5089 · HTTP 200 · false")

    def test_http_200_non_boolean_is_error(self):
        for body, needle in (
            ("1", "không hợp lệ"),
            ("0", "không hợp lệ"),
            ('"true"', "không hợp lệ"),
            ('{"success": true}', "không hợp lệ"),
            ('{"verified": true}', "không hợp lệ"),
            ("[]", "không hợp lệ"),
            ("null", "không hợp lệ"),
            ("", "không phải JSON hợp lệ"),
            ("not json", "không phải JSON hợp lệ"),
            ("{broken", "không phải JSON hợp lệ"),
        ):
            with self.subTest(body=body):
                result = classify_verify_response(200, body, port=5088)
                self.assertEqual(result.outcome, OUTCOME_ERROR)
                self.assertTrue(result.error)
                self.assertEqual(result.http_status, 200)
                self.assertIn("HTTP 200", result.detail)
                self.assertIn(needle, result.detail)

    def test_contract_error_bodies(self):
        missing = classify_verify_response(
            400,
            '{"error":"Thiếu trường phone_number.","fields":["name","phone_number"]}',
            port=5088,
        )
        self.assertEqual(missing.outcome, OUTCOME_ERROR)
        self.assertEqual(missing.http_status, 400)
        self.assertIn("127.0.0.1:5088 · HTTP 400", missing.detail)
        self.assertIn("Thiếu trường phone_number.", missing.detail)

        invalid_json = classify_verify_response(400, '{"error": "JSON không hợp lệ."}')
        self.assertEqual(invalid_json.outcome, OUTCOME_ERROR)
        self.assertIn("HTTP 400", invalid_json.detail)
        self.assertIn("JSON không hợp lệ.", invalid_json.detail)

        server_error = classify_verify_response(
            500,
            '{"error":"Không thể xác minh dữ liệu học viên.","detail":"database is locked"}',
            port=5098,
        )
        self.assertEqual(server_error.outcome, OUTCOME_ERROR)
        self.assertEqual(server_error.http_status, 500)
        self.assertEqual(server_error.port, 5098)
        self.assertIn("HTTP 500", server_error.detail)
        self.assertIn("Không thể xác minh dữ liệu học viên.", server_error.detail)
        self.assertIn("database is locked", server_error.detail)

    def test_405_and_non_json_error_bodies(self):
        wrong_method = classify_verify_response(405, '{"error": "Phương thức không được hỗ trợ."}')
        self.assertEqual(wrong_method.outcome, OUTCOME_ERROR)
        self.assertIn("HTTP 405", wrong_method.detail)
        self.assertIn("Phương thức không được hỗ trợ.", wrong_method.detail)

        empty = classify_verify_response(405, "")
        self.assertEqual(empty.outcome, OUTCOME_ERROR)
        self.assertIn("HTTP 405", empty.detail)
        self.assertIn("POST", empty.detail)

        gateway = classify_verify_response(502, "Bad Gateway")
        self.assertEqual(gateway.outcome, OUTCOME_ERROR)
        self.assertIn("HTTP 502", gateway.detail)
        self.assertIn("Bad Gateway", gateway.detail)


class HealthAndDiscoveryTests(_ServerMixin, unittest.TestCase):
    def test_health_checks_service_identity(self):
        _, auth_port = self._start(_AuthHandler)
        _, foreign_port = self._start(_ForeignHandler)
        closed_port = _free_port()

        self.assertTrue(check_api_health(auth_port, timeout=1.0))
        self.assertFalse(check_api_health(foreign_port, timeout=1.0))
        self.assertFalse(check_api_health(closed_port, timeout=0.5))

    def test_discover_skips_closed_and_foreign_ports(self):
        _, foreign_port = self._start(_ForeignHandler)
        _, auth_port = self._start(_AuthHandler)
        closed_port = _free_port()

        port = discover_api_port(
            ports=(closed_port, foreign_port, auth_port), timeout=0.5
        )
        self.assertEqual(port, auth_port)
        self.assertIsNone(discover_api_port(ports=(closed_port, foreign_port), timeout=0.5))

    def test_discover_respects_port_order_and_preferred_port(self):
        _, first_port = self._start(_AuthHandler)
        _, second_port = self._start(_AuthHandler)
        ports = (first_port, second_port)

        self.assertEqual(discover_api_port(ports=ports, timeout=1.0), first_port)
        self.assertEqual(
            discover_api_port(ports=ports, timeout=1.0, preferred_port=second_port),
            second_port,
        )
        # preferred_port không nằm trong danh sách -> vẫn dò theo thứ tự
        self.assertEqual(
            discover_api_port(
                ports=ports, timeout=1.0, preferred_port=API_DEFAULT_PORT
                if API_DEFAULT_PORT not in ports
                else _free_port(),
            ),
            first_port,
        )

    def test_client_no_server_returns_clear_error(self):
        closed_port = _free_port()
        client = AuthApiClient(
            ports=(closed_port,), health_timeout=0.2, request_timeout=1.0
        )
        result = client.verify("Nguyễn Văn An", "0901234567")
        self.assertEqual(result.outcome, OUTCOME_ERROR)
        self.assertIsNone(result.port)
        self.assertIn("Không tìm thấy GymManagement Auth API", result.detail)
        self.assertIn(str(closed_port), result.detail)
        self.assertIsNone(client.last_port)

    def test_client_falls_back_when_cached_port_stops(self):
        first_server, first_port = self._start(_AuthHandler)
        _, second_port = self._start(_AuthHandler)
        client = AuthApiClient(
            ports=(first_port, second_port), health_timeout=0.5, request_timeout=2.0
        )
        first = client.verify("Nguyễn Văn An", "0900000000")
        self.assertTrue(first.verified)
        self.assertEqual(first.port, first_port)
        self.assertEqual(client.last_port, first_port)

        # Cổng ưu tiên tắt -> tự dò lại và dùng cổng dự phòng.
        self._stop(first_server)
        second = client.verify("Nguyễn Văn An", "0900000000")
        self.assertTrue(second.verified)
        self.assertEqual(second.port, second_port)
        self.assertEqual(client.last_port, second_port)


class VerifyOnServerTests(_ServerMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        _, self.foreign_port = self._start(_ForeignHandler)
        _, self.auth_port = self._start(_AuthHandler)
        self.client = AuthApiClient(
            ports=(self.foreign_port, self.auth_port),
            health_timeout=0.5,
            request_timeout=2.0,
        )

    def test_verify_true_sends_exact_request_and_falls_back_port(self):
        result = self.client.verify("Nguyễn Văn An", "0900000000")
        self.assertTrue(result.verified, result)
        self.assertEqual(result.outcome, OUTCOME_VERIFIED)
        self.assertEqual(result.http_status, 200)
        self.assertEqual(result.port, self.auth_port)
        self.assertEqual(
            result.detail, f"127.0.0.1:{self.auth_port} · HTTP 200 · true"
        )
        self.assertEqual(self.client.last_port, self.auth_port)

        # Không gửi gì tới dịch vụ lạ ở cổng đầu tiên; chỉ POST /api/verify tới Auth API.
        self.assertEqual(len(_AuthHandler.received), 1)
        request = _AuthHandler.received[0]
        self.assertEqual(request["path"], "/api/verify")
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["json"], {"name": "Nguyễn Văn An", "phone_number": "0900000000"})
        self.assertEqual(list(request["json"].keys()), ["name", "phone_number"])
        self.assertIn("Nguyễn Văn An".encode("utf-8"), request["raw"])
        self.assertEqual(request["headers"].get("content-type"), "application/json")
        self.assertEqual(request["headers"].get("user-agent"), "FaceGate/1.0")
        self.assertNotIn("authorization", request["headers"])
        self.assertNotIn("x-api-key", request["headers"])

        # Lần gọi sau dùng lại cổng vừa tìm được (không cần dò lại cổng lạ).
        again = self.client.verify("Nguyễn Văn An", "0900000000")
        self.assertTrue(again.verified)
        self.assertEqual(len(_AuthHandler.received), 2)

    def test_verify_false_is_unverified(self):
        result = self.client.verify("Nguyễn Văn An", "0900000001")
        self.assertEqual(result.outcome, OUTCOME_UNVERIFIED)
        self.assertTrue(result.unverified)
        self.assertFalse(result.verified)
        self.assertEqual(result.http_status, 200)
        self.assertEqual(
            result.detail, f"127.0.0.1:{self.auth_port} · HTTP 200 · false"
        )
        sent = _AuthHandler.received[-1]["json"]
        self.assertEqual(sent["phone_number"], "0900000001")

    def test_verify_http_400_errors_carry_server_message(self):
        missing = self.client.verify("Nguyễn Văn An", "0900000400")
        self.assertEqual(missing.outcome, OUTCOME_ERROR)
        self.assertEqual(missing.http_status, 400)
        self.assertIn("HTTP 400", missing.detail)
        self.assertIn("Thiếu trường phone_number.", missing.detail)

        invalid = self.client.verify("Nguyễn Văn An", "0900000401")
        self.assertEqual(invalid.outcome, OUTCOME_ERROR)
        self.assertIn("JSON không hợp lệ.", invalid.detail)

    def test_verify_http_405_and_500_errors(self):
        wrong_method = self.client.verify("Nguyễn Văn An", "0900000405")
        self.assertEqual(wrong_method.outcome, OUTCOME_ERROR)
        self.assertEqual(wrong_method.http_status, 405)
        self.assertIn("HTTP 405", wrong_method.detail)
        self.assertIn("Phương thức không được hỗ trợ.", wrong_method.detail)

        server_error = self.client.verify("Nguyễn Văn An", "0900000500")
        self.assertEqual(server_error.outcome, OUTCOME_ERROR)
        self.assertEqual(server_error.http_status, 500)
        self.assertIn("HTTP 500", server_error.detail)
        self.assertIn("Không thể xác minh dữ liệu học viên.", server_error.detail)
        self.assertIn("database is locked", server_error.detail)

        plain = self.client.verify("Nguyễn Văn An", "0900000502")
        self.assertEqual(plain.outcome, OUTCOME_ERROR)
        self.assertEqual(plain.http_status, 502)
        self.assertIn("Bad Gateway", plain.detail)

    def test_verify_bad_200_bodies_are_errors_not_success(self):
        for phone, needle in (
            ("0900000200", "không hợp lệ"),
            ("0900000002", "không hợp lệ"),
            ("0900000999", "không phải JSON hợp lệ"),
        ):
            with self.subTest(phone=phone):
                result = self.client.verify("Nguyễn Văn An", phone)
                self.assertEqual(result.outcome, OUTCOME_ERROR)
                self.assertEqual(result.http_status, 200)
                self.assertIn(needle, result.detail)
                self.assertIn("HTTP 200", result.detail)

    def test_verify_timeout(self):
        client = AuthApiClient(
            ports=(self.auth_port,), health_timeout=0.5, request_timeout=0.15
        )
        result = client.verify("Nguyễn Văn An", "0900000099")
        self.assertEqual(result.outcome, OUTCOME_ERROR)
        self.assertEqual(result.port, self.auth_port)
        self.assertIn("Quá thời gian chờ", result.detail)
        self.assertIn("0.15", result.detail)

    def test_verify_result_detail_contains_endpoint(self):
        # Kết quả lỗi vẫn kèm host:cổng để admin đọc trong nhật ký gọi API.
        result = self.client.verify("Nguyễn Văn An", "0900000400")
        self.assertTrue(result.detail.startswith(f"127.0.0.1:{self.auth_port} · "))

    def test_url_parses_as_loopback_verify_endpoint(self):
        result = self.client.verify("Nguyễn Văn An", "0900000000")
        self.assertTrue(result.verified)
        parsed = urlparse(api_verify_url(result.port))
        self.assertEqual(parsed.hostname, "127.0.0.1")
        self.assertEqual(parsed.path, "/api/verify")


if __name__ == "__main__":
    unittest.main()
