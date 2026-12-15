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

URLS = json.load(open(os.path.join(os.path.dirname(__file__), "kq_urls.json")))
TABJS = """return [...new Set([...document.querySelectorAll('a,button,li,span,div')].filter(e=>e.offsetParent&&e.children.length<2)
   .map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<60&&/(Kết quả|kết quả|Biên bản|biên bản|mở thầu|trúng|Hợp đồng|Thông báo mời|Làm rõ|Hủy|hủy)/.test(t)))]"""
for n, u in enumerate(URLS):
  print(f"\n################ GÓI {n} ################")
  for k in range(2):
    try:
      d.get(u); break
    except Exception as e:
      print("tải lại:", e.__class__.__name__); time.sleep(8)
  time.sleep(12)
  body = d.find_element(By.TAG_NAME, "body").text
  i = body.find("Mã TBMT"); print(body[max(0, i-200):i+900])
  tabs = d.execute_script(TABJS); print("TABS:", tabs)
  res = [t for t in tabs if re.search(r"(Kết quả lựa chọn|kết quả lựa chọn|Kết quả LCNT|Kết quả chào giá|trúng)", t)]
  if not res: continue
  d.get_log("performance")
  lab = res[0]
  ok = d.execute_script("""const e=[...document.querySelectorAll('a,button,li,span,div')].find(x=>x.offsetParent&&x.children.length<2&&(x.innerText||'').trim()===arguments[0]); if(e){e.click(); return true} return false""", lab)
  time.sleep(12)
  if len(d.window_handles) > 1: d.switch_to.window(d.window_handles[-1]); time.sleep(6)
  print("URL sau bấm:", d.current_url[:400])
  b2 = d.find_element(By.TAG_NAME, "body").text
  j = b2.find("trúng"); print(f"=== SAU KHI BẤM '{lab}' ({ok}) ===\n", b2[max(0, j-1500):j+5000])
  api_calls("kết quả")
  d.save_screenshot(f"output/kq_{n}.png")
  if len(d.window_handles) > 1: d.close(); d.switch_to.window(d.window_handles[0])
  if "trúng" in b2: break
d.quit()
