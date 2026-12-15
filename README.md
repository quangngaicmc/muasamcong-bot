# Tra cứu gói thầu muasamcong – MobiFone & Hữu Nhân

Tự động quét Hệ thống mạng đấu thầu quốc gia **2 giờ/lần** trên GitHub Actions,
ghi gói mới lên Google Sheets (4 tab):

| Tab | Nội dung |
|---|---|
| Tất cả gói thầu | Mọi gói đăng trong 2 ngày gần nhất |
| Gợi ý cho MobiFone (tab cũ, giữ lịch sử) | Gói khớp nhóm: Viễn thông & kênh truyền · CĐS & chính quyền số · Cloud & ATTT · Thiết bị mạng & hạ tầng trạm |
| Hữu Nhân có thể cung cấp | Gói khớp 11 ngành nghề ĐKKD (4652, 4651, 4659, 4642, 4740, 4223, 4321, 3314, 6220, 6290, 8559) |
| Nhật ký chạy | Thời gian, số gói, trạng thái từng lần chạy |

Gói mới chèn lên đầu sheet; cột "Quảng Ngãi" đánh dấu ✅ gói trên địa bàn.

## Cài đặt (1 lần)

1. **Google Cloud**: tạo Service Account, bật *Google Sheets API* và *Google Drive API*, tải khóa JSON.
2. **Google Sheet**: bấm *Chia sẻ* → thêm email service account (dạng `...@...iam.gserviceaccount.com`) quyền **Người chỉnh sửa**.
3. **GitHub**: tạo repo, tải toàn bộ thư mục này lên (không tải `credentials.json`).
4. Repo → *Settings → Secrets and variables → Actions → New repository secret*:
   - `GOOGLE_CREDENTIALS`: dán **toàn bộ nội dung** file JSON.
   - `SPREADSHEET_ID`: ID của Google Sheet (đoạn giữa `/d/` và `/edit` trong link).
5. Tab *Actions* → chọn workflow → **Run workflow** để chạy thử lần đầu.

## Tùy chỉnh
- Tần suất: sửa `cron` trong `.github/workflows/quet-thau.yml`.
- Số ngày quét lùi / số trang: `DAYS_BACK`, `LIMIT_PAGES` trong cùng file.
- Từ khóa: `MOBI_GROUPS`, `HN_GROUPS`, `HN_EXCLUDE` trong `scraper.py`.
- Chế độ quét: `SCRAPE_MODES` (mặc định `TBMT,YCBG,KHLCNT`); YCBG/KHLCNT chỉ ghi gói phù hợp vào tab MobiFone / Hữu Nhân (cột "Loại").

## Chạy trên máy tính
```
pip install -r requirements.txt
python scraper.py        # đặt credentials.json cạnh scraper.py
```


## Theo dõi kết quả trúng thầu (ketqua.py)
Mỗi ngày 1 lần (lần chạy đầu tiên từ 06:00), bot mở lại các gói TBMT / chào giá
trong tab MobiFone và Hữu Nhân đã quá hạn đóng thầu ≥ 2 ngày (theo dõi tối đa 120 ngày,
gói chưa có kết quả được kiểm tra lại sau 2 ngày, tối đa 50 gói/lần). Gói nào đã có
tab "Kết quả lựa chọn nhà thầu" thì ghi vào:

| Tab | Nội dung |
|---|---|
| Kết quả trúng thầu | Mỗi gói 1 dòng: nhà thầu trúng, MST, giá trúng, tỷ lệ giảm so với giá gói, QĐ phê duyệt |
| Đơn giá trúng thầu | Gói hàng hóa: mỗi mặt hàng 1 dòng (tên, hãng, xuất xứ, ĐVT, khối lượng, đơn giá) |
| Nhà cung cấp | Tổng hợp theo nhà thầu: số gói trúng, tổng giá trị, giảm giá bình quân, địa bàn, nhóm |
| Theo dõi kết quả | Trạng thái kiểm tra từng gói |
| Nhật ký kết quả | Lịch sử mỗi lần chạy |

Ngoài ra bot **tra cứu bổ sung** theo từ khóa (biến `KQ_KEYWORDS`, mặc định: chuyển đổi số, kênh truyền,
phần mềm, máy tính, camera…): tìm từ khóa → tab "Đã đóng thầu" → lọc "Có nhà thầu trúng thầu", đọc
nhà thầu trúng, giá trúng, ngày phê duyệt ngay trên danh sách (2 trang × 50 gói mỗi từ khóa; lần đầu 8 trang),
giữ gói khớp nhóm MobiFone/Hữu Nhân. 40 gói ưu tiên (Quảng Ngãi, MobiFone, hàng hóa) được mở trang chi tiết
để lấy thêm giá gói thầu, tỷ lệ giảm giá, số QĐ và bảng đơn giá. Cột "Nguồn" ghi từ khóa tra cứu.

Chạy ngay: Actions → Run workflow → nguon = `ketqua`.
Kết quả LCNT là thông tin công khai; chỉ dùng làm giá tham chiếu, phân tích thị trường.
