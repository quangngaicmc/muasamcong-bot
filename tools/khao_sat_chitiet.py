# -*- coding: utf-8 -*-
"""Khảo sát trang CHI TIẾT KHLCNT / YCBG: các trường thông tin và file đính kèm."""
import json, os, sys, time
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
          "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"]:
  o.add_argument(a)
o.set_capability("goog:loggingPrefs", {"performance": "ALL"})
os.makedirs("output", exist_ok=True)
o.add_experimental_option("prefs", {"download.default_directory": os.path.abspath("output"),
                                    "download.prompt_for_download": False})
d = webdriver.Chrome(options=o)
w = WebDriverWait(d, 60)
d.set_page_load_timeout(90)
d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument",
                  {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"})

def open_home():
  for k in range(4):
    try:
      d.get(S.URL)
      w.until(EC.presence_of_element_located((By.CLASS_NAME, "content__body__left__item")))
      return
    except Exception as e:
      print("   tải lại trang chủ:", e.__class__.__name__); time.sleep(10)
  raise RuntimeError("Không tải được trang chủ")

def api_calls(tag):
  seen = []
  for e in d.get_log("performance"):
    m = json.loads(e["message"])["message"]
    if m.get("method") == "Network.requestWillBeSent":
      r = m["params"]["request"]
      u = r["url"]
      if any(x in u for x in ("/api/", "services", "download", "file", "attach")) and not u.endswith((".js", ".css", ".png", ".svg", ".woff2")):
        seen.append(f"{r['method']} {u[:220]}" + (f"  BODY={r.get('postData','')[:300]}" if r.get("postData") else ""))
  print(f"   -- API gọi ({tag}):")
  for s in list(dict.fromkeys(seen))[:25]:
    print("     ", s)

for mode in ["KHLCNT", "YCBG"]:
  print(f"\n################ {mode} ################")
  open_home()
  time.sleep(2)
  S._select_mode(d, w, mode)
  first = d.find_elements(By.CLASS_NAME, "content__body__left__item")[0]
  href = first.find_element(By.TAG_NAME, "a").get_attribute("href")
  print("Item:", first.text.replace("\n", " ⏎ ")[:300])
  d.get_log("performance")
  d.get(href)
  time.sleep(12)
  body = d.find_element(By.TAG_NAME, "body").text
  print("=== TEXT TRANG CHI TIẾT (4000 ký tự đầu) ===")
  print(body[:4000])
  api_calls("mở chi tiết")
  # tab / nút / link file
  cands = d.execute_script("""return [...document.querySelectorAll('a,button,span,li,div')].filter(e=>e.offsetParent&&e.children.length<3)
     .map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<60&&/(Tải|tải|file|File|Quyết định|quyết định|Hồ sơ|đính kèm|\\.pdf|\\.doc)/.test(t));""")
  print("=== Phần tử liên quan file ===", list(dict.fromkeys(cands))[:30])
  links = [(a.text.strip()[:60], (a.get_attribute("href") or "")[:200]) for a in d.find_elements(By.TAG_NAME, "a")
           if a.is_displayed() and ("pdf" in (a.get_attribute("href") or "").lower() or "download" in (a.get_attribute("href") or "").lower() or "Tải" in a.text)]
  print("=== Link tải ===", links[:15])
  # thử bấm nút tải đầu tiên
  btn = d.execute_script("""return [...document.querySelectorAll('a,button,span')].find(e=>e.offsetParent&&/(\\.pdf|\\.docx?|\\.rar|\\.zip|Tải)/i.test((e.innerText||'').trim())&&(e.innerText||'').trim().length<120)""")
  if btn:
    print("Bấm thử:", btn.text[:100])
    d.get_log("performance")
    d.execute_script("arguments[0].click();", btn)
    time.sleep(8)
    api_calls("sau khi bấm tải")
    print("File đã tải về:", os.listdir("output"))
    if len(d.window_handles) > 1:
      d.switch_to.window(d.window_handles[-1]); print("Tab mới:", d.current_url[:200]); d.close(); d.switch_to.window(d.window_handles[0])
  d.save_screenshot(f"output/chitiet_{mode}.png")
d.quit()
