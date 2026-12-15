# -*- coding: utf-8 -*-
"""Khảo sát ô tìm kiếm từ khóa + phân trang: tìm gói cũ đã có kết quả LCNT."""
import json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import scraper as S
import ketqua as K

d = S.setup_driver(); w = WebDriverWait(d, 60)
os.makedirs("output", exist_ok=True)
for k in range(4):
  try:
    d.get(S.URL); w.until(EC.presence_of_element_located((By.CLASS_NAME, "content__body__left__item"))); break
  except Exception as e:
    print("tải lại", e.__class__.__name__); time.sleep(10)
time.sleep(3)
print("INPUTS:", d.execute_script("""return [...document.querySelectorAll('input')].filter(i=>i.offsetParent).map(i=>i.type+'|'+i.name+'|'+i.placeholder+'|'+i.className).slice(0,20)"""))
pag = d.execute_script("""const e=[...document.querySelectorAll('ul,nav,div')].find(x=>x.offsetParent&&/pagination|paging|page/i.test(x.className)); return e?e.outerHTML.slice(0,2500):'NONE'""")
print("PAGINATION HTML:", pag)
print("FILTER TEXT:", d.execute_script("""return [...new Set([...document.querySelectorAll('label,span,button,option')].filter(e=>e.offsetParent&&e.children.length<2).map(e=>(e.innerText||'').trim()).filter(t=>t&&t.length<50))].slice(0,120)"""))
found = []
for kw in ["chuyển đổi số", "kênh truyền", "máy tính"]:
  d.get(S.URL); time.sleep(8)
  inp = d.execute_script("""return [...document.querySelectorAll('input')].find(i=>i.offsetParent&&(i.type=='text'||i.type=='search')&&!/date|ngày/i.test(i.placeholder+i.name))""")
  if not inp: print("không thấy ô tìm"); break
  old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  inp.clear(); inp.send_keys(kw); inp.send_keys(Keys.ENTER)
  try: WebDriverWait(d, 30).until(EC.staleness_of(old[0]))
  except Exception: d.execute_script("const b=document.querySelector('button.egp-hero__btn'); if(b) b.click();")
  time.sleep(8)
  for page in range(1, 6):
    items = d.find_elements(By.CLASS_NAME, "content__body__left__item")
    st = {}
    for it in items:
      lines = it.text.split("\n")
      s = lines[1] if len(lines) > 1 else ""
      st[s] = st.get(s, 0) + 1
      if re.search(r"(trúng thầu|Có nhà thầu|Đã có kết quả|kết quả)", s, re.I) and len(found) < 6:
        found.append((kw, it.text.replace("\n", " ⏎ ")[:300], it.find_element(By.TAG_NAME, "a").get_attribute("href")))
    dates = [m.group(0) for m in re.finditer(r"\d{2}/\d{2}/\d{4}", " ".join(i.text for i in items[:50]))][:3]
    print(f"[{kw}] trang {page}: {len(items)} item, trạng thái={st}, ngày mẫu={dates}")
    old = items
    nxt = d.execute_script("""const c=[...document.querySelectorAll('li,a,button,span')].filter(e=>e.offsetParent&&e.children.length<2);
       const act=c.find(e=>/active|current|selected/.test(e.className)&&/^\\d+$/.test((e.innerText||'').trim()));
       const n=act?String(+act.innerText.trim()+1):null;
       const t=c.find(e=>n&&(e.innerText||'').trim()===n) || c.find(e=>/next/i.test(e.className+(e.getAttribute('aria-label')||'')));
       if(t){t.click(); return (t.className||'')+':'+(t.innerText||'').trim()} return null""")
    if not nxt: print("   hết trang / không thấy nút"); break
    try: WebDriverWait(d, 25).until(EC.staleness_of(old[0]))
    except Exception: pass
    time.sleep(5)
print("\n=== GÓI CÓ KẾT QUẢ TÌM THẤY ===")
for f in found: print(f)
for n, f in enumerate(found[:3]):
  row = {"Mã TBMT": f"TEST{n}", "Link chi tiết": f[2], "Tên gói thầu": "", "Chủ đầu tư": ""}
  try:
    print(f"\n--- check_one {n}:", K.check_one(d, row, 0)[0::3], K.check_one.__name__)
  except Exception as e:
    print("lỗi", e)
d.quit()
for fn in sorted(os.listdir("output")):
  if fn.startswith("kq_debug"):
    print("\n########", fn); print(open(os.path.join("output", fn), encoding="utf-8").read()[:7000])
