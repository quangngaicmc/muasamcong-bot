# -*- coding: utf-8 -*-
"""
THEO DÕI KẾT QUẢ LỰA CHỌN NHÀ THẦU (đơn giá trúng thầu & nhà cung cấp)
=======================================================================
Mỗi ngày chạy 1 lần (lần kích hoạt đầu tiên từ 06:00), mở lại các gói thầu đã
lưu ở tab MobiFone / Hữu Nhân đã quá hạn đóng thầu, xem đã có tab
"Kết quả lựa chọn nhà thầu" chưa; có thì đọc và ghi vào Google Sheets:

  - "Kết quả trúng thầu" : mỗi gói 1 dòng (nhà thầu trúng, giá trúng, tỷ lệ giảm…)
  - "Đơn giá trúng thầu" : gói hàng hóa, mỗi mặt hàng 1 dòng (nếu trang có bảng hàng hóa)
  - "Nhà cung cấp"       : tổng hợp theo nhà thầu (tính lại mỗi lần chạy)
  - "Theo dõi kết quả"   : trạng thái kiểm tra từng gói (để không mở lại liên tục)
  - "Nhật ký kết quả"    : lịch sử mỗi lần chạy

Kết quả LCNT là thông tin bắt buộc công khai; chỉ dùng làm giá tham chiếu,
phân tích thị trường. Không dùng để thỏa thuận giá, phân chia gói thầu.

Biến môi trường thêm:
  KQ_FORCE=1     : chạy ngay, bỏ qua điều kiện "1 lần/ngày, từ 06:00"
  KQ_MAX         : số gói tối đa mở mỗi lần (mặc định 50)
  KQ_HOUR        : giờ bắt đầu chạy trong ngày (mặc định 6)
"""
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

import scraper as S

KQ_MAX = int(os.getenv("KQ_MAX", "50"))
KQ_HOUR = int(os.getenv("KQ_HOUR", "6"))
KQ_FORCE = os.getenv("KQ_FORCE", "") == "1"
KQ_WAIT_DAYS = 2        # chỉ kiểm tra sau hạn đóng thầu >= 2 ngày
KQ_TRACK_DAYS = 120     # theo dõi tối đa 120 ngày kể từ ngày đăng
KQ_RECHECK_DAYS = 2     # gói chưa có KQ: kiểm tra lại sau 2 ngày
DEBUG_SAVE = 5
# Tra cứu bổ sung: tìm theo từ khóa các gói ĐÃ "Có nhà thầu trúng thầu" (kể cả gói bot chưa từng lưu)
KQ_BUDGET_MIN = int(os.getenv("KQ_BUDGET_MIN", "28"))       # tổng thời gian tối đa (phút), quá thì dừng và ghi phần đã đọc
T0 = time.time()
KQ_DETAIL_MAX = int(os.getenv("KQ_DETAIL_MAX", "40"))       # số gói tra cứu được mở trang chi tiết (lấy đơn giá, giá gói, QĐ)
KQ_BACKFILL_PAGES = int(os.getenv("KQ_BACKFILL_PAGES", "2"))  # số trang (50 gói/trang) mỗi từ khóa; lần đầu tự lấy 8 trang
KQ_KEYWORDS = [k.strip() for k in os.getenv("KQ_KEYWORDS", (
    "chuyển đổi số,kênh truyền,đường truyền,internet,phần mềm,máy tính,camera,thiết bị mạng,"
    "an toàn thông tin,máy chủ,hội nghị trực tuyến,chữ ký số,cổng thông tin,wifi,cáp quang,"
    "thiết bị công nghệ thông tin")).split(",") if k.strip()]          # lưu nguyên văn 5 trang kết quả đầu tiên để rà soát bố cục

TAB_KQ = "Kết quả trúng thầu"
TAB_DG = "Đơn giá trúng thầu"
TAB_NCC = "Nhà cung cấp"
TAB_TRACK = "Theo dõi kết quả"
TAB_KQLOG = "Nhật ký kết quả"

COLS_KQ = ["Mã TBMT", "Loại", "Tên gói thầu", "Chủ đầu tư", "Tỉnh/Địa điểm", "Quảng Ngãi",
           "Nhóm (MobiFone / Hữu Nhân)", "Lĩnh vực", "Hình thức LCNT", "Giá gói thầu (đ)",
           "Nhà thầu trúng thầu", "Mã số thuế / định danh", "Giá trúng thầu (đ)",
           "Tỷ lệ giảm giá", "Số QĐ phê duyệt KQ", "Ngày phê duyệt KQ", "Thời gian thực hiện HĐ",
           "Ngày phát hiện KQ", "Link chi tiết", "Nguồn"]
COLS_DG = ["Mã TBMT", "Tên gói thầu", "Chủ đầu tư", "Tỉnh/Địa điểm", "Nhà thầu trúng thầu",
           "STT", "Tên hàng hóa", "Ký mã hiệu / Hãng", "Xuất xứ", "Đơn vị tính", "Khối lượng",
           "Đơn giá trúng thầu (đ)", "Thành tiền (đ)", "Ngày phê duyệt KQ", "Link chi tiết"]
COLS_NCC = ["Nhà thầu", "Mã số thuế / định danh", "Số gói trúng", "Tổng giá trúng thầu (đ)",
            "Tỷ lệ giảm giá bình quân", "Địa bàn (tỉnh/chủ đầu tư)", "Nhóm giải pháp / ngành",
            "Gói trúng gần nhất", "Ngày phê duyệt gần nhất"]
COLS_TRACK = ["Mã TBMT", "Lần kiểm tra cuối", "Số lần kiểm tra", "Trạng thái", "Ghi chú"]


# ------------------------------------------------------------------------------
# Tiện ích
# ------------------------------------------------------------------------------
def _num(s):
  """'1.234.567.890 VND' -> 1234567890 (int) | '' nếu không đọc được."""
  if s is None:
    return ""
  m = re.search(r"\d[\d\.\,\s]*", str(s))
  if not m:
    return ""
  t = re.sub(r"[\s]", "", m.group(0))
  if re.search(r",\d{1,2}$", t):         # phần thập phân kiểu VN: 1.234,5
    t = t[: t.rfind(",")]
  t = re.sub(r"[\.,]", "", t)
  try:
    return int(t)
  except ValueError:
    return ""


def _key(name):
  s = unicodedata.normalize("NFD", (name or "").lower())
  s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("đ", "d")
  s = re.sub(r"\b(cong ty|cty|tnhh|co phan|cp|mtv|mot thanh vien|trach nhiem huu han)\b", " ", s)
  return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _first(body, labels, n=1):
  for lb in labels:
    v = S.get_block(lb, body, n)
    if v and not any(v.startswith(x) for x in labels):
      return v
  return ""


def _deadline(row):
  d = S.parse_date(row.get("Đóng thầu", ""))
  if d:
    return d
  d = S.parse_date(row.get("Ngày đăng", ""))
  return d + timedelta(days=10) if d else None


# ------------------------------------------------------------------------------
# Google Sheets
# ------------------------------------------------------------------------------
def _read_tab(sh, tab):
  import gspread
  try:
    vals = sh.worksheet(tab).get_all_values()
  except gspread.exceptions.WorksheetNotFound:
    return []
  if not vals:
    return []
  h = vals[0]
  return [dict(zip(h, r + [""] * (len(h) - len(r)))) for r in vals[1:]]


TEXT_COLS = ("Mã số thuế / định danh", "Số QĐ phê duyệt KQ", "Ký mã hiệu / Hãng")


def _cell(r, c):
  """Giữ nguyên dạng chữ cho mã số thuế, số QĐ... (Sheets tự bỏ số 0 đầu nếu để dạng số)."""
  v = r.get(c, "")
  if c in TEXT_COLS and isinstance(v, str) and re.fullmatch(r"\d+", v.strip() or "x"):
    return "'" + v.strip()
  return v


def _fix_mst(v):
  """Khôi phục số 0 đầu đã bị Sheets cắt mất: MST 10/13 số, CCCD 12 số."""
  v = str(v).strip()
  if re.fullmatch(r"\d{9}", v) or re.fullmatch(r"\d{11}", v):
    return "0" + v
  return v


def _write_tab(sh, tab, headers, rows):
  """Ghi đè cả tab (dùng cho tab tổng hợp / theo dõi, dữ liệu nhỏ)."""
  ws = S.get_ws(sh, tab, len(headers))
  ws.clear()
  values = [headers] + [[_cell(r, c) for c in headers] for r in rows]
  if ws.row_count < len(values) + 5:
    ws.add_rows(len(values) + 5 - ws.row_count)
  ws.update(values=values, range_name="A1", value_input_option="USER_ENTERED")
  ws.format("1:1", {"textFormat": {"bold": True}})
  ws.freeze(rows=1)


def _insert_rows(sh, tab, headers, rows):
  if not rows:
    return
  ws = S.get_ws(sh, tab, len(headers))
  if not ws.row_values(1):
    ws.update(values=[headers], range_name="A1")
    ws.format("1:1", {"textFormat": {"bold": True}})
    ws.freeze(rows=1)
  ws.insert_rows([[_cell(r, c) for c in headers] for r in rows], row=2,
                 value_input_option="USER_ENTERED")


MONEY_COLS = {TAB_KQ: ["Giá gói thầu (đ)", "Giá trúng thầu (đ)"],
              TAB_DG: ["Đơn giá trúng thầu (đ)", "Thành tiền (đ)"],
              TAB_NCC: ["Tổng giá trúng thầu (đ)"]}


def format_money(sh):
  import gspread
  for tab, cols in MONEY_COLS.items():
    try:
      ws = sh.worksheet(tab)
      h = ws.row_values(1)
      for c in cols:
        if c in h:
          L = gspread.utils.rowcol_to_a1(1, h.index(c) + 1).rstrip("1")
          ws.format(f"{L}2:{L}", {"numberFormat": {"type": "NUMBER", "pattern": "#,##0"}})
    except Exception as e:
      print(f"   (không định dạng được {tab}: {e.__class__.__name__})")


def already_ran_today(sh):
  import gspread
  try:
    v = sh.worksheet(TAB_KQLOG).acell("A2").value or ""
  except gspread.exceptions.WorksheetNotFound:
    return False
  return v.startswith(datetime.now().strftime("%d/%m/%Y"))


def candidates(sh, done, track):
  """Gói TBMT / chào giá ở tab MobiFone & Hữu Nhân đã quá hạn đóng thầu, chưa có KQ."""
  now = datetime.now()
  rows = {}
  for tab, grp_col, tag in ((S.TAB_MOBI, "Nhóm giải pháp MobiFone", "MobiFone"),
                            (S.TAB_HN, "Ngành nghề Hữu Nhân (mã ngành)", "Hữu Nhân")):
    for r in _read_tab(sh, tab):
      code = r.get("Mã TBMT", "").strip()
      if not code or code in done or (r.get("Loại") or "TBMT") not in ("TBMT", "Chào giá TT rút gọn"):
        continue
      if "notify" not in r.get("Link chi tiết", "") and "reoffer" not in r.get("Link chi tiết", ""):
        continue
      g = f"{tag}: {r.get(grp_col, '')}".strip(": ")
      if code in rows:
        rows[code]["_grp"] += " | " + g
        continue
      r["_grp"] = g
      rows[code] = r
  out = []
  for code, r in rows.items():
    t = track.get(code, {})
    if t.get("Trạng thái") in ("Có kết quả", "Đã hủy", "Hết hạn theo dõi"):
      continue
    dl = _deadline(r)
    posted = S.parse_date(r.get("Ngày đăng", ""))
    if not dl or dl + timedelta(days=KQ_WAIT_DAYS) > now:
      continue
    if posted and (now - posted).days > KQ_TRACK_DAYS:
      track[code] = {**t, "Mã TBMT": code, "Trạng thái": "Hết hạn theo dõi"}
      continue
    last = S.parse_date(t.get("Lần kiểm tra cuối", ""))
    if last and (now - last).days < KQ_RECHECK_DAYS:
      continue
    r["_last"] = last or datetime(2000, 1, 1)
    out.append(r)
  out.sort(key=lambda r: (r["_last"], _deadline(r)))   # chưa kiểm tra / cũ nhất trước
  return out


# ------------------------------------------------------------------------------
# Tra cứu bổ sung theo từ khóa
# ------------------------------------------------------------------------------
NEXT_JS = """const c=[...document.querySelectorAll('li,a,button,span')].filter(e=>e.offsetParent&&e.children.length<2);
   const act=c.find(e=>/active|current|selected/.test(e.className)&&/^\\d+$/.test((e.innerText||'').trim()));
   const n=act?String(+act.innerText.trim()+1):null;
   const t=c.find(e=>n&&(e.innerText||'').trim()===n);
   if(t){t.click(); return true} return false"""


def _groups(text):
  t = S._norm(text)
  g = []
  m = S.classify(t, S.MOBI_C)
  if m:
    g.append("MobiFone: " + ", ".join(m))
  if not S._hits(t, S.HN_EXCLUDE_C):
    h = S.classify(t, S.HN_C)
    if h:
      g.append("Hữu Nhân: " + ", ".join(h))
  return " | ".join(g)


CLICK_RE_JS = """const re=new RegExp(arguments[0]); const e=[...document.querySelectorAll('a,button,span,li')].filter(x=>x.offsetParent&&re.test((x.innerText||'').trim()))
  .sort((a,b)=>a.querySelectorAll('*').length-b.querySelectorAll('*').length)[0]; if(e){e.click(); return true} return false"""


def _click_filter(driver, wait, pattern):
  old = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
  if not driver.execute_script(CLICK_RE_JS, pattern):
    raise RuntimeError(f"không thấy mục lọc '{pattern}'")
  try:
    WebDriverWait(driver, 30).until(EC.staleness_of(old[0]))
  except Exception:
    pass
  S._wait_items(driver, wait)
  time.sleep(3)


def _list_row(it):
  """Đọc 1 gói trên danh sách 'Có nhà thầu trúng thầu' (đã có sẵn nhà thầu, giá trúng, ngày duyệt)."""
  txt = it.text
  m = re.search(r"Mã (?:TBMT|HSYC|E-TBMT)\s*:\s*(\S+)", txt)
  if not m or "Có nhà thầu trúng thầu" not in txt:
    return None
  row = S.parse_item(it, "TBMT")
  row["Mã TBMT"] = m.group(1)
  row["_nt"] = S.get_block("Nhà thầu trúng thầu", txt, 1)
  row["_gia"] = _num(S.get_block("Giá trúng thầu (VND)", txt, 1) or S.get_block("Giá trúng thầu", txt, 1))
  row["_ngay"] = S.get_block("Ngày phê duyệt KQLCNT", txt, 1)
  return row


def backfill_candidates(driver, skip, pages):
  """Tìm theo từ khóa -> tab 'Đã đóng thầu' -> lọc 'Có nhà thầu trúng thầu'; giữ gói khớp nhóm MobiFone/Hữu Nhân."""
  wait = WebDriverWait(driver, 60)
  out = {}
  for kw in KQ_KEYWORDS:
    if time.time() - T0 > KQ_BUDGET_MIN * 60 * 0.6:
      print("   ⏱ Hết thời gian dành cho tra cứu -> dừng, phần còn lại để lần sau.")
      break
    try:
      driver.get(S.URL)
      S._wait_items(driver, wait)
      time.sleep(2)
      inp = driver.find_element(By.NAME, "keyword")
      old = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
      inp.clear()
      inp.send_keys(kw)
      inp.send_keys(Keys.ENTER)
      try:
        WebDriverWait(driver, 30).until(EC.staleness_of(old[0]))
      except Exception:
        pass
      S._wait_items(driver, wait)
      time.sleep(3)
      _click_filter(driver, wait, r"^Đã đóng thầu")
      _click_filter(driver, wait, r"^Có nhà thầu trúng thầu\s*\(")
      try:
        sel = driver.find_element(By.XPATH, "//select[option[@value='50']]")
        if Select(sel).first_selected_option.get_attribute("value") != "50":
          old = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
          Select(sel).select_by_value("50")
          WebDriverWait(driver, 20).until(EC.staleness_of(old[0]))
          S._wait_items(driver, wait)
          time.sleep(2)
      except Exception:
        pass
      n_kw = n_seen = 0
      for page in range(pages):
        items = driver.find_elements(By.CLASS_NAME, "content__body__left__item")
        for it in items:
          row = _list_row(it)
          if not row:
            continue
          n_seen += 1
          code = row["Mã TBMT"]
          if code in skip or code in out:
            continue
          grp = _groups(f"{row['Tên gói thầu']} {row['Lĩnh vực']}")
          if not grp:
            continue
          where = S._norm(f"{row.get('Địa điểm', '')} {row.get('Chủ đầu tư', '')}")
          row.update({"_grp": grp, "Quảng Ngãi": "✅" if S._hits(where, S.QNG_C) else "", "_src": f"Tra cứu: {kw}"})
          out[code] = row
          n_kw += 1
        if page + 1 >= pages or not driver.execute_script(NEXT_JS):
          break
        try:
          WebDriverWait(driver, 25).until(EC.staleness_of(items[0]))
        except Exception:
          pass
        time.sleep(4)
      print(f"   🔍 '{kw}': đọc {n_seen} gói có KQ, +{n_kw} gói khớp nhóm")
    except Exception as e:
      print(f"   ⚠️ Tra cứu '{kw}' lỗi: {e.__class__.__name__}: {str(e)[:80]}")
  return list(out.values())


def kq_from_list(r):
  """Dòng KQ dựng từ danh sách (chưa mở trang chi tiết)."""
  return {"Mã TBMT": r["Mã TBMT"], "Loại": r.get("Loại") or "TBMT", "Tên gói thầu": r.get("Tên gói thầu", ""),
          "Chủ đầu tư": r.get("Chủ đầu tư", ""), "Tỉnh/Địa điểm": r.get("Địa điểm", ""),
          "Quảng Ngãi": r.get("Quảng Ngãi", ""), "Nhóm (MobiFone / Hữu Nhân)": r.get("_grp", ""),
          "Lĩnh vực": r.get("Lĩnh vực", ""), "Nhà thầu trúng thầu": r.get("_nt", ""),
          "Giá trúng thầu (đ)": r.get("_gia", ""), "Ngày phê duyệt KQ": r.get("_ngay", ""),
          "Ngày phát hiện KQ": datetime.now().strftime("%d/%m/%Y %H:%M"),
          "Link chi tiết": r.get("Link chi tiết", ""), "Nguồn": r.get("_src", "") + " (danh sách)"}


# ------------------------------------------------------------------------------
# Đọc trang kết quả
# ------------------------------------------------------------------------------
TABLES_JS = """
return [...document.querySelectorAll('table')].filter(t=>t.offsetParent).map(t=>{
  const rows=[...t.querySelectorAll('tr')].map(tr=>[...tr.querySelectorAll('th,td')].map(c=>(c.innerText||'').trim().replace(/\\s+/g,' ')));
  return rows.filter(r=>r.some(x=>x));
}).filter(t=>t.length>1);
"""
TABS_JS = """return [...new Set([...document.querySelectorAll('a,button,li,span,div')].filter(e=>e.offsetParent&&e.children.length<2)
   .map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<70))]"""
CLICK_JS = """const e=[...document.querySelectorAll('a,button,li,span,div')].filter(x=>x.offsetParent&&(x.innerText||'').trim()===arguments[0])
  .sort((a,b)=>a.querySelectorAll('*').length-b.querySelectorAll('*').length)[0]; if(e){e.click(); return true} return false"""
RESULT_TAB_RE = re.compile(r"^(Kết quả lựa chọn nhà thầu|Kết quả LCNT|Kết quả chào giá|Kết quả mời chào giá|"
                           r"Thông báo kết quả|Kết quả)$", re.I)


def _find_col(header, *alts):
  """alts: chuỗi hoặc tuple chuỗi; trả chỉ số cột đầu tiên khớp (thử lần lượt từng alt)."""
  for alt in alts:
    pats = (alt,) if isinstance(alt, str) else alt
    for i, h in enumerate(header):
      if all(p in h.lower() for p in pats):
        return i
  return None


def parse_tables(tables):
  """Trả (danh sách nhà thầu trúng, danh sách hàng hóa)."""
  winners, goods = [], []
  for t in tables:
    hi = next((k for k, r in enumerate(t[:3]) if any("nhà thầu" in c.lower() or "đơn giá" in c.lower()
                                                     or "hàng hóa" in c.lower() for c in r)), None)
    if hi is None:
      continue
    h, body = t[hi], t[hi + 1:]
    c_dg = _find_col(h, "đơn giá")
    c_ten_hh = _find_col(h, "tên hàng", "danh mục", ("tên", "hóa"))
    if c_dg is not None:
      g = lambda r, c: r[c] if c is not None and c < len(r) else ""
      for r in body:
        if len(r) < 3 or not _num(g(r, c_dg)):
          continue
        goods.append({
            "STT": g(r, _find_col(h, "stt")),
            "Tên hàng hóa": g(r, c_ten_hh) or g(r, 1),
            "Ký mã hiệu / Hãng": " / ".join(x for x in [g(r, _find_col(h, "ký mã")), g(r, _find_col(h, "nhãn hiệu")),
                                                         g(r, _find_col(h, "hãng"))] if x),
            "Xuất xứ": g(r, _find_col(h, "xuất xứ")),
            "Đơn vị tính": g(r, _find_col(h, "đơn vị")),
            "Khối lượng": g(r, _find_col(h, "khối lượng", "số lượng")),
            "Đơn giá trúng thầu (đ)": _num(g(r, c_dg)),
            "Thành tiền (đ)": _num(g(r, _find_col(h, "thành tiền"))),
        })
      continue
    c_nt = _find_col(h, "tên nhà thầu", "nhà thầu")
    c_gia = _find_col(h, "giá trúng", "giá đề nghị trúng", "giá hợp đồng")
    if c_nt is not None and c_gia is not None:
      c_mst = _find_col(h, "mã số thuế", "mã định danh")
      for r in body:
        if c_nt < len(r) and r[c_nt] and c_gia < len(r) and _num(r[c_gia]):
          winners.append({"Nhà thầu trúng thầu": r[c_nt],
                          "Mã số thuế / định danh": r[c_mst] if c_mst is not None and c_mst < len(r) else "",
                          "Giá trúng thầu (đ)": _num(r[c_gia])})
  return winners, goods


def check_one(driver, row, n_debug):
  """Trả (trạng thái, dòng KQ | None, list đơn giá, ghi chú)."""
  body = ""
  for attempt in range(2):
    driver.get(row["Link chi tiết"])
    end = time.time() + 45
    while time.time() < end:
      body = driver.find_element(By.TAG_NAME, "body").text
      if "Chủ đầu tư" in body and ("Mã TBMT" in body or "Mã E-TBMT" in body):
        break
      time.sleep(1.5)
    if "Chủ đầu tư" in body:
      break
  if "Chủ đầu tư" not in body:
    return "Lỗi tải trang", None, [], body[:120].replace("\n", " / ")
  time.sleep(2)
  tabs = driver.execute_script(TABS_JS)
  if "Đã hủy" in tabs or "Thông tin hủy thông báo" in tabs:
    return "Đã hủy", None, [], "TBMT đã bị hủy"
  gia_goi = _num(_first(body, ["Giá gói thầu", "Dự toán gói thầu"]))
  hinh_thuc = _first(body, ["Hình thức lựa chọn nhà thầu"])
  res_tabs = [t for t in tabs if RESULT_TAB_RE.match(t)]
  if not res_tabs:
    return "Chưa có KQ", None, [], ""
  handles = set(driver.window_handles)
  driver.execute_script(CLICK_JS, res_tabs[0])
  time.sleep(10)
  new = [h for h in driver.window_handles if h not in handles]
  if new:
    driver.switch_to.window(new[0])
    time.sleep(6)
  kb = driver.find_element(By.TAG_NAME, "body").text.split("\nCác trang liên quan", 1)[0]
  tables = driver.execute_script(TABLES_JS)
  if n_debug < DEBUG_SAVE:          # lưu nguyên văn để rà soát / tinh chỉnh bộ đọc
    with open(os.path.join(S.OUTPUT_DIR, f"kq_debug_{row['Mã TBMT']}.txt"), "w", encoding="utf-8") as f:
      f.write(f"TAB: {res_tabs}\nURL: {driver.current_url}\n\n{kb}\n\n=== TABLES ===\n")
      for t in tables:
        f.write("\n".join(" | ".join(r) for r in t) + "\n----\n")
  if new:
    driver.close()
    driver.switch_to.window(list(handles)[0])
  winners, goods = parse_tables(tables)
  if not winners:
    nt = _first(kb, ["Tên nhà thầu trúng thầu", "Nhà thầu trúng thầu", "Tên nhà thầu", "Tên liên danh"])
    gia = _num(_first(kb, ["Giá trúng thầu", "Giá đề nghị trúng thầu", "Giá hợp đồng", "Giá trúng"]))
    if nt or gia:
      winners = [{"Nhà thầu trúng thầu": nt, "Giá trúng thầu (đ)": gia,
                  "Mã số thuế / định danh": _first(kb, ["Mã số thuế", "Mã định danh"])}]
  if not winners:
    if re.search(r"(không có nhà thầu trúng|không lựa chọn được nhà thầu|hủy thầu)", kb, re.I):
      return "Đã hủy", None, [], "Không lựa chọn được nhà thầu / hủy thầu"
    return "Chưa đọc được KQ", None, [], f"Có tab '{res_tabs[0]}' nhưng chưa nhận diện được nhà thầu"
  gia_trung = sum(w["Giá trúng thầu (đ)"] or 0 for w in winners) or ""
  gg = gia_goi or _num(_first(kb, ["Giá gói thầu", "Dự toán gói thầu"]))
  ty_le = f"{(1 - gia_trung / gg) * 100:.1f}%" if gia_trung and gg and gia_trung <= gg * 1.2 else ""
  kq = {
      "Mã TBMT": row["Mã TBMT"], "Loại": row.get("Loại") or "TBMT", "Tên gói thầu": row.get("Tên gói thầu", ""),
      "Chủ đầu tư": row.get("Chủ đầu tư", ""), "Tỉnh/Địa điểm": row.get("Địa điểm", ""),
      "Quảng Ngãi": row.get("Quảng Ngãi", ""), "Nhóm (MobiFone / Hữu Nhân)": row.get("_grp", ""),
      "Lĩnh vực": row.get("Lĩnh vực", ""), "Hình thức LCNT": hinh_thuc or row.get("Hình thức LCNT", ""),
      "Giá gói thầu (đ)": gg,
      "Nhà thầu trúng thầu": "; ".join(w["Nhà thầu trúng thầu"] for w in winners if w["Nhà thầu trúng thầu"]),
      "Mã số thuế / định danh": "; ".join(w["Mã số thuế / định danh"] for w in winners if w["Mã số thuế / định danh"]),
      "Giá trúng thầu (đ)": gia_trung, "Tỷ lệ giảm giá": ty_le,
      "Số QĐ phê duyệt KQ": _first(kb, ["Số quyết định phê duyệt", "Số quyết định", "Quyết định phê duyệt"]),
      "Ngày phê duyệt KQ": _first(kb, ["Ngày phê duyệt", "Ngày ban hành quyết định", "Ngày quyết định"]),
      "Thời gian thực hiện HĐ": _first(kb, ["Thời gian thực hiện hợp đồng", "Thời gian thực hiện gói thầu"]),
      "Ngày phát hiện KQ": datetime.now().strftime("%d/%m/%Y %H:%M"),
      "Link chi tiết": row["Link chi tiết"], "Nguồn": row.get("_src", "Theo dõi gói đã lưu"), "_winners": winners,
  }
  dg = [{**g, "Mã TBMT": kq["Mã TBMT"], "Tên gói thầu": kq["Tên gói thầu"], "Chủ đầu tư": kq["Chủ đầu tư"],
         "Tỉnh/Địa điểm": kq["Tỉnh/Địa điểm"], "Nhà thầu trúng thầu": kq["Nhà thầu trúng thầu"],
         "Ngày phê duyệt KQ": kq["Ngày phê duyệt KQ"], "Link chi tiết": kq["Link chi tiết"]} for g in goods]
  return "Có kết quả", kq, dg, f"{len(winners)} nhà thầu, {len(goods)} mặt hàng"


# ------------------------------------------------------------------------------
# Tổng hợp nhà cung cấp
# ------------------------------------------------------------------------------
def build_suppliers(kq_rows):
  agg = {}
  for r in kq_rows:
    names = [x.strip() for x in str(r.get("Nhà thầu trúng thầu", "")).split(";")
             if x.strip() and not x.strip().startswith("(")]      # bỏ "(Có nhiều hơn một nhà thầu trúng thầu)"
    msts = [_fix_mst(x) for x in str(r.get("Mã số thuế / định danh", "")).split(";")]
    for i, nm in enumerate(names):
      k = _key(nm)
      a = agg.setdefault(k, {"Nhà thầu": nm, "Mã số thuế / định danh": "", "n": 0, "tong": 0,
                             "giam": [], "dia": [], "nhom": [], "last": None, "last_goi": ""})
      if i < len(msts) and msts[i] and not a["Mã số thuế / định danh"]:
        a["Mã số thuế / định danh"] = msts[i]
      a["n"] += 1
      g = _num(r.get("Giá trúng thầu (đ)"))
      a["tong"] += (g or 0) if len(names) == 1 else 0      # liên danh: không cộng trùng
      t = str(r.get("Tỷ lệ giảm giá", "")).replace("%", "")
      if t:
        try:
          a["giam"].append(float(t))
        except ValueError:
          pass
      cdt = r.get("Chủ đầu tư", "")
      tinh = S.guess_tinh(r.get("Tỉnh/Địa điểm", ""), cdt) or ""
      a["dia"].append(tinh or cdt[:40])
      gtxt = str(r.get("Nhóm (MobiFone / Hữu Nhân)", ""))
      a["nhom"] += [f"MobiFone: {g}" for g in S.MOBI_GROUPS if g in gtxt.split("Hữu Nhân:")[0]]
      a["nhom"] += [f"Hữu Nhân: {g}" for g in S.HN_GROUPS if "Hữu Nhân:" in gtxt and g in gtxt.split("Hữu Nhân:")[1]]
      d = S.parse_date(r.get("Ngày phê duyệt KQ", "")) or S.parse_date(r.get("Ngày phát hiện KQ", ""))
      if d and (a["last"] is None or d > a["last"]):
        a["last"], a["last_goi"] = d, r.get("Tên gói thầu", "")[:120]
  out = []
  for a in agg.values():
    top = lambda xs: ", ".join(x for x, _ in __import__("collections").Counter(xs).most_common(4))
    out.append({"Nhà thầu": a["Nhà thầu"], "Mã số thuế / định danh": a["Mã số thuế / định danh"],
                "Số gói trúng": a["n"], "Tổng giá trúng thầu (đ)": a["tong"] or "",
                "Tỷ lệ giảm giá bình quân": f"{sum(a['giam']) / len(a['giam']):.1f}%" if a["giam"] else "",
                "Địa bàn (tỉnh/chủ đầu tư)": top(a["dia"]), "Nhóm giải pháp / ngành": top(a["nhom"]),
                "Gói trúng gần nhất": a["last_goi"],
                "Ngày phê duyệt gần nhất": a["last"].strftime("%d/%m/%Y") if a["last"] else ""})
  out.sort(key=lambda x: (x["Số gói trúng"], x["Tổng giá trúng thầu (đ)"] or 0), reverse=True)
  return out


# ------------------------------------------------------------------------------
# Telegram
# ------------------------------------------------------------------------------
def _fmt_money(v):
  return f"{v:,.0f}".replace(",", ".") + " đ" if isinstance(v, int) and v else ""


def notify(new_kq):
  if not S.TG_TOKEN or not new_kq:
    return
  try:
    ids = S._tg_chat_ids()
    new_kq = sorted(new_kq, key=lambda r: (bool(r.get("Quảng Ngãi")), r.get("Giá trúng thầu (đ)") or 0), reverse=True)
    lines = [f"🏆 <b>KẾT QUẢ TRÚNG THẦU MỚI</b> – {datetime.now():%d/%m/%Y}\n"
             f"{len(new_kq)} gói MobiFone/Hữu Nhân đã có kết quả (📍 = Quảng Ngãi)"]
    for i, r in enumerate(new_kq[:S.TG_MAX_PER_GROUP], 1):
      gia = _fmt_money(r.get("Giá trúng thầu (đ)"))
      giam = f" (giảm {r['Tỷ lệ giảm giá']})" if r.get("Tỷ lệ giảm giá") else ""
      lines.append(f"{i}. {'📍 ' if r.get('Quảng Ngãi') else ''}<a href=\"{S._esc(r['Link chi tiết'])}\">"
                   f"{S._esc(r['Tên gói thầu'][:150])}</a>\n   🏛 {S._esc(r['Chủ đầu tư'])}\n"
                   f"   🥇 {S._esc(r['Nhà thầu trúng thầu'][:150])}" + (f" – {gia}{giam}" if gia else ""))
    if len(new_kq) > S.TG_MAX_PER_GROUP:
      lines.append(f"… và {len(new_kq) - S.TG_MAX_PER_GROUP} gói khác (xem tab \"{TAB_KQ}\")")
    msg, msgs = "", []
    for ln in lines:
      if len(msg) + len(ln) > 3800:
        msgs.append(msg)
        msg = ""
      msg += ln + "\n\n"
    msgs.append(msg)
    for cid in ids:
      for m in msgs:
        S._tg("sendMessage", chat_id=cid, text=m, parse_mode="HTML", disable_web_page_preview=True)
        time.sleep(1)
    print(f"   📨 Đã gửi {len(msgs)} tin Telegram kết quả.")
  except Exception as e:
    print(f"   ⚠️ Không gửi được Telegram: {e}")


# ------------------------------------------------------------------------------
def main():
  sh = S.open_spreadsheet()
  if sh is None:
    return
  now = datetime.now()
  if not KQ_FORCE and (now.hour < KQ_HOUR or already_ran_today(sh)):
    print(f"⏭ Kết quả LCNT: hôm nay đã chạy hoặc chưa tới {KQ_HOUR}:00 -> bỏ qua.")
    return
  os.makedirs(S.OUTPUT_DIR, exist_ok=True)
  started = now.strftime("%d/%m/%Y %H:%M")
  kq_old = _read_tab(sh, TAB_KQ)
  done = {r["Mã TBMT"] for r in kq_old if r.get("Mã TBMT")}
  track = {r["Mã TBMT"]: r for r in _read_tab(sh, TAB_TRACK) if r.get("Mã TBMT")}
  cand = candidates(sh, done, track)
  todo = cand[:KQ_MAX]
  print(f"🏆 Kết quả LCNT: {len(cand)} gói đã lưu đủ điều kiện, kiểm tra {len(todo)} gói.")
  new_kq, new_dg, stat, err = [], [], {}, ""
  driver = None

  def run_check(r):
    code = r["Mã TBMT"]
    try:
      st, kq, dg, note = check_one(driver, r, len([x for x in os.listdir(S.OUTPUT_DIR) if x.startswith("kq_debug")]))
    except Exception as e:
      st, kq, dg, note = "Lỗi", None, [], f"{e.__class__.__name__}: {str(e)[:100]}"
    stat[st] = stat.get(st, 0) + 1
    t = track.get(code, {})
    track[code] = {"Mã TBMT": code, "Lần kiểm tra cuối": datetime.now().strftime("%d/%m/%Y %H:%M"),
                   "Số lần kiểm tra": int(t.get("Số lần kiểm tra") or 0) + 1, "Trạng thái": st, "Ghi chú": note}
    return st, kq, dg, note

  try:
    driver = S.setup_driver()
    for i, r in enumerate(todo, 1):          # 1) gói đã lưu, quá hạn đóng thầu
      if time.time() - T0 > KQ_BUDGET_MIN * 60 * 0.4:
        print("   ⏱ Hết thời gian -> các gói còn lại kiểm tra lần sau.")
        todo = todo[:i - 1]
        break
      st, kq, dg, note = run_check(r)
      print(f"   [{i}/{len(todo)}] {r['Mã TBMT']}: {st} {note}")
      if kq:
        new_kq.append(kq)
        new_dg += dg
    # 2) tra cứu danh sách 'Có nhà thầu trúng thầu' theo từ khóa
    skip = done | {k["Mã TBMT"] for k in new_kq} | {c for c, t in track.items() if t.get("Trạng thái") in ("Có kết quả", "Đã hủy")}
    pages = KQ_BACKFILL_PAGES if len(kq_old) >= 50 else max(KQ_BACKFILL_PAGES, 8)
    bf = backfill_candidates(driver, skip, pages)
    print(f"🔍 Tra cứu: {len(bf)} gói có kết quả khớp nhóm MobiFone/Hữu Nhân (đọc {pages} trang/từ khóa).")
    pri = lambda r: (bool(r.get("Quảng Ngãi")), "MobiFone" in r["_grp"], r.get("Lĩnh vực") == "Hàng hóa",
                     S.parse_date(r.get("_ngay")) or datetime(2000, 1, 1))
    bf.sort(key=pri, reverse=True)
    for i, r in enumerate(bf, 1):
      if i <= KQ_DETAIL_MAX and time.time() - T0 < KQ_BUDGET_MIN * 60:
        st, kq, dg, note = run_check(r)
        if kq:
          kq["Nhà thầu trúng thầu"] = kq["Nhà thầu trúng thầu"] or r["_nt"]
          kq["Giá trúng thầu (đ)"] = kq["Giá trúng thầu (đ)"] or r["_gia"]
          kq["Ngày phê duyệt KQ"] = kq["Ngày phê duyệt KQ"] or r["_ngay"]
          new_kq.append(kq)
          new_dg += dg
          continue
      new_kq.append(kq_from_list(r))
      track[r["Mã TBMT"]] = {"Mã TBMT": r["Mã TBMT"], "Lần kiểm tra cuối": datetime.now().strftime("%d/%m/%Y %H:%M"),
                             "Số lần kiểm tra": 1, "Trạng thái": "Có kết quả", "Ghi chú": "đọc từ danh sách"}
    todo = todo + bf
  except Exception as e:
    err = f"{e.__class__.__name__}: {e}"
    print("❌", err)
  finally:
    if driver:
      driver.quit()

  if new_kq:
    _insert_rows(sh, TAB_KQ, COLS_KQ, new_kq)
    _insert_rows(sh, TAB_DG, COLS_DG, new_dg)
    print(f"   ☁️ {TAB_KQ}: +{len(new_kq)} | {TAB_DG}: +{len(new_dg)} dòng")
  sup = build_suppliers(new_kq + kq_old)
  if sup or new_kq:
    _write_tab(sh, TAB_NCC, COLS_NCC, sup)
  _write_tab(sh, TAB_TRACK, COLS_TRACK, sorted(track.values(), key=lambda x: str(x.get("Trạng thái"))))
  ws = S.get_ws(sh, TAB_KQLOG, 6)
  if not ws.row_values(1):
    ws.update(values=[["Thời gian chạy", "Gói đủ điều kiện", "Đã kiểm tra", "Có KQ mới",
                       "Dòng đơn giá mới", "Chi tiết"]], range_name="A1")
  ws.insert_rows([[started, len(cand), len(todo), len(new_kq), len(new_dg),
                   (f"LỖI: {err} | " if err else "") + ", ".join(f"{k}: {v}" for k, v in stat.items())]],
                 row=2, value_input_option="USER_ENTERED")
  if new_kq:
    format_money(sh)
  notify(new_kq)
  print(f"🏁 KQ mới: {len(new_kq)} gói, {len(new_dg)} dòng đơn giá, nhà cung cấp: {len(sup)}")


if __name__ == "__main__":
  main()
