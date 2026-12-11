# -*- coding: utf-8 -*-
"""
TRA CỨU GÓI THẦU MUASAMCONG - BẢN RIÊNG CHO MOBIFONE & CÔNG TY HỮU NHÂN
=======================================================================
Chạy tự động trên GitHub Actions (2 giờ/lần) hoặc chạy tay trên máy tính.

Kết quả ghi vào Google Sheets (4 tab):
  1. "Tất cả gói thầu"            - mọi gói mới đăng trong N ngày gần nhất
  2. "Gợi ý cho MobiFone"            - gói phù hợp sản phẩm/giải pháp MobiFone
  3. "Hữu Nhân có thể cung cấp" (tab mới)   - gói khớp ngành nghề ĐKKD của
                                    CÔNG TY TNHH KỸ THUẬT VÀ THƯƠNG MẠI HỮU NHÂN
  4. "Nhật ký chạy"               - lịch sử mỗi lần quét

Chống trùng: đọc cột "Mã TBMT" đang có trên từng tab Google Sheets, nên
KHÔNG cần file SQLite (GitHub Actions không giữ file giữa các lần chạy).
Gói mới được chèn lên ĐẦU sheet (ngay dưới tiêu đề).

Biến môi trường:
  GOOGLE_CREDENTIALS : nội dung JSON của service account (GitHub Secret)
  SPREADSHEET_ID     : ID Google Sheet (GitHub Secret)
  DAYS_BACK          : số ngày quét lùi (mặc định 2)
  LIMIT_PAGES        : số trang tối đa (mặc định 40)
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

# ==============================================================================
# 1. CẤU HÌNH
# ==============================================================================
URL = os.getenv(
    "MSC_URL",
    "https://muasamcong.mof.gov.vn/web/guest/contractor-selection?render=index",
)
LIMIT_PAGES = int(os.getenv("LIMIT_PAGES", "40"))
DAYS_BACK = int(os.getenv("DAYS_BACK", "2"))  # 0 = không lọc theo ngày
PAGE_WAIT = 5
EARLY_STOP_OLD_PAGES = 2
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "").strip()  # đặt trong GitHub Secret
OUTPUT_DIR = os.getenv("OUTPUT_DIR", "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)
LOCAL_CREDS_FILE = os.getenv("GOOGLE_CREDS_FILE", "credentials.json")
GSHEET_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

TAB_ALL = "Tất cả gói thầu"
TAB_MOBI = "Gợi ý cho MobiFone"  # dùng lại tab cũ để giữ lịch sử
TAB_HN = "Hữu Nhân có thể cung cấp"
TAB_LOG = "Nhật ký chạy"

COLS_BASE = [
    "Mã TBMT", "Tên gói thầu", "Chủ đầu tư", "Lĩnh vực", "Ngày đăng",
    "Đóng thầu", "Địa điểm", "Quảng Ngãi", "Link chi tiết", "Ngày phát hiện",
]
COLS_MOBI = COLS_BASE + ["Điểm phù hợp", "Nhóm giải pháp MobiFone"]
COLS_HN = COLS_BASE + ["Điểm phù hợp", "Ngành nghề Hữu Nhân (mã ngành)"]


# ==============================================================================
# 2. BỘ SO KHỚP TỪ KHÓA (có ranh giới từ, tránh "ai" khớp "mai", "sim" khớp "simple")
# ==============================================================================
def _norm(s):
  return re.sub(r"\s+", " ", str(s or "")).lower().strip()


def _compile(keywords):
  pats = []
  for kw in keywords:
    k = re.escape(_norm(kw))
    pats.append(re.compile(rf"(?<!\w){k}(?!\w)"))
  return pats


def _hits(text, compiled):
  return sum(1 for p in compiled if p.search(text))


# --- 2.1 MobiFone: sản phẩm, giải pháp số, hạ tầng viễn thông -----------------
MOBI_GROUPS = {
    "Viễn thông & Kênh truyền": [
        "viễn thông", "BTS", "trạm phát sóng", "truyền dẫn", "cáp quang",
        "kênh truyền", "kênh thuê riêng", "leased line", "internet",
        "đường truyền", "wifi", "sim", "SMS", "brandname", "tổng đài",
        "VoIP", "hội nghị trực tuyến", "hội nghị truyền hình",
        "mạng truyền số liệu chuyên dùng",
    ],
    "Chuyển đổi số & Chính quyền số": [
        "chuyển đổi số", "chính quyền số", "dịch vụ công", "một cửa",
        "đô thị thông minh", "IOC", "trung tâm điều hành", "số hóa",
        "cơ sở dữ liệu", "định danh", "VNeID", "đề án 06", "kiosk",
        "phần mềm", "nền tảng", "hóa đơn điện tử", "chữ ký số",
        "chữ ký điện tử", "giáo dục số", "y tế số", "camera giám sát",
        "camera AI", "kỹ năng số", "bình dân học vụ số",
    ],
    "Cloud & An toàn thông tin": [
        "cloud", "điện toán đám mây", "data center", "trung tâm dữ liệu",
        "máy chủ", "server", "lưu trữ", "an toàn thông tin", "an ninh mạng",
        "bảo mật", "rà quét", "giám sát an toàn", "SOC", "hạ tầng số",
        "hạ tầng mạng", "hạ tầng CNTT", "CNTT", "công nghệ thông tin",
    ],
    "Thiết bị mạng & Hạ tầng trạm": [
        "switch", "router", "access point", "module SFP", "media converter",
        "ODF", "măng xông", "thiết bị mạng", "tủ rack", "tủ nguồn",
        "ắc quy", "acquy", "UPS", "chống sét", "tiếp địa", "máy phát điện",
        "cột ăng ten", "cột viễn thông", "OTDR", "màn hình ghép",
        "màn hình LED",
    ],
}

# --- 2.2 Hữu Nhân: bám đúng 11 ngành nghề trong Giấy đề nghị ĐKDN ------------
HN_GROUPS = {
    "Thiết bị điện tử, viễn thông (4652)": [
        "thiết bị viễn thông", "linh kiện điện tử", "thiết bị điện tử",
        "switch", "router", "access point", "bộ phát wifi", "wifi",
        "module SFP", "SFP", "media converter", "cáp quang", "cáp mạng",
        "dây nhảy", "ODF", "măng xông", "thiết bị mạng", "camera",
        "đầu ghi", "tổng đài", "điện thoại IP", "VoIP", "bộ đàm",
        "loa", "âm thanh", "micro", "hội nghị truyền hình",
        "hội nghị trực tuyến", "thiết bị truyền thanh", "truyền thanh",
    ],
    "Máy tính, thiết bị ngoại vi & phần mềm (4651/4740)": [
        "máy tính", "máy vi tính", "laptop", "máy tính xách tay",
        "máy tính để bàn", "máy chủ", "server", "máy in", "máy scan",
        "máy quét", "máy chiếu", "màn hình", "ổ cứng", "thiết bị lưu trữ",
        "UPS", "bộ lưu điện", "linh kiện máy tính", "thiết bị CNTT",
        "thiết bị công nghệ thông tin", "thiết bị tin học", "phần mềm",
        "bản quyền", "license", "phần mềm diệt virus", "kiosk", "tivi",
        "smart tv", "màn hình tương tác", "bảng tương tác",
    ],
    "Máy móc, thiết bị khác (4659)": [
        "máy photocopy", "máy photo", "máy hủy tài liệu", "máy phát điện",
        "điều hòa", "điều hoà", "máy lạnh", "thiết bị văn phòng",
        "máy chấm công", "thiết bị phòng họp",
    ],
    "Nội thất văn phòng (4642)": [
        "bàn ghế", "bàn làm việc", "ghế làm việc", "tủ hồ sơ",
        "tủ tài liệu", "kệ hồ sơ", "giá hồ sơ", "nội thất", "giường",
        "bàn họp", "tủ sắt", "bàn ghế học sinh",
    ],
    "Xây dựng công trình viễn thông (4223)": [
        "công trình viễn thông", "tuyến cáp", "kéo cáp", "hạ ngầm",
        "ngầm hóa", "cống bể", "cột ăng ten", "cột viễn thông", "trạm BTS",
        "BTS", "di dời cáp", "chỉnh trang cáp", "hạ tầng mạng",
        "hạ tầng viễn thông", "hệ thống mạng LAN", "mạng LAN",
        "cáp thông tin",
    ],
    "Lắp đặt hệ thống điện (4321)": [
        "lắp đặt điện", "hệ thống điện", "điện chiếu sáng", "chiếu sáng",
        "chống sét", "tiếp địa", "tủ điện", "cáp điện", "điện năng lượng mặt trời",
        "pin năng lượng mặt trời", "điện mặt trời", "solar",
    ],
    "Sửa chữa, bảo dưỡng thiết bị điện (3314)": [
        "sửa chữa thiết bị", "bảo dưỡng thiết bị", "bảo trì thiết bị",
        "sửa chữa máy", "bảo dưỡng máy", "bảo trì máy", "bảo trì hệ thống",
        "bảo dưỡng điều hòa", "bảo dưỡng máy phát điện",
        "sửa chữa máy tính", "bảo trì máy tính",
    ],
    "Tư vấn & dịch vụ CNTT (6220/6290)": [
        "tư vấn công nghệ thông tin", "tư vấn CNTT", "tư vấn chuyển đổi số",
        "dịch vụ công nghệ thông tin", "dịch vụ CNTT", "thuê dịch vụ CNTT",
        "quản trị hệ thống", "quản trị mạng", "an toàn thông tin",
        "an ninh mạng", "rà quét", "kiểm tra đánh giá", "cấp độ an toàn",
        "hồ sơ đề xuất cấp độ", "số hóa", "cài đặt", "website",
        "cổng thông tin điện tử", "trang thông tin điện tử",
        "hạ tầng CNTT", "chuyển đổi số",
    ],
    "Tập huấn kỹ năng số, CĐS, AI (8559)": [
        "kỹ năng số", "tập huấn chuyển đổi số", "bồi dưỡng chuyển đổi số",
        "đào tạo chuyển đổi số", "tập huấn công nghệ thông tin",
        "tập huấn CNTT", "bồi dưỡng CNTT", "trí tuệ nhân tạo", "AI",
        "bình dân học vụ số", "tập huấn an toàn thông tin",
        "nâng cao nhận thức an toàn thông tin",
    ],
}

# Từ khóa nhiễu: gói xây lắp/dược/y tế quy mô lớn không thuộc năng lực
HN_EXCLUDE = [
    "thuốc", "vắc xin", "hóa chất xét nghiệm", "vật tư y tế", "sinh phẩm",
    "suất ăn", "thức ăn", "lương thực", "giống cây", "phân bón",
]

MOBI_TIER5 = _compile([
    "chuyển đổi số", "chính quyền số", "an toàn thông tin", "kênh truyền",
    "truyền dẫn", "cáp quang", "trung tâm dữ liệu", "IOC",
    "hạ tầng mạng", "hạ tầng số", "cloud", "điện toán đám mây",
    "hội nghị truyền hình", "camera AI", "đô thị thông minh",
])
GOV_HINTS = _compile([
    "ubnd", "ủy ban nhân dân", "sở", "công an", "bệnh viện", "trường",
    "trung tâm", "ban quản lý", "văn phòng", "huyện ủy", "tỉnh ủy",
    "đảng ủy",
])

MOBI_C = {g: _compile(k) for g, k in MOBI_GROUPS.items()}
HN_C = {g: _compile(k) for g, k in HN_GROUPS.items()}
HN_EXCLUDE_C = _compile(HN_EXCLUDE)
QNG_C = _compile(["quảng ngãi"])


def classify(text, groups_c):
  return [g for g, pats in groups_c.items() if _hits(text, pats)]


def score_mobi(text, groups):
  s = 1.0 + 1.0 * len(groups) + 1.0 * min(_hits(text, MOBI_TIER5), 2)
  if _hits(text, GOV_HINTS):
    s += 0.5
  return int(min(round(s), 5))


def score_hn(text, groups, is_qng):
  s = 2 + (len(groups) - 1) + (1 if is_qng else 0)
  return int(max(1, min(s, 5)))


# ==============================================================================
# 3. TIỆN ÍCH
# ==============================================================================
def get_v(label, text):
  if label not in text:
    return "N/A"
  return text.split(label, 1)[1].split("\n")[0].replace(":", "", 1).strip()


def parse_date(date_str):
  m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", str(date_str))
  if m:
    try:
      return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
      return None
  m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", str(date_str))
  if m:
    try:
      return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
      return None
  return None


def is_recent(date_str, days_back):
  """So sánh theo NGÀY: DAYS_BACK=2 -> lấy hôm nay, hôm qua, hôm kia."""
  if days_back == 0:
    return True
  dt = parse_date(date_str)
  if dt is None:
    return True
  return dt.date() >= (datetime.now() - timedelta(days=days_back)).date()


# ==============================================================================
# 4. SELENIUM (Chrome có sẵn trên runner Ubuntu; Selenium Manager tự tải driver)
# ==============================================================================
def setup_driver():
  options = Options()
  options.add_argument("--headless=new")
  options.add_argument("--no-sandbox")
  options.add_argument("--disable-dev-shm-usage")
  options.add_argument("--disable-gpu")
  options.add_argument("--disable-blink-features=AutomationControlled")
  options.add_argument("--window-size=1920,1080")
  options.add_argument("--lang=vi-VN")
  options.add_argument(
      "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      " (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
  )
  driver = webdriver.Chrome(options=options)
  driver.set_page_load_timeout(90)
  driver.execute_cdp_cmd(
      "Page.addScriptToEvaluateOnNewDocument",
      {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"},
  )
  return driver


def dump_debug(driver, tag):
  try:
    driver.save_screenshot(os.path.join(OUTPUT_DIR, f"debug_{tag}.png"))
    with open(os.path.join(OUTPUT_DIR, f"debug_{tag}.html"), "w", encoding="utf-8") as f:
      f.write(driver.page_source)
  except Exception:
    pass


def scrape():
  driver = setup_driver()
  wait = WebDriverWait(driver, 45)
  data = []
  error = None
  try:
    print("🚀 Truy cập Hệ thống mạng đấu thầu quốc gia...")
    for attempt in range(3):
      try:
        driver.get(URL)
        wait.until(EC.presence_of_element_located(
            (By.CLASS_NAME, "content__body__left__item")))
        break
      except Exception as e:
        print(f"   ⚠️ Lần {attempt + 1} chưa tải được trang: {e.__class__.__name__}")
        if attempt == 2:
          dump_debug(driver, "load_fail")
          raise
        time.sleep(10)

    try:
      select_el = wait.until(EC.presence_of_element_located(
          (By.XPATH, "//select[option[@value='50']]")))
      Select(select_el).select_by_value("50")
      time.sleep(3)
      print("✅ Hiển thị 50 gói/trang.")
    except Exception as e:
      print(f"⚠️ Không đổi được số bản ghi/trang (dùng mặc định): {e.__class__.__name__}")

    try:
      nums = [int(x.text) for x in driver.find_elements(By.CSS_SELECTOR, "li.number")
              if x.text.strip().isdigit()]
      max_page = min(max(nums), LIMIT_PAGES) if nums else LIMIT_PAGES
    except Exception:
      max_page = LIMIT_PAGES
    print(f"📡 Quét tối đa {max_page} trang, lấy gói đăng trong {DAYS_BACK} ngày gần nhất.")

    consecutive_old = 0
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
    for page in range(1, max_page + 1):
      wait.until(EC.presence_of_element_located(
          (By.CLASS_NAME, "content__body__left__item")))
      time.sleep(1.5)
      items = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
      added = old = 0
      for item in items:
        try:
          full = item.text
          try:
            link = item.find_element(By.TAG_NAME, "a").get_attribute("href") or "N/A"
          except Exception:
            link = "N/A"
          try:
            ten = item.find_element(By.TAG_NAME, "h5").text.strip()
          except Exception:
            ten = get_v("Tên gói thầu", full)
          ngay_dang = get_v("Ngày đăng tải thông báo", full)
          if DAYS_BACK > 0 and not is_recent(ngay_dang, DAYS_BACK):
            old += 1
            continue
          dong_thau = (get_v("Thời điểm đóng thầu", full)
                       if "Thời điểm đóng thầu" in full
                       else get_v("Thời điểm bắt đầu chào giá trực tuyến", full))
          data.append({
              "Mã TBMT": get_v("Mã TBMT", full),
              "Tên gói thầu": ten,
              "Chủ đầu tư": get_v("Chủ đầu tư", full),
              "Lĩnh vực": get_v("Lĩnh vực", full),
              "Ngày đăng": ngay_dang,
              "Đóng thầu": dong_thau,
              "Địa điểm": get_v("Địa điểm", full),
              "Link chi tiết": link,
              "Ngày phát hiện": now_str,
          })
          added += 1
        except Exception:
          continue
      print(f"📄 Trang {page}/{max_page}: lấy {added}/{len(items)} gói (cũ: {old}).")

      if DAYS_BACK > 0 and items and old == len(items):
        consecutive_old += 1
        if consecutive_old >= EARLY_STOP_OLD_PAGES:
          print(f"⏹️ {EARLY_STOP_OLD_PAGES} trang liên tiếp toàn gói cũ -> dừng.")
          break
      else:
        consecutive_old = 0

      if page >= max_page:
        break
      moved = False
      for attempt in range(3):
        try:
          btn = wait.until(EC.presence_of_element_located((By.CLASS_NAME, "btn-next")))
          if (btn.get_attribute("disabled") is not None
              or "disabled" in (btn.get_attribute("class") or "")
              or not btn.is_enabled()):
            print("⛔ Đã tới trang cuối.")
            break
          driver.execute_script("arguments[0].click();", btn)
          WebDriverWait(driver, 30).until(EC.staleness_of(items[0]))
          moved = True
          break
        except Exception:
          time.sleep(PAGE_WAIT)
      if not moved:
        break
  except Exception as e:
    error = f"{e.__class__.__name__}: {str(e)[:300]}"
    print(f"❌ Lỗi khi quét: {error}")
    dump_debug(driver, "error")
  finally:
    driver.quit()
  return data, error


# ==============================================================================
# 5. PHÂN LOẠI
# ==============================================================================
def process(raw):
  dedup = {}
  for it in raw:
    ma = str(it.get("Mã TBMT", "")).strip()
    if ma and ma != "N/A" and ma not in dedup:
      dedup[ma] = it
  all_rows, mobi_rows, hn_rows = [], [], []
  for it in dedup.values():
    text = _norm(f"{it['Tên gói thầu']} {it['Lĩnh vực']}")
    where = _norm(f"{it['Địa điểm']} {it['Chủ đầu tư']}")
    is_qng = bool(_hits(where, QNG_C))
    it["Quảng Ngãi"] = "✅" if is_qng else ""
    all_rows.append(it)

    mg = classify(text, MOBI_C)
    if mg:
      r = dict(it)
      sc = score_mobi(text + " " + where, mg)
      r["Điểm phù hợp"] = "⭐" * sc
      r["Nhóm giải pháp MobiFone"] = " | ".join(mg)
      r["_s"] = sc + (0.5 if is_qng else 0)
      mobi_rows.append(r)

    hg = classify(text, HN_C)
    if hg and not _hits(text, HN_EXCLUDE_C):
      r = dict(it)
      sc = score_hn(text, hg, is_qng)
      r["Điểm phù hợp"] = "⭐" * sc
      r["Ngành nghề Hữu Nhân (mã ngành)"] = " | ".join(hg)
      r["_s"] = sc
      hn_rows.append(r)

  mobi_rows.sort(key=lambda r: r["_s"], reverse=True)
  hn_rows.sort(key=lambda r: r["_s"], reverse=True)
  return all_rows, mobi_rows, hn_rows


# ==============================================================================
# 6. GOOGLE SHEETS (chống trùng bằng cột Mã TBMT, chèn gói mới lên đầu)
# ==============================================================================
def open_spreadsheet():
  import gspread
  from google.oauth2.service_account import Credentials

  if not SPREADSHEET_ID:
    print("⚠️ Chưa đặt SPREADSHEET_ID -> bỏ qua đồng bộ Google Sheets.")
    return None
  raw = os.getenv("GOOGLE_CREDENTIALS", "").strip()
  if raw:
    creds = Credentials.from_service_account_info(json.loads(raw), scopes=GSHEET_SCOPES)
  elif os.path.exists(LOCAL_CREDS_FILE):
    creds = Credentials.from_service_account_file(LOCAL_CREDS_FILE, scopes=GSHEET_SCOPES)
  else:
    print("⚠️ Không có GOOGLE_CREDENTIALS -> bỏ qua đồng bộ Google Sheets.")
    return None
  return gspread.authorize(creds).open_by_key(SPREADSHEET_ID)


def get_ws(sh, name, ncols):
  import gspread
  try:
    return sh.worksheet(name)
  except gspread.exceptions.WorksheetNotFound:
    return sh.add_worksheet(title=name, rows=1000, cols=ncols + 2)


def push_new(sh, tab, rows, headers):
  import gspread
  ws = get_ws(sh, tab, len(headers))
  header = ws.row_values(1)
  if not header:
    ws.update(values=[headers], range_name="A1")
    ws.format("1:1", {"textFormat": {"bold": True}})
    ws.freeze(rows=1)
    header = headers
  # Tab cũ thiếu cột mới (VD "Quảng Ngãi") -> bổ sung tiêu đề vào cuối hàng 1
  missing = [c for c in headers if c not in header]
  if missing:
    if ws.col_count < len(header) + len(missing):
      ws.add_cols(len(header) + len(missing) - ws.col_count)
    start = gspread.utils.rowcol_to_a1(1, len(header) + 1)
    ws.update(values=[missing], range_name=start)
    header = header + missing
    print(f"   ➕ {tab}: thêm cột {missing}")
  key_col = header.index("Mã TBMT") + 1 if "Mã TBMT" in header else 1
  existing = {v.strip() for v in ws.col_values(key_col)[1:] if v.strip()}
  new = [r for r in rows if r["Mã TBMT"] not in existing]
  if not new:
    print(f"   ☁️ {tab}: không có gói mới.")
    return []
  values = [[str(r.get(c, "")) for c in header] for r in new]
  ws.insert_rows(values, row=2, value_input_option="USER_ENTERED")
  print(f"   ☁️ {tab}: chèn {len(new)} gói mới lên đầu sheet.")
  return new


def write_log(sh, row):
  ws = get_ws(sh, TAB_LOG, 8)
  if not ws.row_values(1):
    ws.update(values=[["Thời gian chạy", "Số gói quét", "Mới - Tất cả",
                       "Mới - MobiFone", "Mới - Hữu Nhân", "Trạng thái"]],
              range_name="A1")
  ws.insert_rows([row], row=2, value_input_option="USER_ENTERED")


def save_excel(all_rows, mobi_rows, hn_rows):
  import pandas as pd
  path = os.path.join(OUTPUT_DIR, f"muasamcong_{datetime.now():%Y%m%d_%H%M}.xlsx")
  with pd.ExcelWriter(path, engine="openpyxl") as w:
    pd.DataFrame(all_rows, columns=COLS_BASE).to_excel(w, sheet_name=TAB_ALL, index=False)
    pd.DataFrame(mobi_rows, columns=COLS_MOBI).to_excel(w, sheet_name=TAB_MOBI, index=False)
    pd.DataFrame(hn_rows, columns=COLS_HN).to_excel(w, sheet_name=TAB_HN[:31], index=False)
  return path


# ==============================================================================
# 8. MAIN
# ==============================================================================
# ==============================================================================
# 7. BÁO CÁO TELEGRAM (chỉ gửi khi có gói MobiFone / Hữu Nhân MỚI hoặc khi lỗi)
# ==============================================================================
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT_IDS = [c.strip() for c in os.getenv("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
TG_MAX_PER_GROUP = int(os.getenv("TG_MAX_PER_GROUP", "15"))


def _tg(method, **params):
  import requests
  r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/{method}", json=params, timeout=30)
  return r.json()


def _tg_chat_ids():
  """Chưa khai TELEGRAM_CHAT_ID -> lấy chat đã nhắn /start cho bot trong 24h qua."""
  if TG_CHAT_IDS:
    return TG_CHAT_IDS
  me = _tg("getMe")
  print(f"   🤖 Bot Telegram: @{me.get('result', {}).get('username')}" if me.get("ok")
        else f"   ⚠️ Token Telegram không hợp lệ: {me.get('description')}")
  upd = _tg("getUpdates")
  if not upd.get("ok"):
    print(f"   ⚠️ getUpdates lỗi: {upd.get('description')}")
  ids = []
  for u in upd.get("result", []):
    chat = (u.get("message") or u.get("my_chat_member") or {}).get("chat") or {}
    if chat.get("id") and str(chat["id"]) not in ids:
      ids.append(str(chat["id"]))
      print(f"   📱 Tìm thấy chat Telegram: {chat['id']} ({chat.get('title') or chat.get('first_name', '')})"
            " -> nên lưu vào secret TELEGRAM_CHAT_ID")
  return ids


def _esc(s):
  return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _fmt_item(i, r, extra_key):
  qng = "📍 " if r.get("Quảng Ngãi") else ""
  ten = _esc(r.get("Tên gói thầu", ""))[:180]
  link = r.get("Link chi tiết", "")
  title = f'<a href="{_esc(link)}">{ten}</a>' if link.startswith("http") else ten
  return (f"{i}. {qng}{title}\n"
          f"   🏛 {_esc(r.get('Chủ đầu tư'))[:90]}\n"
          f"   ⏰ Đóng thầu: {_esc(r.get('Đóng thầu'))} | {r.get('Điểm phù hợp', '')}\n"
          f"   🏷 {_esc(r.get(extra_key))[:120]}")


def _section(title, rows, extra_key):
  if not rows:
    return []
  rows = sorted(rows, key=lambda r: (bool(r.get("Quảng Ngãi")), len(r.get("Điểm phù hợp", ""))),
                reverse=True)
  parts = [f"<b>{title} – {len(rows)} gói mới</b>"]
  parts += [_fmt_item(i, r, extra_key) for i, r in enumerate(rows[:TG_MAX_PER_GROUP], 1)]
  if len(rows) > TG_MAX_PER_GROUP:
    parts.append(f"… và {len(rows) - TG_MAX_PER_GROUP} gói khác (xem Google Sheet).")
  return parts


def notify_telegram(new_mobi, new_hn, n_all, error=None):
  if not TG_TOKEN:
    return
  try:
    chat_ids = _tg_chat_ids()
    if not chat_ids:
      print("   ⚠️ Telegram: chưa có chat nào. Hãy nhắn /start cho bot rồi chạy lại.")
      return
    if error:
      blocks = [f"❌ <b>Bot muasamcong lỗi</b> lúc {datetime.now():%H:%M %d/%m}\n{_esc(error)}"]
    elif not new_mobi and not new_hn:
      if os.getenv("RUN_EVENT") != "workflow_dispatch":
        return  # chạy theo lịch, không có gói phù hợp mới -> không làm phiền
      blocks = [f"✅ <b>Bot muasamcong hoạt động bình thường</b> – {datetime.now():%H:%M %d/%m/%Y}\n"
                f"Lần quét này có {n_all} gói mới, chưa có gói MobiFone/Hữu Nhân mới."]
    else:
      blocks = [f"📢 <b>GÓI THẦU MỚI</b> – {datetime.now():%H:%M %d/%m/%Y}\n"
                f"Tổng gói mới: {n_all} | MobiFone: {len(new_mobi)} | Hữu Nhân: {len(new_hn)}\n"
                "📍 = trên địa bàn Quảng Ngãi"]
      blocks += _section("📱 MOBIFONE", new_mobi, "Nhóm giải pháp MobiFone")
      blocks += _section("🛠 HỮU NHÂN", new_hn, "Ngành nghề Hữu Nhân (mã ngành)")
    # Ghép thành các tin nhắn <= 4000 ký tự
    # Telegram giới hạn 4096 ký tự HIỂN THỊ (link trong thẻ <a> không tính)
    vis = lambda t: len(re.sub(r"<[^>]+>", "", t))
    msgs, cur = [], ""
    for b in blocks:
      if cur and vis(cur) + vis(b) + 2 > 3800:
        msgs.append(cur)
        cur = ""
      cur += b + "\n\n"
    if cur.strip():
      msgs.append(cur)
    for cid in chat_ids:
      for m in msgs:
        res = _tg("sendMessage", chat_id=cid, text=m, parse_mode="HTML",
                  disable_web_page_preview=True)
        if not res.get("ok"):
          print(f"   ⚠️ Telegram lỗi ({cid}): {res.get('description')}")
        time.sleep(1)
    print(f"   📨 Đã gửi {len(msgs)} tin Telegram tới {len(chat_ids)} chat.")
  except Exception as e:
    print(f"   ⚠️ Không gửi được Telegram: {e}")


def main():
  started = datetime.now().strftime("%d/%m/%Y %H:%M")
  raw, error = scrape()
  all_rows, mobi_rows, hn_rows = process(raw)
  print(f"\n📊 Quét {len(all_rows)} gói | MobiFone: {len(mobi_rows)} | Hữu Nhân: {len(hn_rows)}")

  if all_rows:
    print(f"📂 Excel: {save_excel(all_rows, mobi_rows, hn_rows)}")

  n_all = n_mobi = n_hn = 0
  new_mobi, new_hn = [], []
  sh = open_spreadsheet()
  if sh is not None:
    print("\n☁️ Đồng bộ Google Sheets...")
    if all_rows:
      n_all = len(push_new(sh, TAB_ALL, all_rows, COLS_BASE))
      new_mobi = push_new(sh, TAB_MOBI, mobi_rows, COLS_MOBI)
      new_hn = push_new(sh, TAB_HN, hn_rows, COLS_HN)
      n_mobi, n_hn = len(new_mobi), len(new_hn)
    status = "OK" if not error else f"LỖI: {error}"
    if not all_rows and not error:
      status = "OK - không có gói trong khoảng ngày"
    write_log(sh, [started, len(all_rows), n_all, n_mobi, n_hn, status])

  notify_telegram(new_mobi, new_hn, n_all, error if not all_rows else None)
  print(f"\n🏁 Hoàn tất. Mới: {n_all} (Tất cả) / {n_mobi} (MobiFone) / {n_hn} (Hữu Nhân)")
  if error and not all_rows:
    sys.exit(1)  # báo đỏ trên GitHub Actions để biết lần chạy hỏng


if __name__ == "__main__":
  main()
