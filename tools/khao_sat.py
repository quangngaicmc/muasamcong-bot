# -*- coding: utf-8 -*-
"""Khảo sát các chế độ tìm kiếm trên muasamcong (chỉ in ra log, không ghi sheet)."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import scraper as S

MODES = ["Số TBMT", "KHLCNT", "YCBG", "TBMT chào giá trực tuyến rút gọn"]
d = S.setup_driver()
w = WebDriverWait(d, 60)
os.makedirs("output", exist_ok=True)

def dump_items(tag):
  items = d.find_elements(By.CLASS_NAME, "content__body__left__item")
  print(f"   URL: {d.current_url}")
  print(f"   Số item (content__body__left__item): {len(items)}")
  for it in items[:3]:
    print("   ---- ITEM ----")
    print("   " + it.text.replace("\n", " ⏎ ")[:700])
    try:
      print("   LINK:", (it.find_element(By.TAG_NAME, "a").get_attribute("href") or "")[:400])
    except Exception:
      pass
  if not items:
    js = """const c={};document.querySelectorAll('[class]').forEach(e=>{e.classList.forEach(k=>{c[k]=(c[k]||0)+1})});
    return Object.entries(c).filter(x=>x[1]>=8&&x[1]<=100).sort((a,b)=>b[1]-a[1]).slice(0,40);"""
    print("   Class lặp lại nhiều:", d.execute_script(js))
  d.save_screenshot(f"output/khaosat_{tag}.png")

try:
  for attempt in range(3):
    try:
      d.get(S.URL)
      w.until(EC.presence_of_element_located((By.CLASS_NAME, "content__body__left__item")))
      break
    except Exception as e:
      print("load retry", e.__class__.__name__); time.sleep(10)
  time.sleep(3)
  # Mô tả nhóm radio
  radios = d.find_elements(By.CSS_SELECTOR, "input[type=radio]")
  print(f"== Có {len(radios)} radio")
  for r in radios:
    lab = d.execute_script("""const r=arguments[0];let l=r.closest('label');
      if(!l&&r.id)l=document.querySelector('label[for="'+r.id+'"]');
      return (l?l.innerText:(r.parentElement?r.parentElement.innerText:''))""", r)
    print(f"   radio name={r.get_attribute('name')} value={r.get_attribute('value')} checked={r.is_selected()} label={str(lab).strip()[:60]!r}")
  btns = d.find_elements(By.XPATH, "//button")
  print("== Nút:", [ (b.text.strip()[:30], b.get_attribute('class')) for b in btns if b.is_displayed()][:20])

  for idx, mode in enumerate(MODES):
    print(f"\n######## CHẾ ĐỘ: {mode} ########")
    try:
      lab = d.find_element(By.XPATH, f"//label[contains(normalize-space(.), '{mode}')]")
      d.execute_script("arguments[0].scrollIntoView({block:'center'});arguments[0].click();", lab)
      time.sleep(2)
      ph = d.find_elements(By.CSS_SELECTOR, "input[type=text], input[type=search]")
      print("   Placeholder ô tìm:", [p.get_attribute("placeholder") for p in ph if p.is_displayed()][:3])
      # bấm nút tìm (kính lúp) cạnh ô nhập
      clicked = d.execute_script("""
        const inp=[...document.querySelectorAll('input')].find(i=>i.offsetParent&&/Nhập/i.test(i.placeholder||''));
        if(!inp) return 'no-input';
        let p=inp.parentElement;
        for(let k=0;k<4&&p;k++){const b=p.querySelector('button');if(b){b.click();return 'clicked:'+b.className;}p=p.parentElement;}
        inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',keyCode:13,bubbles:true}));return 'enter';""")
      print("   Tìm:", clicked)
      time.sleep(8)
      if len(d.window_handles) > 1:
        d.switch_to.window(d.window_handles[-1]); print("   (mở tab mới)")
      dump_items(idx)
      if len(d.window_handles) > 1:
        d.close(); d.switch_to.window(d.window_handles[0])
    except Exception as e:
      print("   LỖI:", e.__class__.__name__, str(e)[:200])
      dump_items(f"{idx}_err")
finally:
  d.quit()
