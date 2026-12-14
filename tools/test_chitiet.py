# -*- coding: utf-8 -*-
"""Thử phần mở trang chi tiết trên 1 trang KHLCNT + 1 trang YCBG (không ghi sheet, không nhắn tin)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scraper as S
from selenium.webdriver.support.ui import WebDriverWait

S.MODES["YCBG"]["pages"] = 1
S.MODES["KHLCNT"]["pages"] = 2
d = S.setup_driver(); w = WebDriverWait(d, 45)
raw = []
try:
  for m in ("KHLCNT", "YCBG"):
    raw += S.scrape_mode(d, w, m)
finally:
  d.quit()
_, mobi, hn = S.process(raw)
cand = {}
for r in mobi + hn:
  cand.setdefault(r["Mã TBMT"], r)
k = [r for r in cand.values() if r["Loại"] == "KHLCNT"][:3]
y = [r for r in cand.values() if r["Loại"] == "YCBG"][:3]
print(f"Ứng viên: {len(k)} KHLCNT, {len(y)} YCBG")
S.enrich_rows(k + y, [mobi, hn])
for r in k + y:
  print("\n====", r["Loại"], r["Mã TBMT"], r["Tên gói thầu"][:100])
  for c in ["Địa điểm", "Quảng Ngãi", "Đóng thầu", "Dự toán", "Hình thức LCNT", S.DETAIL_KEY, "_hot", "_file"]:
    print(f"   {c}: {r.get(c)}")
# In nội dung trang KHLCNT đầu tiên để xem trường địa điểm
if k:
  d = S.setup_driver(); d.get(k[0]["Link chi tiết"]); import time; time.sleep(15)
  print("\n=== BODY KHLCNT ===\n" + d.find_element(S.By.TAG_NAME, "body").text[600:3500]); d.quit()
print("\nFile tải về:", os.listdir(S.DOWNLOAD_DIR) if os.path.isdir(S.DOWNLOAD_DIR) else [])
