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
DOWNLOAD_DIR = os.path.join(OUTPUT_DIR, "files")
ENRICH_MAX = int(os.getenv("ENRICH_MAX", "40"))  # số YCBG/KHLCNT mới mở trang chi tiết mỗi lần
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
    "Mã TBMT", "Loại", "Tên gói thầu", "Chủ đầu tư", "Lĩnh vực", "Ngày đăng",
    "Đóng thầu", "Địa điểm", "Quảng Ngãi", "Link chi tiết", "Ngày phát hiện",
    "Dự toán",
]
COLS_DETAIL = ["Hình thức LCNT", "Chi tiết (QĐ phê duyệt / hạn báo giá / gói liên quan)"]
COLS_MOBI = COLS_BASE + ["Điểm phù hợp", "Nhóm giải pháp MobiFone"] + COLS_DETAIL
COLS_HN = COLS_BASE + ["Điểm phù hợp", "Ngành nghề Hữu Nhân (mã ngành)"] + COLS_DETAIL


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
        "máy chủ", "server", "lưu trữ dữ liệu", "thiết bị lưu trữ", "hệ thống lưu trữ", "an toàn thông tin", "an ninh mạng",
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
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
      " (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def setup_driver():
  options = Options()
  options.add_argument("--headless=new")
  options.add_argument("--no-sandbox")
  options.add_argument("--disable-dev-shm-usage")
  options.add_argument("--disable-gpu")
  options.add_argument("--disable-blink-features=AutomationControlled")
  options.add_argument("--window-size=1920,1080")
  options.add_argument("--lang=vi-VN")
  options.add_argument("user-agent=" + UA)
  os.makedirs(DOWNLOAD_DIR, exist_ok=True)
  options.add_experimental_option("prefs", {
      "download.default_directory": os.path.abspath(DOWNLOAD_DIR),
      "download.prompt_for_download": False,
      "plugins.always_open_pdf_externally": True,
  })
  driver = webdriver.Chrome(options=options)
  driver.set_page_load_timeout(90)
  try:
    driver.execute_cdp_cmd("Browser.setDownloadBehavior",
                           {"behavior": "allow", "downloadPath": os.path.abspath(DOWNLOAD_DIR)})
  except Exception:
    pass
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


# Các chế độ tìm kiếm trên trang (radio name="searchWith")
MODES = {
    "TBMT": {"radio": "notifyNo,bidName", "code": "Mã TBMT",
             "date": "Ngày đăng tải thông báo",
             "days": DAYS_BACK, "pages": LIMIT_PAGES},
    "YCBG": {"radio": "notifyNo,name", "code": "Mã YCBG", "date": "Ngày đăng tải",
             "days": int(os.getenv("DAYS_BACK_PHU", "1")),
             "pages": int(os.getenv("LIMIT_PAGES_PHU", "30"))},
    "KHLCNT": {"radio": "planNo,name", "code": "Mã KHLCNT", "date": "Ngày đăng tải",
               "days": int(os.getenv("DAYS_BACK_PHU", "1")),
               "pages": int(os.getenv("LIMIT_PAGES_PHU", "30"))},
}
SCRAPE_MODES = [m.strip() for m in os.getenv("SCRAPE_MODES", "TBMT,YCBG,KHLCNT").split(",") if m.strip()]


def get_block(label, text, n=2):
  """Giá trị nằm ở các dòng SAU nhãn (VD 'Thời điểm đóng thầu ⏎ 11:00 ⏎ 23/12/2026')."""
  lines = [x.strip() for x in text.split("\n")]
  for i, ln in enumerate(lines):
    if ln.startswith(label):
      rest = ln[len(label):].replace(":", "", 1).strip()
      if rest:
        return rest
      return " ".join(x for x in lines[i + 1:i + 1 + n] if x)
  return ""


def _money(text):
  m = re.search(r"(Dự toán mua sắm|Tổng mức đầu tư|Giá gói thầu)\s*:\s*([\d\.]+\s*VND)", text)
  return m.group(2) if m else ""


def parse_item(item, mode):
  cfg = MODES[mode]
  full = item.text
  try:
    link = item.find_element(By.TAG_NAME, "a").get_attribute("href") or "N/A"
  except Exception:
    link = "N/A"
  try:
    ten = item.find_element(By.TAG_NAME, "h5").text.strip()
  except Exception:
    ten = ""
  if not ten:
    lines = [x.strip() for x in full.split("\n") if x.strip()]
    # dòng tên là dòng đầu tiên không phải mã/trạng thái/nhãn
    # dòng 0 = mã; dòng 1 có thể là trạng thái ("Chưa đóng thầu", "Chưa hết hạn nhận báo giá"...)
    ten = next((x for x in lines[1:3] if not x.startswith(("Chưa ", "Đã ", "Đang ", "Hết "))), "N/A")
  code = get_v(cfg["code"], full)
  if mode == "KHLCNT":
    code = re.sub(r"-\d+$", "", code)  # bỏ hậu tố phiên bản để KH điều chỉnh không bị báo lại
  row = {
      "Mã TBMT": code,
      "Loại": mode,
      "Tên gói thầu": ten,
      "Chủ đầu tư": get_v("Chủ đầu tư", full),
      "Lĩnh vực": get_v("Lĩnh vực", full) if "Lĩnh vực" in full else get_v("Phân loại", full),
      "Ngày đăng": get_v(cfg["date"], full),
      "Đóng thầu": "",
      "Địa điểm": get_v("Địa điểm", full) if "Địa điểm" in full else "",
      "Dự toán": _money(full),
      "Link chi tiết": link,
  }
  if mode == "TBMT":
    if "Thời điểm đóng thầu" in full:
      row["Đóng thầu"] = get_block("Thời điểm đóng thầu", full)
    elif "Thời điểm kết thúc chào giá trực tuyến" in full:
      row["Đóng thầu"] = get_block("Thời điểm kết thúc chào giá trực tuyến", full)
      row["Loại"] = "Chào giá TT rút gọn"
  elif mode == "KHLCNT":
    row["Đóng thầu"] = "Phê duyệt KH: " + get_block("Thời điểm phê duyệt", full, 1)
  elif mode == "YCBG":
    row["Đóng thầu"] = "Xem hạn trong link"
  for k in row:
    if row[k] == "N/A":
      row[k] = "" if k != "Mã TBMT" else "N/A"
  return row


def _wait_items(driver, wait):
  wait.until(EC.presence_of_element_located((By.CLASS_NAME, "content__body__left__item")))


def _select_mode(driver, wait, mode):
  """Chọn chế độ tìm kiếm, bấm nút tìm; trả True nếu danh sách đúng loại."""
  cfg = MODES[mode]
  if mode != "TBMT":
    old = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
    ok = driver.execute_script(
        """const r=document.querySelector('input[name=searchWith][value="'+arguments[0]+'"]');
        if(!r) return false; const l=r.closest('label')||r.parentElement; (l||r).click();
        if(!r.checked) r.click();
        const b=document.querySelector('button.egp-hero__btn'); if(!b) return false; b.click(); return true;""",
        cfg["radio"])
    if not ok:
      print(f"   ⚠️ Không chọn được chế độ {mode}")
      return False
    try:
      if old:
        WebDriverWait(driver, 30).until(EC.staleness_of(old[0]))
    except Exception:
      pass
    _wait_items(driver, wait)
    time.sleep(2)
  try:
    sel = wait.until(EC.presence_of_element_located((By.XPATH, "//select[option[@value='50']]")))
    old = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
    Select(sel).select_by_value("50")
    try:
      WebDriverWait(driver, 20).until(EC.staleness_of(old[0]))
    except Exception:
      pass
    _wait_items(driver, wait)
    time.sleep(2)
  except Exception as e:
    print(f"   ⚠️ Không đổi được 50 bản ghi/trang: {e.__class__.__name__}")
  first = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
  if not first or cfg["code"] not in first[0].text:
    print(f"   ⚠️ Danh sách không phải {mode} (không thấy '{cfg['code']}') -> bỏ qua chế độ này")
    return False
  return True


def scrape_mode(driver, wait, mode):
  cfg = MODES[mode]
  data = []
  for attempt in range(3):
    try:
      driver.get(URL)
      _wait_items(driver, wait)
      break
    except Exception as e:
      print(f"   ⚠️ Lần {attempt + 1} chưa tải được trang: {e.__class__.__name__}")
      if attempt == 2:
        dump_debug(driver, f"load_fail_{mode}")
        raise
      time.sleep(10)
  time.sleep(2)
  if not _select_mode(driver, wait, mode):
    dump_debug(driver, f"mode_{mode}")
    return data
  try:
    nums = [int(x.text) for x in driver.find_elements(By.CSS_SELECTOR, "li.number")
            if x.text.strip().isdigit()]
    max_page = min(max(nums), cfg["pages"]) if nums else cfg["pages"]
  except Exception:
    max_page = cfg["pages"]
  print(f"📡 [{mode}] quét tối đa {max_page} trang, lấy tin đăng trong {cfg['days']} ngày gần nhất.")

  consecutive_old = 0
  now_str = datetime.now().strftime("%d/%m/%Y %H:%M")
  for page in range(1, max_page + 1):
    _wait_items(driver, wait)
    time.sleep(1.5)
    items = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
    added = old = 0
    for item in items:
      try:
        row = parse_item(item, mode)
        if cfg["days"] > 0 and not is_recent(row["Ngày đăng"], cfg["days"]):
          old += 1
          continue
        row["Ngày phát hiện"] = now_str
        data.append(row)
        added += 1
      except Exception:
        continue
    print(f"📄 [{mode}] Trang {page}/{max_page}: lấy {added}/{len(items)} (cũ: {old}).")
    if cfg["days"] > 0 and items and old == len(items):
      consecutive_old += 1
      if consecutive_old >= EARLY_STOP_OLD_PAGES:
        print(f"⏹️ [{mode}] {EARLY_STOP_OLD_PAGES} trang liên tiếp toàn tin cũ -> dừng.")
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
          print(f"⛔ [{mode}] Đã tới trang cuối.")
          break
        driver.execute_script("arguments[0].click();", btn)
        WebDriverWait(driver, 30).until(EC.staleness_of(items[0]))
        moved = True
        break
      except Exception:
        time.sleep(PAGE_WAIT)
    if not moved:
      break
  return data


def scrape():
  """Quét lần lượt các chế độ. Trả (dữ liệu, lỗi) - lỗi chỉ khi TBMT hỏng."""
  driver = setup_driver()
  wait = WebDriverWait(driver, 45)
  data, error = [], None
  print("🚀 Truy cập Hệ thống mạng đấu thầu quốc gia...")
  try:
    for mode in SCRAPE_MODES:
      try:
        rows = scrape_mode(driver, wait, mode)
        print(f"✅ [{mode}] thu được {len(rows)} tin.\n")
        data += rows
      except Exception as e:
        msg = f"{mode}: {e.__class__.__name__}: {str(e)[:200]}"
        print(f"❌ Lỗi khi quét {msg}")
        dump_debug(driver, f"error_{mode}")
        if mode == "TBMT":
          error = msg
  finally:
    driver.quit()
  return data, error


# ==============================================================================
# 4b. MỞ TRANG CHI TIẾT YCBG / KHLCNT (địa điểm, QĐ phê duyệt, hình thức LCNT, hạn báo giá, file)
# ==============================================================================
HINH_THUC_RE = re.compile(r"(Chỉ định thầu rút gọn|Chỉ định thầu|Đấu thầu rộng rãi|Đấu thầu hạn chế|"
                          r"Chào hàng cạnh tranh|Mua sắm trực tiếp|Tự thực hiện|Đàm phán giá|"
                          r"Lựa chọn nhà thầu trong trường hợp đặc biệt|Tham gia thực hiện của cộng đồng)")
DETAIL_KEY = COLS_DETAIL[1]
# 34 tỉnh/thành sau sắp xếp 2025 – dùng suy ra tỉnh khi trang không có "Địa điểm thực hiện"
TINH_34 = ["Hà Nội", "Hồ Chí Minh", "Hải Phòng", "Đà Nẵng", "Cần Thơ", "Huế", "Quảng Ngãi", "Gia Lai",
           "Đắk Lắk", "Khánh Hòa", "Lâm Đồng", "Đồng Nai", "Tây Ninh", "Đồng Tháp", "Vĩnh Long", "An Giang",
           "Cà Mau", "Quảng Trị", "Hà Tĩnh", "Nghệ An", "Thanh Hóa", "Ninh Bình", "Hưng Yên", "Bắc Ninh",
           "Quảng Ninh", "Thái Nguyên", "Phú Thọ", "Tuyên Quang", "Lào Cai", "Lạng Sơn", "Cao Bằng",
           "Điện Biên", "Lai Châu", "Sơn La"]
_TINH_RE = re.compile(r"(?:tỉnh|thành phố|tp\.?)\s+(" + "|".join(_norm(t) for t in TINH_34) + r")(?!\w)")


def guess_tinh(*texts):
  """Tìm 'tỉnh X'/'thành phố X' trong các đoạn chữ (ưu tiên đoạn đầu)."""
  for t in texts:
    m = _TINH_RE.findall(_norm(t or ""))
    if m:
      best = max(set(m), key=m.count)
      return next(x for x in TINH_34 if _norm(x) == best)
  return ""


def _wait_download(before, timeout=30):
  end = time.time() + timeout
  while time.time() < end:
    now = set(os.listdir(DOWNLOAD_DIR))
    new = [f for f in now - before if not f.endswith((".crdownload", ".tmp"))]
    if new and not any(f.endswith(".crdownload") for f in now):
      return os.path.join(DOWNLOAD_DIR, sorted(new)[0])
    time.sleep(1)
  return None


def _fetch_url(driver, url):
  """Tải file bằng requests, dùng cookie của trình duyệt."""
  import requests
  s = requests.Session()
  for c in driver.get_cookies():
    s.cookies.set(c["name"], c["value"], domain=c.get("domain"))
  rq = s.get(url, timeout=60, headers={"User-Agent": UA, "Referer": driver.current_url})
  if rq.status_code != 200 or not rq.content or rq.content[:15].lstrip().lower().startswith(b"<!doctype"):
    return None
  name = re.findall(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', rq.headers.get("content-disposition", ""))
  from urllib.parse import unquote
  name = unquote(name[0]) if name else (url.split("?")[0].rsplit("/", 1)[-1] or "file.pdf")
  path = os.path.join(DOWNLOAD_DIR, re.sub(r'[\\/:*?"<>|]', "_", name)[:120])
  with open(path, "wb") as f:
    f.write(rq.content)
  return path


def _click_text_and_download(driver, text, nth=0):
  before = set(os.listdir(DOWNLOAD_DIR))
  handles = set(driver.window_handles)
  # chọn phần tử SÂU NHẤT có đúng chữ đó (tránh bấm vào khung bao ngoài)
  info = driver.execute_script(
      """const t=arguments[0].trim();const ms=[...document.querySelectorAll('a,button,span,div,p,td,li,u,i,b')]
        .filter(e=>e.offsetParent&&(e.innerText||'').trim()===t);
        const leaves=ms.filter(e=>!ms.some(o=>o!==e&&e.contains(o)));
        const el=leaves[arguments[1]]||leaves[0];
        if(!el) return null; el.scrollIntoView({block:'center'});
        const c=el.closest('a,button')||el;
        const info=c.tagName+' href='+(c.getAttribute('href')||'')+' target='+(c.getAttribute('target')||'');
        c.click(); return info;""", text, nth)
  if not info:
    return None, "không thấy nút"
  f = _wait_download(before, 25)
  if f:
    return f, info
  # mở sang tab mới (file PDF xem trực tuyến) -> lấy URL tải bằng requests
  new = [h for h in driver.window_handles if h not in handles]
  main = driver.current_window_handle
  if new:
    try:
      driver.switch_to.window(new[0])
      time.sleep(3)
      url = driver.current_url
      info += f" | tab mới: {url[:150]}"
      if url.startswith("http"):
        f = _fetch_url(driver, url)
      driver.close()
    finally:
      driver.switch_to.window(main if main not in new else list(handles)[0])
  m = re.search(r"href=(https?://\S+)", info)
  if not f and m:
    f = _fetch_url(driver, m.group(1))
  return f, info


def _packages(driver):
  """Bảng 'Danh sách gói thầu' của KHLCNT -> list dict(ten, gia, hinh_thuc, bat_dau, tbmt)."""
  rows = driver.execute_script(
      """return [...document.querySelectorAll('table tr')].map(tr=>[...tr.querySelectorAll('td')]
          .map(td=>(td.innerText||'').trim())).filter(c=>c.length>=6);""") or []
  out = []
  for cells in rows:
    ht = next((c for c in cells if HINH_THUC_RE.fullmatch(c) or HINH_THUC_RE.match(c)), "")
    if not ht:
      continue
    gia = next((c for c in cells if re.fullmatch(r"\d{1,3}(\.\d{3})+", c)), "")
    bat_dau = next((c for c in cells if re.match(r"(Quý|Tháng)\s", c)), "")
    ten = cells[2] if len(cells) > 2 else ""
    tom_tat = cells[3] if len(cells) > 3 else ""
    out.append({"ten": ten, "tom_tat": tom_tat, "gia": gia, "hinh_thuc": HINH_THUC_RE.match(ht).group(1),
                "bat_dau": bat_dau, "tbmt": "Đã có TBMT" if "Đã có TBMT" in cells else ""})
  return out


def _packages_text(body):
  """Dự phòng: đọc phần 'Danh sách gói thầu' dạng chữ khi bảng không tách được ô."""
  sec = body.split("Danh sách gói thầu", 1)[-1] if "Danh sách gói thầu" in body else ""
  sec = re.split(r"\nThời gian đăng tải|\nQuay trở lại", sec)[0]
  out = []
  for ln in sec.split("\n"):
    m = HINH_THUC_RE.search(ln)
    if not m or not re.match(r"\s*\d+\s", ln):
      continue
    gia = re.findall(r"(?<![\d.])\d{1,3}(?:\.\d{3}){2,}(?![\d.])", ln)
    bd = re.search(r"((?:Quý|Tháng)\s+[^\s,]+(?:,\s*\d{4})?)", ln[m.end():])
    out.append({"ten": ln[:160], "tom_tat": "", "gia": gia[0] if gia else "", "hinh_thuc": m.group(1),
                "bat_dau": bd.group(1) if bd else "", "tbmt": "Đã có TBMT" if "Đã có TBMT" in ln else ""})
  return out


def enrich_detail(driver, row):
  """Mở link chi tiết, trả dict cập nhật cho row."""
  loai = row.get("Loại")
  need = "Danh sách gói thầu" if loai == "KHLCNT" else "Thời hạn tiếp nhận báo giá"
  body = ""
  for attempt in range(2):            # trang SPA đôi khi tải chậm -> mở lại 1 lần
    driver.get(row["Link chi tiết"])
    end = time.time() + 45
    while time.time() < end:
      body = driver.find_element(By.TAG_NAME, "body").text
      if need in body and "Chủ đầu tư" in body:
        break
      time.sleep(1.5)
    if need in body:
      break
  time.sleep(2)
  body = driver.find_element(By.TAG_NAME, "body").text
  body = body.split("\nCác trang liên quan", 1)[0]    # bỏ chân trang (địa chỉ Cục QLĐT…)
  if need not in body:
    raise RuntimeError("trang chưa tải xong: " + body[:150].replace("\n", " / "))
  upd = {}
  dia_diem = get_block("Địa điểm thực hiện", body, 1)
  if not dia_diem:
    t = guess_tinh(row.get("Chủ đầu tư", ""), row.get("Tên gói thầu", ""), body)
    dia_diem = f"Tỉnh/TP {t} (suy ra)" if t else ""
  if dia_diem:
    upd["Địa điểm"] = dia_diem
  if loai == "KHLCNT":
    so_qd = get_block("Số quyết định phê duyệt", body, 1)
    ngay_qd = get_block("Ngày phê duyệt", body, 1)
    file_qd = get_block("Quyết định phê duyệt", body, 1)
    pk = _packages(driver) or _packages_text(body)
    rel = [p for p in pk if classify(_norm(p["ten"] + " " + p["tom_tat"]), MOBI_C)
           or classify(_norm(p["ten"] + " " + p["tom_tat"]), HN_C)] or pk
    rel = rel[:3]
    hts = list(dict.fromkeys(p["hinh_thuc"] for p in rel))
    upd["Hình thức LCNT"] = "; ".join(hts)
    parts = []
    if so_qd:
      qd = so_qd if re.match(r"(QĐ|Quyết định)", so_qd, re.I) else f"QĐ {so_qd}"
      parts.append(qd + (f" ngày {ngay_qd}" if ngay_qd and ngay_qd not in qd else ""))
    for p in rel:
      gia = f"{p['gia']} đ" if p["gia"] else ""
      parts.append(" – ".join(x for x in [p["ten"][:120], gia, p["hinh_thuc"], p["bat_dau"], p["tbmt"]] if x))
    if len(pk) > len(rel):
      parts.append(f"(KH có {len(pk)} gói)")
    upd[DETAIL_KEY] = " | ".join(parts)
    upd["_hot"] = any(h.startswith("Chỉ định thầu") for h in hts)
    if re.search(r"\.(pdf|docx?|xlsx?|rar|zip)$", file_qd or "", re.I):
      f, info = _click_text_and_download(driver, file_qd)
      if not f:
        print(f"      (QĐ chưa tải được: {info})")
      if f:
        upd["_file"] = f
  elif loai == "YCBG":
    han = get_block("Thời hạn tiếp nhận báo giá", body, 1)
    if not re.search(r"\d{1,2}/\d{1,2}/\d{4}", han):       # bố cục khác: tìm cả trang
      m2 = re.search(r"(từ ngày[^\n]{0,40}?)?đến trước ngày[^\n]*?\d{1,2}/\d{1,2}/\d{4}", body)
      han = m2.group(0) if m2 else ""
    m = re.search(r"trước ngày[^\d]*(\d{1,2}/\d{1,2}/\d{4})", han)
    if m:
      upd["Đóng thầu"] = f"Trước {m.group(1)}"
    ht = get_block("Hình thức tiếp nhận báo giá", body, 1)
    if ht.startswith(("Thời", "Hình thức", "Địa điểm")):
      ht = ""
    upd[DETAIL_KEY] = " | ".join(x for x in [f"Nhận báo giá: {han}" if han else "",
                                              f"Hình thức: {ht}" if ht else ""] if x)
    f, info = _click_text_and_download(driver, "Tải yêu cầu báo giá")
    if not f:
      print(f"      (YCBG chưa tải được: {info})")
    if f:
      upd["_file"] = f
  where = _norm(f"{upd.get('Địa điểm', row.get('Địa điểm', ''))} {row.get('Chủ đầu tư', '')}")
  upd["Quảng Ngãi"] = "✅" if _hits(where, QNG_C) else ""
  return upd


def enrich_rows(candidates, row_lists):
  """candidates: list row (YCBG/KHLCNT mới). Cập nhật vào mọi row cùng mã trong row_lists."""
  if not candidates:
    return 0
  driver = setup_driver()
  done = 0
  try:
    for row in candidates[:ENRICH_MAX]:
      try:
        upd = enrich_detail(driver, row)
      except Exception as e:
        print(f"   ⚠️ Chi tiết {row['Mã TBMT']}: {e.__class__.__name__} {str(e)[:200]}")
        continue
      for lst in row_lists:
        for r in lst:
          if r["Mã TBMT"] == row["Mã TBMT"]:
            r.update(upd)
      done += 1
      print(f"   🔎 {row['Loại']} {row['Mã TBMT']}: {upd.get('Địa điểm', '?')}"
            f"{' 🔥' if upd.get('_hot') else ''}{' 📎' if upd.get('_file') else ''}")
  finally:
    driver.quit()
  return done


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
    if it.get("Loại") in ("TBMT", "Chào giá TT rút gọn"):
      all_rows.append(it)  # tab "Tất cả" chỉ giữ TBMT (YCBG/KHLCNT rất nhiều, chỉ lấy gói phù hợp)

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


def existing_codes(sh, tab):
  import gspread
  try:
    ws = sh.worksheet(tab)
  except gspread.exceptions.WorksheetNotFound:
    return set()
  header = ws.row_values(1)
  col = header.index("Mã TBMT") + 1 if "Mã TBMT" in header else 1
  return {v.strip() for v in ws.col_values(col)[1:] if v.strip()}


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
  loai = {"YCBG": "[YCBG] ", "KHLCNT": "[KẾ HOẠCH] ", "Chào giá TT rút gọn": "[Chào giá TT] "}.get(r.get("Loại"), "")
  ten = _esc(r.get("Tên gói thầu", ""))[:180]
  link = r.get("Link chi tiết", "")
  title = f'<a href="{_esc(link)}">{ten}</a>' if link.startswith("http") else ten
  han = r.get("Đóng thầu", "")
  if r.get("Loại") == "YCBG":
    han = f"Hạn báo giá: {han.replace('Trước ', 'trước ')}"
  elif r.get("Loại") != "KHLCNT":
    han = f"Hạn: {han}"
  hot = "🔥 " if r.get("_hot") else ""
  if isinstance(extra_key, (list, tuple)):          # gói chung: hiện cả nhóm MobiFone và ngành Hữu Nhân
    tags = "".join(f"\n   {ic} {_esc(r.get(k))[:120]}" for ic, k in extra_key if r.get(k))
  else:
    tags = f"\n   🏷 {_esc(r.get(extra_key))[:120]}"
  ct = r.get(DETAIL_KEY, "")
  ct_line = f"\n   📄 {_esc(ct)[:300]}" if ct and r.get("Loại") == "KHLCNT" else ""
  noi = f" – {_esc(r.get('Địa điểm'))[:40]}" if r.get("Địa điểm") and r.get("Loại") in ("YCBG", "KHLCNT") else ""
  dt = f" | 💰 {_esc(r.get('Dự toán'))}" if r.get("Dự toán") else ""
  return (f"{i}. {hot}{qng}<b>{loai}</b>{title}\n"
          f"   🏛 {_esc(r.get('Chủ đầu tư'))[:90]}{noi}\n"
          f"   ⏰ {_esc(han)}{dt} | {r.get('Điểm phù hợp', '')}{ct_line}"
          f"{tags}")


def _section(title, rows, extra_key):
  if not rows:
    return []
  rows = sorted(rows, key=lambda r: (bool(r.get("Quảng Ngãi")), bool(r.get("_hot")),
                                    len(r.get("Điểm phù hợp", ""))), reverse=True)
  parts = [f"<b>{title} – {len(rows)} gói mới</b>"]
  parts += [_fmt_item(i, r, extra_key) for i, r in enumerate(rows[:TG_MAX_PER_GROUP], 1)]
  if len(rows) > TG_MAX_PER_GROUP:
    parts.append(f"… và {len(rows) - TG_MAX_PER_GROUP} gói khác (xem Google Sheet).")
  return parts


TG_SEND_FILES = os.getenv("TG_SEND_FILES", "qng_hot")  # qng_hot | all | none
TG_MAX_FILES = int(os.getenv("TG_MAX_FILES", "10"))


def _send_files(chat_ids, rows):
  """Gửi file QĐ phê duyệt / yêu cầu báo giá đã tải về."""
  import requests
  if TG_SEND_FILES == "none":
    return
  seen, picks = set(), []
  for r in sorted(rows, key=lambda r: (bool(r.get("Quảng Ngãi")), bool(r.get("_hot"))), reverse=True):
    f = r.get("_file")
    if not f or r["Mã TBMT"] in seen or not os.path.exists(f):
      continue
    if TG_SEND_FILES == "qng_hot" and not (r.get("Quảng Ngãi") or r.get("_hot")):
      continue
    seen.add(r["Mã TBMT"])
    picks.append(r)
  sent = 0
  for r in picks[:TG_MAX_FILES]:
    cap = (f"{'🔥 ' if r.get('_hot') else ''}{'📍 ' if r.get('Quảng Ngãi') else ''}[{r.get('Loại')}] "
           f"{r['Mã TBMT']}\n{r.get('Tên gói thầu', '')[:300]}\n🏛 {r.get('Chủ đầu tư', '')[:100]}")
    for cid in chat_ids:
      try:
        with open(r["_file"], "rb") as fh:
          res = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendDocument",
                              data={"chat_id": cid, "caption": cap[:1000]},
                              files={"document": (os.path.basename(r["_file"]), fh)}, timeout=60).json()
        if res.get("ok"):
          sent += 1
        else:
          print(f"   ⚠️ Gửi file lỗi: {res.get('description')}")
      except Exception as e:
        print(f"   ⚠️ Gửi file lỗi: {e}")
      time.sleep(1)
  if picks:
    print(f"   📎 Đã gửi {sent} file đính kèm (chế độ {TG_SEND_FILES}).")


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
      # Gói khớp cả MobiFone và Hữu Nhân -> gộp vào 1 mục, không nhắn 2 lần
      hn_by = {(r.get("Loại"), r.get("Mã TBMT")): r for r in new_hn}
      both, only_mobi = [], []
      for r in new_mobi:
        h = hn_by.pop((r.get("Loại"), r.get("Mã TBMT")), None)
        if h:
          both.append({**h, **r, "Ngành nghề Hữu Nhân (mã ngành)": h.get("Ngành nghề Hữu Nhân (mã ngành)", "")})
        else:
          only_mobi.append(r)
      only_hn = list(hn_by.values())
      blocks = [f"📢 <b>GÓI THẦU MỚI</b> – {datetime.now():%H:%M %d/%m/%Y}\n"
                f"Tổng gói mới: {n_all} | MobiFone: {len(new_mobi)} | Hữu Nhân: {len(new_hn)}"
                f" (chung {len(both)})\n"
                "📍 = Quảng Ngãi · 🔥 = có gói chỉ định thầu · [YCBG] = yêu cầu báo giá · [KẾ HOẠCH] = KHLCNT"]
      blocks += _section("🤝 CẢ MOBIFONE & HỮU NHÂN", both,
                         [("📱", "Nhóm giải pháp MobiFone"), ("🛠", "Ngành nghề Hữu Nhân (mã ngành)")])
      blocks += _section("📱 CHỈ MOBIFONE", only_mobi, "Nhóm giải pháp MobiFone")
      blocks += _section("🛠 CHỈ HỮU NHÂN", only_hn, "Ngành nghề Hữu Nhân (mã ngành)")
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
    if not error:
      _send_files(chat_ids, new_mobi + new_hn)
  except Exception as e:
    print(f"   ⚠️ Không gửi được Telegram: {e}")


def main():
  started = datetime.now().strftime("%d/%m/%Y %H:%M")
  raw, error = scrape()
  all_rows, mobi_rows, hn_rows = process(raw)
  from collections import Counter
  print(f"\n📊 Theo loại: {dict(Counter(r.get('Loại') for r in raw))}")
  print(f"📊 Tab Tất cả (TBMT): {len(all_rows)} gói | MobiFone: {len(mobi_rows)} | Hữu Nhân: {len(hn_rows)}")

  n_all = n_mobi = n_hn = 0
  new_mobi, new_hn = [], []
  sh = open_spreadsheet()
  # Mở trang chi tiết cho YCBG/KHLCNT MỚI phù hợp (chưa có trên sheet)
  ex_m = existing_codes(sh, TAB_MOBI) if sh is not None else set()
  ex_h = existing_codes(sh, TAB_HN) if sh is not None else set()
  cand = {}
  for lst, ex in ((mobi_rows, ex_m), (hn_rows, ex_h)):
    for r in lst:
      if r.get("Loại") in ("YCBG", "KHLCNT") and r["Mã TBMT"] not in ex:
        cand.setdefault(r["Mã TBMT"], r)
  cand = sorted(cand.values(), key=lambda r: r.get("_s", 0), reverse=True)
  if cand:
    print(f"\n🔎 Mở trang chi tiết {min(len(cand), ENRICH_MAX)}/{len(cand)} YCBG/KHLCNT mới...")
    enrich_rows(cand, [mobi_rows, hn_rows])

  if all_rows or mobi_rows or hn_rows:
    print(f"📂 Excel: {save_excel(all_rows, mobi_rows, hn_rows)}")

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
