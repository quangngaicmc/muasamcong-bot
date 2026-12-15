# -*- coding: utf-8 -*-
"""Khảo sát tab 'Đã đóng thầu' + chip 'Có nhà thầu trúng thầu' trên danh sách TBMT."""
import os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait
import scraper as S

d = S.setup_driver(); w = WebDriverWait(d, 60)
CLICK = """const re=new RegExp(arguments[0]); const e=[...document.querySelectorAll('a,button,span,li,div')].filter(x=>x.offsetParent&&re.test((x.innerText||'').trim()))
  .sort((a,b)=>a.querySelectorAll('*').length-b.querySelectorAll('*').length)[0]; if(e){e.click(); return (e.tagName+'.'+e.className+' | '+e.innerText).slice(0,150)} return null"""
for kw in ["", "chuyển đổi số"]:
  print(f"\n######## TỪ KHÓA: '{kw}' ########")
  for k in range(3):
    try:
      d.get(S.URL); S._wait_items(d, w); break
    except Exception as e:
      print("tải lại", e.__class__.__name__); time.sleep(8)
  time.sleep(3)
  if kw:
    inp = d.find_element(By.NAME, "keyword"); old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
    inp.send_keys(kw); inp.send_keys(Keys.ENTER)
    try: WebDriverWait(d, 30).until(EC.staleness_of(old[0]))
    except Exception: pass
    S._wait_items(d, w); time.sleep(3)
  print("NAV:", d.execute_script("return [...document.querySelectorAll('.content__body__left__nav a, .content__body__left__nav button, .content__body__left__nav span')].filter(e=>e.offsetParent).map(e=>(e.innerText||'').trim()).filter(t=>t).slice(0,30)"))
  old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  print("Bấm Đã đóng thầu:", d.execute_script(CLICK, r"^Đã đóng thầu"))
  try: WebDriverWait(d, 30).until(EC.staleness_of(old[0]))
  except Exception: print("  (danh sách không đổi)")
  S._wait_items(d, w); time.sleep(4)
  print("CHIPS:", d.execute_script("return [...document.querySelectorAll('button,span,a,li')].filter(e=>e.offsetParent&&/\\(\\s*[\\d\\.]+\\s*\\)\\s*$/.test((e.innerText||'').trim())).map(e=>e.tagName+'.'+e.className+' | '+(e.innerText||'').trim()).slice(0,20)"))
  old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  print("Bấm chip:", d.execute_script(CLICK, r"^Có nhà thầu trúng thầu\s*\("))
  try: WebDriverWait(d, 30).until(EC.staleness_of(old[0]))
  except Exception: print("  (danh sách không đổi)")
  S._wait_items(d, w); time.sleep(4)
  try:
    sel = d.find_element(By.XPATH, "//select[option[@value='50']]"); old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
    Select(sel).select_by_value("50"); WebDriverWait(d, 20).until(EC.staleness_of(old[0])); S._wait_items(d, w); time.sleep(3)
  except Exception as e: print("50/trang lỗi", e.__class__.__name__)
  items = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  print("Số item:", len(items), "| có 'Nhà thầu trúng thầu':", sum("Nhà thầu trúng thầu" in i.text for i in items))
  print("Tìm thấy:", d.execute_script("return [...document.querySelectorAll('*')].map(e=>e.childNodes.length===1&&(e.innerText||'').trim()).find(t=>t&&/^Tìm thấy/.test(t))"))
  for it in items[:3]:
    print("ITEM:", it.text.replace("\n", " ⏎ ")[:700])
  print("ITEM HTML:", items[0].get_attribute("outerHTML")[:3000] if items else "")
  print("Trang 2:", d.execute_script("""const c=[...document.querySelectorAll('.pagination li,.pagination a,.pagination button,.pagination span')].filter(e=>e.offsetParent);
     const t=c.find(e=>(e.innerText||'').trim()==='2'); if(t){t.click(); return t.tagName+'.'+t.className} return 'NONE '+c.length"""))
  time.sleep(6)
  it2 = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  print("Trang 2 item đầu:", it2[0].text.replace("\n", " ⏎ ")[:250] if it2 else "")
d.quit()
