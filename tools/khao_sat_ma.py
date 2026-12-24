# -*- coding: utf-8 -*-
"""Đối chiếu: tra từng mã TBMT bot báo 'Chưa có KQ' xem trên danh sách đang ở trạng thái gì."""
import os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import scraper as S
import ketqua as K

CODES = ["IB2600622845", "IB2600621696", "IB2600627013", "IB2600632208", "IB2600632434",
         "IB2600632826", "IB2600633139", "IB2600634205"]
d = S.setup_driver(); w = WebDriverWait(d, 60)
for c in CODES:
  try:
    d.get(S.URL); S._wait_items(d, w); time.sleep(2)
    inp = d.find_element(By.NAME, "keyword"); old = d.find_elements(By.CLASS_NAME, "content__body__left__item")
    inp.clear(); inp.send_keys(c); inp.send_keys(Keys.ENTER)
    try: WebDriverWait(d, 30).until(EC.staleness_of(old[0]))
    except Exception: pass
    S._wait_items(d, w); time.sleep(3)
    its = d.find_elements(By.CLASS_NAME, "content__body__left__item")
    hit = [i for i in its if c in i.text]
    if not hit:
      print(c, "-> không thấy trên danh sách"); continue
    t = hit[0].text
    st = [s.text for s in hit[0].find_elements(By.CSS_SELECTOR, "[class*=notice]")]
    print(c, "->", st, "| Đóng thầu:", S.get_block("Đóng thầu", t, 1) or S.get_block("Thời điểm đóng thầu", t, 1),
          "| NT trúng:", S.get_block("Nhà thầu trúng thầu", t, 1))
  except Exception as e:
    print(c, "lỗi", e.__class__.__name__)
d.quit()
