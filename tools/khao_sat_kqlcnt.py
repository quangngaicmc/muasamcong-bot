# -*- coding: utf-8 -*-
"""Khảo sát dữ liệu KẾT QUẢ LỰA CHỌN NHÀ THẦU (nhà thầu trúng, giá trúng, đơn giá hàng hóa). Chỉ in log."""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import scraper as S

o = Options()
for a in ["--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
          "--disable-blink-features=AutomationControlled", "--window-size=1920,1080", "--lang=vi-VN",
          "user-agent=" + S.UA]:
  o.add_argument(a)
o.set_capability("goog:loggingPrefs", {"performance": "ALL"})
os.makedirs("output", exist_ok=True)
d = webdriver.Chrome(options=o)
w = WebDriverWait(d, 60)
d.set_page_load_timeout(90)
d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument",
                  {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"})

def api_calls(tag, n=30):
  seen = []
  for e in d.get_log("performance"):
    m = json.loads(e["message"])["message"]
    if m.get("method") == "Network.requestWillBeSent":
      r = m["params"]["request"]; u = r["url"]
      if ("/api/" in u or "services" in u) and not u.endswith((".js", ".css", ".png", ".svg", ".woff2")):
        seen.append(f"{r['method']} {u[:200]}" + (f"  BODY={r.get('postData','')[:400]}" if r.get("postData") else ""))
  print(f"   -- API ({tag}):")
  for s in list(dict.fromkeys(seen))[:n]: print("     ", s)

for k in range(4):
  try:
    d.get(S.URL); w.until(EC.presence_of_element_located((By.CLASS_NAME, "content__body__left__item"))); break
  except Exception as e:
    print("tải lại:", e.__class__.__name__); time.sleep(10)
time.sleep(3)
print("=== Các chế độ searchWith ===")
print(d.execute_script("""return [...document.querySelectorAll('input[name=searchWith]')].map(r=>r.value+' | '+((r.closest('label')||r.parentElement).innerText||'').trim())"""))
print("=== Các select / option trên trang ===")
print(d.execute_script("""return [...document.querySelectorAll('select')].map(s=>[...s.options].map(o=>o.text.trim()).join(' / ')).slice(0,15)"""))
print("=== Văn bản chứa 'kết quả' / 'trúng' / 'trạng thái' ===")
print(d.execute_script("""return [...new Set([...document.querySelectorAll('label,span,a,button,option,div')].filter(e=>e.children.length<2)
   .map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<80&&/(kết quả|Kết quả|trúng|Trúng|trạng thái|Trạng thái|nhà thầu|Nhà thầu)/.test(t)))].slice(0,60)"""))

S._select_mode(d, w, "TBMT")
target = None
for page in range(1, 9):
  items = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  if page == 1:
    print("=== Mẫu 3 item TBMT ===")
    for it in items[:3]: print("   ", it.text.replace("\n", " ⏎ ")[:400])
  sts = {}
  for it in items:
    t = it.text
    for line in t.split("\n"):
      if re.search(r"(thầu|kết quả|Kết quả|hủy|Hủy)", line) and len(line) < 60: sts[line] = sts.get(line, 0) + 1
    if not target and re.search(r"(trúng thầu|Có nhà thầu|kết quả lựa chọn|KQLCNT)", t, re.I):
      target = (t.replace("\n", " ⏎ ")[:400], it.find_element(By.TAG_NAME, "a").get_attribute("href"))
  print(f"Trang {page}: trạng thái gặp:", dict(list(sts.items())[:12]))
  if target: break
  try:
    nxt = d.execute_script("""const b=[...document.querySelectorAll('button,a,li')].find(e=>e.offsetParent&&['›','>','Sau','Tiếp'].includes((e.innerText||e.getAttribute('aria-label')||'').trim())); if(b){b.click(); return true} return false""")
    if not nxt: print("không thấy nút trang sau"); break
    time.sleep(6)
  except Exception as e:
    print("lỗi chuyển trang", e); break

if not target:
  print("Không thấy TBMT có kết quả trong 8 trang đầu -> lấy item cuối trang hiện tại")
  it = d.find_elements(By.CLASS_NAME, "content__body__left__item")[-1]
  target = (it.text.replace("\n", " ⏎ ")[:400], it.find_element(By.TAG_NAME, "a").get_attribute("href"))
print("=== GÓI CHỌN ===", target[0]); print("URL:", target[1])
d.get_log("performance")
d.get(target[1]); time.sleep(12)
body = d.find_element(By.TAG_NAME, "body").text
print("=== TRANG CHI TIẾT (3000 ký tự) ===\n", body[:3000])
tabs = d.execute_script("""return [...new Set([...document.querySelectorAll('a,button,li,span,div')].filter(e=>e.offsetParent&&e.children.length<2)
   .map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<50&&/(Kết quả|kết quả|Biên bản|biên bản|mở thầu|trúng|Hợp đồng)/.test(t)))]""")
print("=== Tab/nút liên quan kết quả ===", tabs)
api_calls("mở chi tiết")
for lab in [t for t in tabs if re.search(r"(Kết quả lựa chọn|kết quả lựa chọn|Kết quả LCNT|trúng)", t)][:2]:
  d.get_log("performance")
  ok = d.execute_script("""const e=[...document.querySelectorAll('a,button,li,span,div')].find(x=>x.offsetParent&&x.children.length<2&&(x.innerText||'').trim()===arguments[0]); if(e){e.click(); return true} return false""", lab)
  time.sleep(10)
  b2 = d.find_element(By.TAG_NAME, "body").text
  print(f"\n=== SAU KHI BẤM '{lab}' ({ok}) — 6000 ký tự ===\n", b2[:6000])
  api_calls("sau khi bấm " + lab)
  if len(d.window_handles) > 1:
    d.switch_to.window(d.window_handles[-1]); time.sleep(8)
    print("Tab mới:", d.current_url); print(d.find_element(By.TAG_NAME, "body").text[:6000])
    d.close(); d.switch_to.window(d.window_handles[0])
  d.save_screenshot("output/kqlcnt.png")
d.quit()
