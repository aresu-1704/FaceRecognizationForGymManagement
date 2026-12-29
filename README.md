# FaceGate – Ứng dụng nhận diện khuôn mặt cục bộ

Ứng dụng desktop (Windows) nhận diện khuôn mặt **hoàn toàn cục bộ** bằng camera, dùng
**YuNet** (phát hiện khuôn mặt) + **SFace** (so khớp khuôn mặt) của OpenCV, giao diện
tiếng Việt viết bằng PySide6, dữ liệu lưu trong SQLite.

- **Camera luôn bật, tự nhận diện khi có người (bản `v1.0.4-beta`)**: ngay khi mở ứng dụng, camera
  hoạt động liên tục trên màn hình chính ở chế độ giám sát nhẹ: chỉ đọc ảnh nhỏ khoảng 2–4 frame/giây
  để phát hiện chuyển động, **không chạy phát hiện khuôn mặt** khi chưa có người. Khi có người đi vào
  khung hình, ứng dụng tự bắt đầu một phiên nhận diện: đối chiếu khuôn mặt (ưu tiên khuôn mặt lớn nhất
  / gần camera nhất nếu có nhiều người) với CSDL cục bộ; nếu khớp thì gọi **Auth API cùng máy**
  (`POST http://127.0.0.1:5088/api/verify`, tự dò cổng `5088–5098`) và hiển thị kết quả xác thực.
  Không khớp / lỗi camera / CSDL trống → báo *Xác thực thất bại* hoặc *Người dùng không tồn tại* và
  **không** gọi Auth API. Sau khi có kết quả (hoặc hết thời gian chờ), ứng dụng tự trở về giám sát
  nhẹ; camera vẫn mở. Vẫn có thể nhấn `F9` để quét thủ công ngay lập tức.
- **Thêm người mới**: camera đã mở sẵn ở chế độ xem trước. Nhập họ tên + số điện thoại rồi bấm
  **Bắt đầu quét khuôn mặt** → quét khuôn mặt **một lần** → lưu vào CSDL cục bộ → trở về xem
  trước, camera **không tắt**.
- **Phân quyền quản trị**: chỉ khi đăng nhập admin (tài khoản cố định `admin` / mật khẩu `010605`)
  mới xem được **Danh sách** và **Cài đặt** (nhật ký gọi Auth API, camera, thư mục lưu dữ liệu
  sinh trắc). Khi chưa đăng nhập, hai mục này được **ẩn hẳn** khỏi sidebar. Phiên đăng nhập chỉ
  lưu trong bộ nhớ, mở lại ứng dụng phải đăng nhập lại.
- **Thư mục lưu dữ liệu sinh trắc**: admin có thể chọn thư mục chứa `facegate.db` trong **Cài đặt**
  (kể cả ổ đĩa rời/USB); khi đổi sang thư mục mới chưa có dữ liệu, dữ liệu hiện tại được sao chép
  sang và bản cũ vẫn giữ nguyên.
- **Icon ứng dụng chuẩn Windows**: `FaceGate.exe` nhúng sẵn icon nhiều kích thước (16–256 px);
  script `install_windows.bat` tạo shortcut Desktop/Start Menu trỏ icon trực tiếp vào `FaceGate.exe`
  để không bị mất icon.
- Không lưu ảnh gốc: chỉ lưu vector đặc trưng SFace 128 chiều (float32, đã chuẩn hoá L2) trong SQLite.

> **Quan trọng:** Bản `.exe` Windows **phải được build trên Windows** (hoặc trên GitHub Actions
> `windows-latest`). Từ macOS/Linux không thể tạo `.exe` Windows. Xem mục
> [Build bản Windows `.exe`](#build-bản-windows-exe).

---

## 1. Tính năng

| Trang | Chức năng |
|---|---|
| **Nhận diện** | **Camera ở phía trên** (chiếm toàn bộ chiều ngang); phía dưới là thẻ **KẾT QUẢ** (pill kết quả, avatar, họ tên/SĐT/độ khớp hoặc mô tả lỗi). Camera **luôn mở liên tục** ở chế độ giám sát chuyển động nhẹ (không detect khi rảnh); khi có người đi vào khung hình, ứng dụng **tự động** chạy một phiên nhận diện (hoặc nhấn **`F9`** để quét ngay). Nếu có nhiều khuôn mặt, ứng dụng xét khuôn mặt **lớn nhất (gần camera nhất)**. Khi khuôn mặt khớp 2 frame liên tiếp, ứng dụng gọi Auth API cùng máy `POST /api/verify` với `{name, phone_number}`. Auth API trả `true` → **Xác thực thành công** (pill *Xác thực thành công*, hiện họ tên, SĐT, độ khớp); trả `false` → **Xác thực thất bại** (pill *Không hợp lệ*); lỗi kết nối / HTTP / phản hồi sai → **Không xác thực được** kèm chi tiết (pill *Lỗi*). Không khớp dữ liệu sinh trắc hoặc CSDL trống → **Người dùng không tồn tại** (pill *Không tồn tại*); lỗi camera → **Xác thực thất bại** – *Vui lòng thử lại.* (pill *Thất bại*); tất cả đều **không** gọi Auth API. |
| **Thêm người** | Camera xem trước đã mở sẵn. Nhập họ tên + SĐT → bấm **Bắt đầu quét khuôn mặt** → quét khuôn mặt lớn nhất (rộng ≥ 120 px, ổn định 6 frame) → lưu hồ sơ → trở về xem trước, camera vẫn bật. Có kiểm tra dữ liệu nhập, chặn trùng số điện thoại, cho hủy giữa chừng (`Hủy quét` / `Esc`) mà không tắt camera. |
| **Danh sách** *(chỉ admin)* | **Ẩn khỏi sidebar khi chưa đăng nhập** (nếu gọi thẳng vẫn yêu cầu đăng nhập quản trị). Xem/tìm kiếm người dùng (không phân biệt hoa thường & dấu tiếng Việt), xóa người dùng (có xác nhận). |
| **Nhật ký** | Lịch sử đăng ký & nhận diện (tối đa 200 sự kiện gần nhất): thời gian, hoạt động, kết quả, họ tên, SĐT, độ khớp, trạng thái gọi Auth API (*Hợp lệ* / *Không hợp lệ* / *Lỗi API* / *Đang gọi…*; `—` nếu không gọi API). Có thể xóa nhật ký. |
| **Cài đặt** *(chỉ admin)* | **Ẩn khỏi sidebar khi chưa đăng nhập** (nếu gọi thẳng vẫn yêu cầu đăng nhập quản trị). Xem **Nhật ký gọi Auth API** (thời gian, họ tên, SĐT, kết quả, chi tiết; nút Làm mới) và thông tin kết nối tự động; cấu hình chỉ số camera, thời gian chờ khuôn mặt lạ, ngưỡng khớp; chọn **thư mục lưu dữ liệu sinh trắc** (ô đường dẫn + **Chọn thư mục…** + **Mở thư mục dữ liệu**). Lưu vào `config.json`. Không có cấu hình URL/header/timeout API thủ công. |
| **Quản trị** | Thẻ **QUẢN TRỊ** ở sidebar: **Đăng nhập quản trị** / **Đăng xuất**. Tài khoản cố định `admin` / `010605`. |

Giao diện được tinh gọn: bỏ các đoạn giới thiệu, khẩu hiệu, mô tả dài và thẻ hướng dẫn không cần thiết;
chỉ giữ tiêu đề trang, điều khiển, trạng thái và kết quả. Toàn bộ giao diện hiển thị trên **một màn hình
chính** duy nhất (không còn cửa sổ màn hình phụ).

---

## 2. Cấu trúc thư mục

```
FaceRecognization/
├── run.py                         # Điểm chạy: python run.py
├── requirements.txt               # Thư viện chạy
├── requirements-build.txt         # Thư viện chạy + PyInstaller (chỉ khi build)
├── FaceGate.spec                  # Cấu hình PyInstaller (onefile, nhúng models + icons)
├── build_windows.bat              # Script build .exe trên Windows (nhấp đúp hoặc chạy cmd)
├── install_windows.bat            # Cài FaceGate.exe + tạo shortcut Desktop/Start Menu có icon
├── .github/workflows/build-windows.yml  # CI build .exe trên GitHub Actions
├── app/
│   ├── main.py                    # Khởi tạo QApplication + theme + excepthook
│   ├── auth.py                    # Tài khoản quản trị cố định (admin / 010605) + kiểm tra
│   ├── paths.py                   # Đường dẫn tài nguyên (assets), thư mục dữ liệu & thư mục lưu CSDL
│   ├── config.py                  # AppConfig (camera, thời gian chờ khuôn mặt lạ, ngưỡng khớp, storage_dir), đọc/ghi config.json
│   ├── database.py                # SQLite: bảng people, events (kèm trạng thái gọi Auth API) + copy_database
│   ├── face_engine.py             # Bọc OpenCV FaceDetectorYN (YuNet) + FaceRecognizerSF (SFace)
│   ├── camera_worker.py           # QThread camera liên tục: giám sát chuyển động / tự nhận diện / F9 / quét đăng ký
│   ├── api_client.py              # Auth API cùng máy: tự dò cổng 5088–5098, POST /api/verify (QThread)
│   ├── assets.py                  # Nạp icon/logo
│   ├── utils.py / validation.py   # Tiện ích, chuẩn hoá & kiểm tra họ tên/SĐT
│   └── ui/
│       ├── theme.py               # QSS giao diện tối
│       ├── widgets.py             # Card, Pill, CameraView, NavButton, EmptyState…
│       ├── main_window.py         # Sidebar + điều phối camera liên tục, CSDL, API và các trang
│       ├── login_dialog.py        # Hộp thoại đăng nhập quản trị
│       └── recognize_page.py / register_page.py / people_page.py / log_page.py / settings_page.py
├── assets/
│   ├── models/
│   │   ├── face_detection_yunet_2023mar.onnx
│   │   └── face_recognition_sface_2021dec.onnx
│   └── icons/                     # Icon app + icon sidebar (sinh bởi tools/make_assets.py)
├── tools/
│   ├── make_assets.py             # Sinh lại icon (không cần khi chạy)
│   └── create_windows_shortcut.ps1  # Tạo shortcut .lnk trỏ icon trực tiếp vào FaceGate.exe
└── tests/                         # unittest (chạy offscreen, không cần camera/API thật)
```

---

## 3. Chạy từ source (máy có Python)

Yêu cầu: **Python 3.9 – 3.12** (khuyến nghị 3.11 hoặc 3.12; các phiên bản trong
`requirements.txt` đã được ghim và kiểm thử).

```bash
# Windows (cmd / PowerShell)
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python run.py
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Có thể chạy `python -m app` thay cho `python run.py`.

Lần đầu mở ứng dụng (hoặc lần đầu bấm **Thêm người**), Windows có thể hỏi quyền truy cập camera →
chọn **Yes**. Nên chỉ chạy một phần mềm dùng camera tại một thời điểm.

### Chạy test

```bash
python -m unittest discover -s tests -v
```

- Các test đơn vị (validation, database, config, API client với HTTP server cục bộ, giao diện
  offscreen) chạy được ngay, không cần thiết bị. Test giao diện dùng camera giả nên không mở
  webcam thật.
- Nhóm test dùng model thật + ảnh mẫu (`test_face_engine`, `test_camera_worker`) sẽ **tự bỏ qua**
  nếu không tìm thấy `lena.jpg` và `messi.jpg`. Để chạy đầy đủ, đặt 2 ảnh vào `tests/fixtures/`
  hoặc đặt biến môi trường `FACEGATE_TEST_FIXTURES=/duong/dan/thu-muc` (thư mục chứa
  `lena.jpg`, `messi.jpg`).
- Test giao diện chạy với `QT_QPA_PLATFORM=offscreen`, không cần màn hình.

---

## 4. Build bản Windows `.exe`

Bản phát hành là **một file `FaceGate.exe` duy nhất** (PyInstaller onefile, không mở cửa sổ
console), đã nhúng sẵn model AI + icon ứng dụng. Người dùng cuối chỉ cần copy `FaceGate.exe` sang máy
Windows và chạy, **không cần cài Python hay bất cứ thứ gì khác**.

> **Cài đặt & shortcut có icon (khuyến nghị trên Windows):** sau khi build, nhấp đúp
> `install_windows.bat` (hoặc chạy trong cmd). Script chép `dist\FaceGate.exe` vào
> `%LOCALAPPDATA%\Programs\FaceGate\FaceGate.exe` rồi gọi
> `tools\create_windows_shortcut.ps1` để tạo shortcut **FaceGate** trên Desktop và Start Menu.
> Shortcut trỏ thẳng tới `FaceGate.exe` và đặt `IconLocation = "<đường dẫn exe>,0"`, nên icon luôn
> được Windows lấy từ tài nguyên nhúng trong chính file exe – không bị mất/trắng icon khi di
> chuyển file hoặc sau khi rebuild.

- `assets/icons/app.ico` gồm 7 kích thước 16, 24, 32, 48, 64, 128 (BMP DIB 32-bit) và 256 (PNG)
  – định dạng tương thích rộng nhất với Windows Explorer, taskbar và shortcut; được sinh lại bằng
  `python tools/make_assets.py` (cần PySide6, không cần Pillow). `FaceGate.spec` nhúng file này
  làm icon cho `FaceGate.exe` khi build trên Windows.
- Ứng dụng cũng tự đặt icon cửa sổ/taskbar (`app.setWindowIcon`) và AppUserModelID `FaceGate.App.1`.

### Cách A – Build trực tiếp trên Windows

1. Cài Python 3.11 từ <https://www.python.org/downloads/windows/> (tick *Add python.exe to PATH*).
2. Nhấp đúp `build_windows.bat` (hoặc mở cmd tại thư mục dự án và chạy `build_windows.bat`).
3. Script sẽ tự tạo venv `.venv-build`, cài thư viện, chạy test, build bằng PyInstaller.
4. Kết quả: **`dist\FaceGate.exe`**.

Build thủ công tương đương:

```bat
py -3.11 -m venv .venv-build
.venv-build\Scripts\activate
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean FaceGate.spec
```

### Cách B – Build tự động bằng GitHub Actions (không cần máy Windows)

Đẩy dự án lên GitHub (nhánh bất kỳ). Workflow `.github/workflows/build-windows.yml`:

- Chạy tự động khi bấm **Run workflow** (Actions → *Build Windows EXE* → *Run workflow*) hoặc khi đẩy tag `v*`.
- Cài Python 3.11 trên `windows-latest`, cài `requirements-build.txt`, chạy test, build `FaceGate.spec`.
- `FaceGate.exe` được đính kèm làm **artifact** `FaceGate-Windows` (và tự gắn vào Release nếu push tag `v*`).

### Lưu ý khi build

- Không build chéo được `.exe` Windows từ macOS/Linux.
- Khi chạy bản onefile, PyInstaller giải nén model vào thư mục tạm (`sys._MEIPASS`) – thư mục
  này bị xoá khi thoát; dữ liệu người dùng luôn nằm ở thư mục dữ liệu riêng bên dưới.
- Nếu Windows SmartScreen cảnh báo: chọn *More info → Run anyway* (file chưa ký code-signing).
- Do là bản onefile, lần đầu mở ứng dụng có thể mất vài giây để giải nén thư viện/model vào thư mục tạm; các lần mở sau nhanh hơn. Không có tiến trình nền nào khác được cài đặt.

---

## 4b. Đăng nhập quản trị

- Tài khoản quản trị **cố định**: tên đăng nhập `admin`, mật khẩu `010605` (khai báo trong `app/auth.py`).
- Mặc định ứng dụng đang **đăng xuất**. Khi chưa đăng nhập, hai mục **Danh sách** và **Cài đặt** bị **ẩn hẳn khỏi sidebar** (chỉ còn **Nhận diện**, **Thêm người**, **Nhật ký** cùng thẻ **QUẢN TRỊ**). Muốn dùng:
  - Bấm **Đăng nhập quản trị** trong thẻ **QUẢN TRỊ** ở sidebar → nhập đúng `admin` / `010605` → hai mục **Danh sách** và **Cài đặt** xuất hiện trên sidebar. Thẻ đổi thành **Đã đăng nhập (admin)** và nút thành **Đăng xuất**.
  - Hoặc gọi thẳng `MainWindow._goto("people"|"settings")` khi chưa đăng nhập (nếu có tích hợp mã ngoài) → hộp thoại **Đăng nhập quản trị** vẫn hiện ra; bấm **Hủy** hoặc nhập sai thì ở lại trang hiện tại.
- **Nhận diện**, **Thêm người**, **Nhật ký** vẫn dùng bình thường, không cần đăng nhập admin.
- **Đăng xuất**: bấm **Đăng xuất**; hai mục quản trị bị ẩn lại; nếu đang ở Danh sách/Cài đặt sẽ quay về **Nhận diện**, form Cài đặt (camera, thư mục lưu dữ liệu chưa lưu) được nạp lại từ cấu hình hiện hành để không còn dữ liệu nhập dở trên giao diện. Phiên đăng nhập **không được lưu** giữa các lần chạy.
- Lưu ý bảo mật: đây là tài khoản cố định nhúng trong mã nguồn, phù hợp để ngăn người dùng thao tác nhầm trên máy chấm công; không phải xác thực mạnh cho môi trường công khai. Muốn đổi tài khoản/mật khẩu, sửa `ADMIN_USERNAME`/`ADMIN_PASSWORD` trong `app/auth.py` rồi build lại.

---

## 5. Auth API cùng máy (GymManagement Auth API)

Khi nhận diện được khuôn mặt, FaceGate tự gọi **Auth API cùng máy** để xác thực học viên.
Không có cấu hình URL/header/timeout trong ứng dụng hay in `config.json`: mọi thứ được tự dò.

### Tự dò cổng và gọi API

- Trước mỗi lần xác thực, ứng dụng dò `GET http://127.0.0.1:<cổng>/api/health` trên cổng `5088`,
  rồi `5089..5098` (ưu tiên cổng vừa dùng thành công), và chỉ chấp nhận phản hồi
  `{"status": "ok", "service": "GymManagement Auth API", "port": <cổng>}`.
- Tìm được cổng → gọi `POST http://127.0.0.1:<cổng>/api/verify`, header
  `Content-Type: application/json` (không gửi token/header xác thực; chỉ kết nối loopback
  `127.0.0.1` và bỏ qua proxy hệ thống).
- Nếu cổng `5088` đã bị ứng dụng khác chiếm, Auth API có thể lắng nghe ở `5089..5098`; FaceGate tự
  tìm thấy. Nếu không tìm thấy Auth API nào → báo **Không xác thực được** (không có request nào
  được gửi đi).
- Request body đúng 2 trường (`name` là họ tên đã lưu, `phone_number` là SĐT đã chuẩn hoá):

```json
{
  "name": "Nguyễn Văn An",
  "phone_number": "0901234567"
}
```

### Phản hồi và cách hiển thị

| Phản hồi Auth API | Ý nghĩa | Kết luận trên giao diện chính (thẻ **KẾT QUẢ**) | Nhật ký (`api_status`) |
|---|---|---|---|
| HTTP 200, body `true` | Tìm thấy học viên theo `phone_number` và gói còn hiệu lực | **Xác thực thành công** – họ tên · SĐT · độ khớp (pill *Xác thực thành công*) | `success` |
| HTTP 200, body `false` | Auth API từ chối xác thực | **Xác thực thất bại** (pill *Không hợp lệ*) | `rejected` (kết quả sự kiện: Thất bại) |
| Lỗi kết nối / quá thời gian chờ / HTTP 400, 405, 500… / HTTP 200 nhưng body không phải `true`/`false` | Không xác thực được | **Không xác thực được** – kèm chi tiết lỗi (cổng, HTTP status, thông báo `error`/`detail`) (pill *Lỗi*) | `failed` (kết quả sự kiện: Thất bại) |
| Không gọi Auth API (không khớp dữ liệu sinh trắc / CSDL trống) | Không có trong dữ liệu sinh trắc cục bộ | **Người dùng không tồn tại** (pill *Không tồn tại*) | `—` (NULL) |
| Không gọi Auth API (lỗi camera) | Lỗi cục bộ | **Xác thực thất bại** – *Vui lòng thử lại.* (pill *Thất bại*) | `—` (NULL) |

- Body HTTP 200 phải là JSON boolean (`true`/`false`) — `{"ok": true}`, `"true"`, `1`… đều bị coi là
  phản hồi không hợp lệ (*Lỗi*), **không** được coi là thành công.
- Với lỗi HTTP, ứng dụng đọc `error` (và `detail` nếu có) trong body JSON, ví dụ
  `{"error": "Thiếu trường phone_number.", "fields": [...]}`, `{"error": "JSON không hợp lệ."}`,
  `{"error": "Không thể xác minh dữ liệu học viên.", "detail": "..."}`.
- Chi tiết mỗi lần gọi (`host:port · HTTP <mã> · ...`) được ghi trong cột **Chi tiết** của
  *Nhật ký gọi API* (Cài đặt) và tooltip pill API ở trang **Nhật ký**.

### Khi nào gọi / không gọi Auth API

- **Có gọi** khi nhận diện được khuôn mặt khớp CSDL (`matched`): ghi sự kiện ở trạng thái *Đang gọi…*
  rồi gọi API ở thread nền (không treo giao diện); chỉ khi Auth API trả lời mới cập nhật giao diện
  chính và Nhật ký. Trong lúc chờ API, camera vẫn tiếp tục chạy; phản hồi của lần xác thực cũ về muộn
  không ghi đè kết quả của lần xác thực mới hơn.
- **Không gọi** khi ứng dụng không nhận diện được (Auth API cần đúng họ tên + SĐT):
  - `no_match` – có khuôn mặt nhưng không khớp ai trong CSDL sau thời gian chờ (mặc định 10 giây);
  - `camera_error` – không mở được camera / camera đã dừng bất ngờ;
  - `empty_database` – CSDL chưa có người nào (camera vẫn mở, báo một lần cho người hiện tại).
- `no_match` / `empty_database` báo **Người dùng không tồn tại** (pill *Không tồn tại*);
  `camera_error` báo **Xác thực thất bại** kèm lý do và **Vui lòng thử lại.** (pill *Thất bại*),
  đồng thời ghi Nhật ký không gọi API.
- Khi không có ai trước camera, ứng dụng chỉ giám sát chuyển động nhẹ và **không** ghi thêm sự kiện
  lỗi liên tục. Mỗi đợt chuyển động tạo một phiên nhận diện độc lập; sau khi có kết quả hoặc hết thời
  gian chờ, ứng dụng trở về giám sát nhẹ (có cooldown ngắn để tránh quét lặp khi cùng người còn đứng
  trước camera). Có thể nhấn `F9` bất cứ lúc nào để quét thủ công.

### Nhật ký gọi API (chỉ admin)

Tab **Cài đặt** có mục **AUTH API & NHẬT KÝ GỌI API**: thông tin kết nối tự động + bảng các lần
gọi Auth API gần nhất (tối đa 200): **Thời gian, Họ tên, Số điện thoại, Kết quả** (*Hợp lệ* /
*Không hợp lệ* / *Lỗi API* / *Đang gọi…*) và **Chi tiết**. Nút **Làm mới** tải lại từ CSDL. Các sự
kiện không gọi Auth API (không khớp, đăng ký…) không xuất hiện trong bảng này nhưng vẫn có trong
trang **Nhật ký** công khai. Khi đã đăng nhập admin, mở mục này qua nút **Cài đặt** trên sidebar.
Trang **Nhận diện** không có ô API hay nút *Xem nhật ký gọi API*.

---

## 6. Camera liên tục & tự đánh thức theo chuyển động (bản beta)

Camera được mở **một lần duy nhất** ngay khi ứng dụng khởi động và giữ mở liên tục cho tới khi đóng
ứng dụng (hoặc đổi chỉ số camera trong Cài đặt):

- Ở trang **Nhận diện**: camera chạy ở chế độ giám sát nhẹ, chỉ đọc ảnh thu nhỏ khoảng **3 frame/giây**
  (không chạy YuNet/SFace, không gửi ảnh 30 fps lên CPU/giao diện). Khi phát hiện chuyển động, ứng dụng
  tự chuyển sang một phiên nhận diện **~8 frame/giây** ở độ phân giải 640×480; xong kết quả hoặc hết
  thời gian chờ sẽ tự trở về giám sát nhẹ (cooldown ngắn để tránh lặp cùng người). Nếu chuyển động do
  bóng/ánh sáng mà sau ~1,5 giây không thấy khuôn mặt, ứng dụng tự dừng quét nhanh và không ghi log.
  Có thể nhấn **`F9`** hoặc gọi `trigger_recognition()` để quét thủ công ngay lập tức.
- Ở trang **Thêm người**: camera chuyển sang chế độ xem trước thưa (~10 fps). Ứng dụng **chỉ quét
  đăng ký khi người dùng bấm Bắt đầu quét khuôn mặt**. Sau khi lưu hoặc hủy, camera trở lại xem trước
  và vẫn bật.
- Ở các trang khác: camera tiếp tục chạy ở chế độ xem trước thưa (chỉ phát khung hình, không nhận
  diện/ghi log).
- Camera được yêu cầu mở ở **640×480 @ 15 fps**, ảnh gửi giao diện tối đa 640 px, OpenCV giới hạn còn
  2 luồng để giảm tải CPU trên máy i5 thế hệ 4.
- Nếu camera bị ngắt kết nối, luồng camera báo lỗi một lần và tự thử mở lại; khi có lại, giao diện tự
  cập nhật trạng thái *Camera đang hoạt động*.

Các điểm nối tương thích trong `MainWindow`:

- `MainWindow.trigger_recognition()`: chuyển về trang **Nhận diện** và bắt đầu một phiên nhận diện.
- `MainWindow.on_physical_signal()`: điểm nối sẵn có, hiện gọi `trigger_recognition()`.

Khi có nút nhấn vật lý (USB-HID, Arduino/ESP32 qua serial, gamepad, phím USB…), viết một
listener chạy nền; khi nhận tín hiệu thì gọi `window.on_physical_signal()` trên **UI thread**
(ví dụ qua `QMetaObject.invokeMethod` / signal của Qt). Vì camera vốn luôn bật, tín hiệu vật lý
kích hoạt phiên nhận diện giống như phím `F9`.

---

## 7. Cơ chế nhận diện & các tham số

- **Phát hiện**: YuNet (`face_detection_yunet_2023mar.onnx`), ngưỡng tin cậy 0.85.
- **Đặc trưng**: SFace (`face_recognition_sface_2021dec.onnx`) → vector 128 chiều, chuẩn hoá L2.
- **So khớp**: cosine similarity giữa khuôn mặt hiện tại và từng người trong CSDL. Ngưỡng mặc định **0.363** (khuyến nghị của model; càng tăng càng chặt). Nếu độ khớp cao nhất ≥ ngưỡng thì coi là khớp.
- **Đăng ký**:
  - Nếu khung hình có **nhiều khuôn mặt cùng lúc**, ứng dụng chỉ quét **khuôn mặt lớn nhất (gần camera
    nhất)** và bỏ qua các khuôn mặt nhỏ phía sau; không có mặt → nhắc đưa mặt vào giữa.
  - Khuôn mặt phải rộng **≥ 120 px** (góc mặt trong ảnh camera 640×480) để đủ chất lượng.
  - Cần **6 frame liên tiếp ổn định** mới chốt và lưu.
  - Chỉ bắt đầu quét khi bấm **Bắt đầu quét khuôn mặt**; camera xem trước đã mở sẵn từ trước.
- **Nhận diện tự động theo chuyển động (và F9 thủ công)**:
  - Ở chế độ giám sát, ứng dụng chỉ so sánh ảnh thu nhỏ 160×120 giữa các frame cách nhau ~0.33 giây;
    không gọi detect khuôn mặt. Khi phát hiện chuyển động, ứng dụng mới chạy YuNet/SFace. Nếu sau
    ~1,5 giây vẫn không có khuôn mặt (bóng/ánh sáng gây nhiễu), phiên tự dừng và không ghi log lỗi.
  - Cần **2 frame liên tiếp** cùng khớp 1 người để xác nhận và gọi Auth API.
  - Nếu khung hình có **nhiều khuôn mặt cùng lúc**, ứng dụng chỉ xét **khuôn mặt lớn nhất (gần camera
    nhất)** và bỏ qua các khuôn mặt nhỏ phía sau để tránh nhận diện nhầm người ở xa.
  - Sau khi có kết quả (khớp / không khớp / CSDL trống) hoặc hết thời gian chờ, phiên nhận diện kết
    thúc và camera trở về giám sát nhẹ; có cooldown ngắn trước khi nhận chuyển động tiếp theo.
  - Khuôn mặt lạ hoặc không có khuôn mặt trong suốt `recognition_window_sec` giây (mặc định **10
    giây**, đặt trong Cài đặt với nhãn **Thời gian chờ khuôn mặt lạ**) sẽ báo **Người dùng không tồn
    tại** (không khớp) hoặc **Xác thực thất bại** (không có khuôn mặt) và không gọi Auth API.
  - CSDL trống: khi có chuyển động / nhấn `F9` và có khuôn mặt, ứng dụng báo **Người dùng không tồn
    tại** và không gọi Auth API.
- **Cài đặt được trong tab Cài đặt** *(chỉ admin)*: chỉ số camera (0–10), thời gian chờ khuôn mặt lạ
  (3–60 s), ngưỡng khớp (0.10–0.95), thư mục lưu dữ liệu sinh trắc. Giá trị mặc định nằm trong
  `app/config.py`. Auth API cùng máy được tự dò cổng, không có tham số cấu hình URL/header/timeout.

---

## 8. Dữ liệu lưu ở đâu?

Thư mục dữ liệu người dùng (tự tạo):

| Hệ điều hành | Đường dẫn |
|---|---|
| Windows | `%LOCALAPPDATA%\FaceGate\` |
| macOS | `~/Library/Application Support/FaceGate/` |
| Linux | `~/.local/share/FaceGate/` |

Có thể ghi đè bằng biến môi trường `FACEGATE_DATA_DIR` (hữu ích khi test hoặc chạy portable).

| File | Nội dung |
|---|---|
| `facegate.db` | SQLite: bảng `people` (họ tên, SĐT unique, embedding 128 float32 dạng BLOB, thời điểm tạo) và `events` (nhật ký đăng ký/nhận diện kèm trạng thái gọi Auth API). Mặc định nằm trong thư mục dữ liệu ở bảng trên; có thể chuyển sang thư mục khác trong **Cài đặt → DỮ LIỆU SINH TRẮC** (trường `storage_dir`). |
| `config.json` | Được tạo khi bấm **Lưu cài đặt** trong tab Cài đặt; gồm `camera_index`, `recognition_window_sec`, `match_threshold`, `storage_dir`. Các khóa cũ (`api_url`, `api_headers`, `api_timeout_sec`, `secondary_screen`) trong file cũ được tự bỏ qua và loại bỏ khi ghi lại. **Luôn nằm ở thư mục dữ liệu mặc định** (không chuyển theo `storage_dir`) để ứng dụng luôn tìm thấy cấu hình khi khởi động. |
| `facegate.log` | Chỉ có khi xảy ra lỗi không mong muốn (dùng để chẩn đoán). |

### Đổi thư mục lưu dữ liệu sinh trắc (chỉ admin)

Vào **Cài đặt → DỮ LIỆU SINH TRẮC → THƯ MỤC LƯU DỮ LIỆU SINH TRẮC**: nhập đường dẫn hoặc bấm
**Chọn thư mục…** (có thể chọn ổ đĩa rời/USB) rồi bấm **Lưu cài đặt**. Quy tắc:

- **Để trống** = dùng lại thư mục dữ liệu mặc định (`%LOCALAPPDATA%\FaceGate` trên Windows). Đường
  dẫn tương đối được tính từ thư mục mặc định; đường dẫn được chuẩn hoá tuyệt đối khi lưu.
- Nếu thư mục đích **chưa có `facegate.db`**: dữ liệu hiện tại (người dùng + nhật ký) được **sao chép**
  sang `facegate.db` mới bằng SQLite backup API (an toàn kể cả khi đang bật WAL); **bản cũ vẫn giữ
  nguyên** tại thư mục cũ. Ứng dụng chuyển sang dùng CSDL mới ngay, không cần khởi động lại.
- Nếu thư mục đích **đã có `facegate.db`**: ứng dụng dùng luôn CSDL có sẵn trong đó (không ghi đè).
- Không cho đổi khi camera đang quét đăng ký hoặc đang chờ Auth API. Nếu thư mục không tạo/ghi được (hết quyền,
  đường dẫn trỏ vào file…) → báo lỗi, giữ nguyên CSDL và cấu hình cũ. Nếu lúc khởi động thư mục đã cấu
  hình không dùng được (ví dụ ổ rời chưa cắm) → tạm quay về thư mục mặc định để ứng dụng vẫn chạy.
- Nút **Mở thư mục dữ liệu** mở thư mục đang thực sự chứa `facegate.db`.
- `storage_dir` được lưu trong `config.json` ở thư mục dữ liệu mặc định; khi mở lại ứng dụng sẽ tự mở
  CSDL tại thư mục đã chọn.

**Sao lưu / chuyển máy**: sao chép `facegate.db` (đang dùng) cùng `config.json`; nếu đang để thư mục mặc
định thì sao chép cả thư mục dữ liệu. Không có ảnh gốc nào được lưu.

---

## 9. Giới hạn & lưu ý bảo mật

- Chỉ nhận diện **một khuôn mặt mỗi lần**; nếu khung hình có nhiều người, ứng dụng ưu tiên khuôn mặt
  **lớn nhất (gần camera nhất)** và bỏ qua các khuôn mặt nhỏ phía sau. Chưa hỗ trợ nhiều người cùng lúc
  trong một lần xác thực.
- Chất lượng phụ thuộc ánh sáng, góc mặt, độ phân giải camera và khoảng cách (mặt cần đủ lớn, ≥ 120 px bề rộng khi đăng ký).
- Vector khuôn mặt lưu trong SQLite **không được mã hoá** – hãy bảo vệ thư mục dữ liệu/máy tính như dữ liệu cá nhân. Embedding không thể tái tạo ảnh gốc nhưng vẫn là dữ liệu sinh trắc học.
- Auth API chỉ được gọi qua loopback `127.0.0.1` (cổng `5088–5098`), không gửi token và bỏ qua proxy hệ thống; ứng dụng không gửi dữ liệu khuôn mặt ra ngoài máy. Hãy bảo đảm chỉ ứng dụng GymManagement Auth API thật mới chiếm các cổng này trên máy chấm công.
- **Danh sách** và **Cài đặt** được ẩn khỏi sidebar khi chưa đăng nhập và bảo vệ bằng tài khoản quản trị cố định (`admin` / `010605`) nhúng trong mã nguồn `app/auth.py`; phiên đăng nhập chỉ lưu trong bộ nhớ và `config.json` không được mã hoá. **Nhận diện**, **Thêm người**, **Nhật ký** không yêu cầu đăng nhập. Người có quyền truy cập file trên máy vẫn đọc được CSDL/config, nên hãy bảo vệ máy và thư mục dữ liệu (kể cả thư mục `storage_dir` nếu chọn nơi khác).

---

## 10. Xử lý sự cố

| Hiện tượng | Cách khắc phục |
|---|---|
| “Không thể mở camera (index 0)…” | Kiểm tra camera đã cắm/bật, không bị Zoom/Teams/trình duyệt chiếm dụng; cấp quyền Camera cho ứng dụng (Windows Settings → Privacy → Camera); thử đổi chỉ số camera trong Cài đặt (1, 2…). Camera tự thử mở lại khi thiết bị sẵn sàng. |
| Báo **“Không xác thực được”** | Ứng dụng không dò thấy GymManagement Auth API hoặc API trả lỗi. Kiểm tra ứng dụng Auth API đã chạy và đang nghe trong `127.0.0.1:5088–5098`; thử mở `http://127.0.0.1:5088/api/health` (hoặc cổng tương ứng) phải trả `{"status":"ok","service":"GymManagement Auth API",...}`. Xem chi tiết lỗi ở thẻ **KẾT QUẢ** trên trang **Nhận diện**, pill API ở trang **Nhật ký** hoặc **Cài đặt → Nhật ký gọi API** (cột Chi tiết). |
| Báo **“Xác thực thất bại”** (pill *Không hợp lệ*) | Khuôn mặt đã khớp dữ liệu cục bộ nhưng Auth API trả về `false`. Kiểm tra họ tên/SĐT của học viên và trạng thái gói đăng ký trong CSDL của Auth API. |
| Nhận diện hay báo **“Người dùng không tồn tại”** | Khuôn mặt không có trong dữ liệu sinh trắc cục bộ (hoặc chưa có người nào được đăng ký). Đăng ký người dùng mới, hoặc đăng ký lại ở nơi đủ sáng, mặt nhìn thẳng; có thể giảm nhẹ ngưỡng khớp hoặc tăng thời gian chờ khuôn mặt lạ trong Cài đặt (không nên giảm ngưỡng quá thấp để tránh nhầm người). |
| Camera đang mở nhưng không nhận diện | Ở trang **Nhận diện**, ứng dụng chỉ detect khi phát hiện chuyển động hoặc khi nhấn **`F9`** (trang **Thêm người** chỉ xem trước cho tới khi bấm **Bắt đầu quét khuôn mặt**). Kiểm tra khuôn mặt nằm trong khung hình, có chuyển động nhẹ và CSDL đã có người được đăng ký. |
| Không thấy **Danh sách** / **Cài đặt** trên sidebar | Hai mục này bị ẩn khi chưa đăng nhập. Bấm **Đăng nhập quản trị** ở thẻ **QUẢN TRỊ** cuối sidebar và nhập `admin` / `010605`; sau khi đăng nhập hai mục sẽ hiện ra. Nếu đang ở trong trang quản trị mà bấm **Đăng xuất**, ứng dụng quay về **Nhận diện** và ẩn lại hai mục. |
| Shortcut ngoài Desktop bị mất/trắng icon | Chạy lại `install_windows.bat` (hoặc `powershell -ExecutionPolicy Bypass -File tools\create_windows_shortcut.ps1 -ExePath "<đường dẫn>\FaceGate.exe"`) để tạo lại shortcut có `IconLocation = "<exe>,0"`. Không copy `FaceGate.exe` ra chỗ khác mà giữ shortcut cũ trỏ tới đường dẫn cũ; nếu đã di chuyển file, tạo shortcut mới trỏ tới vị trí mới. Trên Windows, có thể xóa cache icon Explorer (`ie4uinit.exe -show`) nếu icon cũ còn lưu. |
| Đăng ký báo “Khuôn mặt quá nhỏ” | Đưa mặt lại gần camera hơn (bề rộng mặt ≥ 120 px); nếu có nhiều người, ứng dụng ưu tiên khuôn mặt lớn nhất (gần camera nhất). |
| Muốn đổi chỗ lưu dữ liệu sinh trắc | Đăng nhập admin → **Cài đặt → DỮ LIỆU SINH TRẮC**: nhập/chọn thư mục mới → **Lưu cài đặt**. Dữ liệu hiện tại được sao chép sang thư mục mới (bản cũ giữ nguyên). Nếu ổ rời chưa cắm khi mở ứng dụng, ứng dụng tạm dùng thư mục mặc định cho tới khi ổ được cắm lại và mở lại ứng dụng. |
| Muốn xoá toàn bộ dữ liệu | Đóng ứng dụng, xoá `facegate.db` (trong thư mục dữ liệu mặc định hoặc trong thư mục `storage_dir` đã chọn) và `config.json` trong thư mục dữ liệu mặc định; hoặc xóa từng người trong tab Danh sách (admin). |

---

## 11. Giấy phép / nguồn model

- Model YuNet & SFace lấy từ [opencv_zoo](https://github.com/opencv/opencv_zoo) (giấy phép MIT/Apache theo repo gốc của OpenCV).
- Ứng dụng dùng OpenCV (`opencv-python-headless`), NumPy, PySide6 (Qt for Python – LGPLv3).
