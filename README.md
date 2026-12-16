# Bulk Mailer Pro (Windows)

Ứng dụng desktop gửi email hàng loạt cho Windows, hỗ trợ đăng nhập nhiều tài khoản SMTP (Gmail, Outlook, Yahoo, Zoho, mail công ty) và tự động thay thế **Tên người nhận** & **Số hợp đồng** cho từng email.

## Tính năng chính

1. **Đăng nhập nhiều tài khoản email (SMTP + App Password)**:
   - Chọn nhanh cấu hình sẵn cho Gmail, Outlook/Office 365, Yahoo, Zoho hoặc SMTP tùy chỉnh.
   - Nút **Test kết nối** từng tài khoản trước khi gửi.
   - Mật khẩu được lưu an toàn trong **Windows Credential Manager** (không lưu mật khẩu dạng văn bản thường trong file JSON).
   - Thiết lập bật/tắt và giới hạn số mail tối đa mỗi đợt cho từng tài khoản.
2. **Danh sách người nhận & Số hợp đồng**:
   - Nhập trực tiếp trên ứng dụng, nhấp đúp để chỉnh sửa nhanh từng dòng.
   - **Import Excel (`.xlsx`) / CSV (`.csv`)** tự động nhận diện cột tiếng Việt (`Email`, `Tên người nhận`, `Số hợp đồng`,...).
   - Nút **Tải file Excel mẫu** có sẵn.
3. **Soạn mẫu nội dung & Tùy chọn thay thế biến**:
   - Một mẫu nội dung dùng chung cho tất cả email, chèn nhanh `{{ten_nguoi_nhan}}` và `{{so_hop_dong}}` vào cả Tiêu đề lẫn Nội dung.
   - **Tùy chọn thay thế biến**: cho phép đổi ký hiệu biến (vd `[TEN]`, `[SO_HD]`), đặt giá trị mặc định khi ô trống hoặc chặn gửi nếu thiếu thông tin.
   - Hỗ trợ **Plain Text** và **HTML** (kèm mẫu HTML đẹp sẵn + mở xem trước HTML trên trình duyệt).
   - **Xem trước (Preview)** từng email của từng người nhận trước khi gửi.
4. **Gửi hàng loạt thông minh & Báo cáo**:
   - **Tự động xoay vòng (Round-robin)** tất cả tài khoản đang bật hoặc chọn gửi bằng 1 tài khoản.
   - **Delay ngẫu nhiên** (vd 2–5 giây) giữa mỗi email để hạn chế bị chặn spam.
   - Theo dõi tiến độ trực tiếp, **Tạm dừng / Tiếp tục / Hủy**, **Gửi lại các mail lỗi**, và **Xuất báo cáo Excel/CSV**.

---

## Cách chạy trên Windows (hoặc macOS để test)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
python main.py
```

---

## Cách đóng gói thành file `BulkMailer.exe` cho Windows

### Cách 1: Chạy trực tiếp trên máy Windows (nhanh nhất)
Copy thư mục dự án sang máy Windows (đã cài Python 3.10+), sau đó nhấp đúp file:
```bat
build_windows.bat
```
File ứng dụng hoàn chỉnh sẽ được tạo tại `dist\BulkMailer.exe` (chỉ cần gửi 1 file `.exe` duy nhất cho người dùng Windows chạy, không cần cài Python).

### Cách 2: Build tự động trên GitHub Actions (không cần máy Windows)
Push thư mục này lên GitHub repo của bạn → vào tab **Actions** → chạy workflow **Build Windows EXE** → tải file `BulkMailer.exe` trong mục Artifacts.

---

## Hướng dẫn lấy App Password (Mật khẩu ứng dụng)

- **Gmail**:
  1. Vào [Google Account → Security](https://myaccount.google.com/security) và bật **2-Step Verification (Xác minh 2 bước)**.
  2. Tìm mục **App passwords (Mật khẩu ứng dụng)** → tạo mật khẩu mới (đặt tên `BulkMailer`).
  3. Copy chuỗi 16 ký tự và dán vào ô **App Password** trong ứng dụng.
- **Outlook / Office 365**:
  - Vào Security Settings của tài khoản Microsoft để tạo App Password (nếu dùng Microsoft 365 công ty, đảm bảo admin đã bật **Authenticated SMTP**).
