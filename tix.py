#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tix.py - TixCraft 搶票核心邏輯模組 (2Captcha 終極防彈不漏接版)
"""

import os
import re
import json
import time
import random
import base64
import threading
import traceback
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass, field, asdict
from urllib.parse import urljoin, urlparse

import requests
from lxml import etree

# Selenium 相關
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select
from webdriver_manager.chrome import ChromeDriverManager

from config import (
    BASE_URL, SESSION_DIR, TASK_LOG_DIR, CAPTCHA_DIR,
    HEADERS, CHROME_OPTIONS, REQUEST_TIMEOUT,
    RETRY_INTERVAL, MAX_RETRY_COUNT, SOLD_OUT_REFRESH_INTERVAL,
    SELENIUM_PAGE_ZOOM,
)

os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(TASK_LOG_DIR, exist_ok=True)
os.makedirs(CAPTCHA_DIR, exist_ok=True)

def _build_zoom_script(zoom: str) -> str:
    return f"""
(() => {{
    const zoom = {json.dumps(zoom)};
    const applyZoom = () => {{
        if (document.documentElement) {{ document.documentElement.style.zoom = zoom; }}
        if (document.body) {{ document.body.style.zoom = zoom; }}
    }};
    applyZoom();
    document.addEventListener('DOMContentLoaded', applyZoom);
    window.addEventListener('load', applyZoom);
}})();
"""

@dataclass
class TicketTask:
    id: str
    name: str
    activity_url: str
    activity_index: int = 0
    ticket_number: int = 1
    area_name: str = ""
    area_price: int = 0
    rule: str = "random"
    session_name: str = "default"
    mode: str = "requests"
    payment_method: str = "ATM"
    status: str = "idle"
    logs: List[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict: return asdict(self)
    @classmethod
    def from_dict(cls, d: dict) -> "TicketTask":
        d.setdefault("mode", "requests")
        d.setdefault("payment_method", "ATM")
        return cls(**d)

def _task_state_path(task_id: str) -> str: return os.path.join(TASK_LOG_DIR, f"{task_id}.json")

def _persist_task_snapshot(task: TicketTask):
    try:
        with open(_task_state_path(task.id), "w", encoding="utf-8") as f:
            json.dump(task.to_dict(), f, ensure_ascii=False, indent=2)
    except Exception: pass

class SessionManager:
    def __init__(self, session_dir: str = SESSION_DIR):
        self.session_dir = session_dir
        os.makedirs(session_dir, exist_ok=True)
    def list_sessions(self) -> List[str]:
        return [f.replace(".json", "") for f in os.listdir(self.session_dir) if f.endswith(".json")]
    def save_session(self, name: str, cookies: List[dict], extra: Optional[dict] = None):
        path = os.path.join(self.session_dir, f"{name}.json")
        data = {"cookies": cookies, "saved_at": time.time(), "extra": extra or {}}
        with open(path, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    def load_session(self, name: str) -> Optional[dict]:
        path = os.path.join(self.session_dir, f"{name}.json")
        if not os.path.exists(path): return None
        with open(path, "r", encoding="utf-8") as f: return json.load(f)
    def delete_session(self, name: str) -> bool:
        path = os.path.join(self.session_dir, f"{name}.json")
        if os.path.exists(path):
            os.remove(path)
            return True
        return False

class FBLoginHelper:
    def __init__(self): self.driver: Optional[webdriver.Chrome] = None
    def _create_driver(self) -> webdriver.Chrome:
        opts = ChromeOptions()
        opts.add_argument("--disable-blink-features=AutomationControlled")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option('useAutomationExtension', False)
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--lang=zh-TW")
        service = ChromeService(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=opts)
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"})
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": _build_zoom_script(SELENIUM_PAGE_ZOOM)})
        return driver
    def start_browser(self):
        if self.driver:
            try: self.driver.quit()
            except: pass
        self.driver = self._create_driver()
        self.driver.get(f"{BASE_URL}/login")
        return self.driver.current_url
    def click_fb_login(self) -> str:
        if not self.driver: raise RuntimeError("Browser not started")
        try:
            for sel in ["//a[contains(@href,'/login/facebook')]", "//a[contains(text(),'Facebook')]", "//a[contains(@class,'facebook')]"]:
                try:
                    self.driver.find_element(By.XPATH, sel).click()
                    time.sleep(2)
                    return self.driver.current_url
                except: continue
            return self.driver.current_url
        except Exception as e: return str(e)
    def get_current_cookies(self) -> List[dict]: return self.driver.get_cookies() if self.driver else []
    def is_logged_in(self) -> bool:
        if not self.driver: return False
        try:
            self.driver.get(BASE_URL)
            time.sleep(2)
            return len(self.driver.find_elements(By.CLASS_NAME, "user-name")) > 0
        except: return False
    def close(self):
        if self.driver:
            try: self.driver.quit()
            except: pass
            self.driver = None
    def __del__(self): self.close()

# =============================================================================
# 商業級 API 驗證碼辨識
# =============================================================================
class CaptchaSolver:
    def __init__(self):
        # ⚠️ 請將下一行的字串替換成你的 2Captcha API Key
        self.api_key = "c4fc419b97e5ab0452f7150ac2625ac4"

    def solve(self, image_bytes: bytes, log_func) -> str:
        if not self.api_key or "填在這裡" in self.api_key:
            log_func("❌ 尚未設定 API Key，拒絕連線！")
            return ""

        b64_img = base64.b64encode(image_bytes).decode('utf-8')
        create_url = "https://2captcha.com/in.php"
        payload = {"key": self.api_key, "method": "base64", "body": b64_img, "json": 1}
        
        try:
            res = requests.post(create_url, data=payload, timeout=10).json()
            if res.get("status") != 1:
                log_func(f"❌ 伺服器拒收圖片: {res.get('request')}")
                return ""
            task_id = res.get("request")
        except Exception as e:
            log_func(f"❌ 上傳失敗: {e}")
            return ""

        log_func("☁️ 圖片已進入雲端運算排隊序列...")
        for i in range(25): 
            time.sleep(2)
            log_func(f"⏳ 雲端運算中... (已等待 {i*2+2} 秒)")
            try:
                fetch_url = f"https://2captcha.com/res.php?key={self.api_key}&action=get&id={task_id}&json=1"
                ans_res = requests.get(fetch_url, timeout=10).json()
                if ans_res.get("status") == 1:
                    raw_code = str(ans_res.get("request", ""))
                    clean_code = re.sub(r'[^a-zA-Z0-9]', '', raw_code)
                    log_func(f"✅ 雲端辨識成功！取得解答: '{clean_code}'")
                    return clean_code
                elif ans_res.get("request") != "CAPCHA_NOT_READY":
                    log_func(f"❌ 解析失敗: {ans_res.get('request')}")
                    return ""
            except Exception:
                continue
                
        log_func("❌ 雲端運算超時！放棄本次辨識。")
        return ""

class TixCraftBot:
    def __init__(self, task: TicketTask, session_manager: SessionManager):
        self.task, self.sm = task, session_manager
        self._stop_event, self._running = threading.Event(), False
    def log(self, msg: str):
        self.task.logs.append(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}")
        if len(self.task.logs) > 500: self.task.logs = self.task.logs[-400:]
        _persist_task_snapshot(self.task)
    def stop(self): self._stop_event.set(); self._running = False
    def is_stopped(self) -> bool: return self._stop_event.is_set()
    def run(self):
        self._running = True; self.task.status = "failed"; self.log("請使用 Selenium 模式。"); self._running = False

# =============================================================================
# Selenium 搶票機器人
# =============================================================================
class SeleniumTixCraftBot:
    def __init__(self, task: TicketTask, session_manager: SessionManager):
        self.task = task
        self.sm = session_manager
        self.driver: Optional[webdriver.Chrome] = None
        self._stop_event = threading.Event()
        self._running = False

    def log(self, msg: str):
        self.task.logs.append(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}")
        if len(self.task.logs) > 500: self.task.logs = self.task.logs[-400:]
        self.task.updated_at = time.time()
        _persist_task_snapshot(self.task)
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}")

    def _create_driver(self) -> webdriver.Chrome:
        opts = ChromeOptions()
        for arg in CHROME_OPTIONS: opts.add_argument(arg)
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        service = ChromeService(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=opts)
        driver.set_page_load_timeout(30)
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"})
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": _build_zoom_script(SELENIUM_PAGE_ZOOM)})
        return driver

    def load_cookies(self):
        sess = self.sm.load_session(self.task.session_name)
        if not sess: raise RuntimeError("找不到 Session")
        self.driver.get(BASE_URL)
        time.sleep(1)
        for c in sess.get("cookies", []):
            try: self.driver.add_cookie({"name": c.get("name"), "value": c.get("value"), "domain": c.get("domain", ".tixcraft.com"), "path": c.get("path", "/")})
            except: pass
        self.log("已載入 Cookie")

    def stop(self):
        self._stop_event.set()
        self._running = False
        self.log("收到停止指令")

    def is_stopped(self) -> bool: return self._stop_event.is_set()

    def run(self):
        self._running = True
        self._stop_event.clear()
        self.task.status = "running"
        self.log("=" * 40)
        self.log(f"[Selenium Mode] 啟動！目標: {self.task.name}")
        self.log("=" * 40)

        try:
            self.driver = self._create_driver()
            self.load_cookies()
            captcha_solver = CaptchaSolver()

            start_url = self.task.activity_url.replace("/activity/detail/", "/activity/game/")
            self.driver.get(start_url)
            time.sleep(2)

            while not self.is_stopped():
                try: 
                    self.driver.switch_to.alert.accept()
                    time.sleep(0.5)
                except: pass

                try: curr_url = self.driver.current_url
                except: time.sleep(1); continue

                # ================= 處理付款確認 =================
                if "/ticket/checkout" in curr_url or "/ticket/payment" in curr_url:
                    self.task.status = "success"
                    self.log("🎉 成功進入付款頁面！腳本已停止，請手動結帳。")
                    return

                # ================= 處理場次 =================
                elif "/activity/game/" in curr_url:
                    try:
                        rows = self.driver.find_elements(By.XPATH, '//tr[contains(@class,"gridc")]|//td[@class="gridc"]')
                        if rows and self.task.activity_index < len(rows):
                            row = rows[self.task.activity_index]
                            if "售完" in row.text:
                                time.sleep(SOLD_OUT_REFRESH_INTERVAL); self.driver.refresh(); continue
                            btn = row.find_element(By.XPATH, ".//button|.//a[contains(text(), '立即')]")
                            self.driver.execute_script("arguments[0].click();", btn)
                            time.sleep(1.5)
                        else: time.sleep(SOLD_OUT_REFRESH_INTERVAL); self.driver.refresh()
                    except: time.sleep(RETRY_INTERVAL); self.driver.refresh()

                # ================= 處理區域 =================
                elif "/ticket/area" in curr_url:
                    try:
                        links = self.driver.find_elements(By.XPATH, '//ul[@class="area-list"]//a|//a[contains(@onclick,"areaTicket")]')
                        if not links: time.sleep(SOLD_OUT_REFRESH_INTERVAL); self.driver.refresh(); continue
                        
                        target = random.choice([l for l in links if "售完" not in l.text]) if links else None
                        if target:
                            self.driver.execute_script("arguments[0].click();", target)
                            time.sleep(1.5)
                        else: time.sleep(SOLD_OUT_REFRESH_INTERVAL); self.driver.refresh()
                    except: time.sleep(RETRY_INTERVAL); self.driver.refresh()

                # ================= 處理表單與驗證碼 =================
                elif "/ticket/ticket" in curr_url:
                    try:
                        # 0. 關閉干擾橫幅
                        try:
                            cookie_btn = self.driver.find_elements(By.XPATH, "//button[contains(text(), '接受') or contains(text(), 'Accept')]")
                            if cookie_btn: cookie_btn[0].click()
                        except: pass

                        # 1. 勾選同意條款
                        try:
                            agree = WebDriverWait(self.driver, 5).until(EC.presence_of_element_located((By.ID, "TicketForm_agree")))
                            if not agree.is_selected():
                                self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", agree)
                                time.sleep(0.2)
                                agree.click()
                                self.log("已勾選同意條款")
                        except Exception as e:
                            self.log("找不到同意條款勾選框")

                        # 2. 選擇張數
                        try:
                            sel_elem = self.driver.find_element(By.XPATH, "//select[contains(@name, 'TicketForm[ticketPrice]')]")
                            Select(sel_elem).select_by_value(str(self.task.ticket_number))
                            self.log(f"已選取 {self.task.ticket_number} 張票")
                        except Exception as e:
                            self.log("選取張數失敗，可能只有單一選項")

                        # 3. 雲端驗證碼
                        captcha_solved = False
                        for attempt in range(5): 
                            try:
                                img_elem = WebDriverWait(self.driver, 5).until(
                                    EC.visibility_of_element_located((By.ID, "TicketForm_verifyCode-image"))
                                )
                                time.sleep(0.5) 

                                b64_str = self.driver.execute_script("""
                                    var img = document.getElementById('TicketForm_verifyCode-image');
                                    var canvas = document.createElement('canvas');
                                    canvas.width = img.naturalWidth || img.width;
                                    canvas.height = img.naturalHeight || img.height;
                                    canvas.getContext('2d').drawImage(img, 0, 0);
                                    return canvas.toDataURL('image/png').split(',')[1];
                                """)
                                img_bytes = base64.b64decode(b64_str)
                                
                                self.log(f"📷 提取原圖，發送至 2Captcha... (第 {attempt+1}/5 次)")
                                code = captcha_solver.solve(img_bytes, self.log)
                                
                                if code and len(code) == 4:
                                    inp = self.driver.find_element(By.NAME, "TicketForm[verifyCode]")
                                    inp.clear()
                                    inp.send_keys(code)
                                    self.log(f"⌨️ 驗證碼 '{code}' 已輸入！")
                                    captcha_solved = True
                                    break
                                else:
                                    self.log(f"⚠️ 長度異常或失敗 ({code})，點擊換圖重試...")
                                    img_elem.click() 
                                    time.sleep(1.5) 
                            except Exception as e:
                                self.log(f"⚠️ 驗證碼處理異常: {e}")
                                break

                        if not captcha_solved:
                            self.log("⏸️ 洗圖次數用盡，請「手動輸入」並「自己按確認」！等待跳轉...")
                            for _ in range(120): 
                                if self.is_stopped() or "/ticket/ticket" not in self.driver.current_url: break
                                time.sleep(1)
                            continue

                        # 4. 點擊送出按鈕 (終極地毯式掃描防漏接版)
                        submit_clicked = False
                        submit_xpaths = [
                            "//button[@id='ticketPriceSubmit']",
                            "//input[@id='ticketPriceSubmit']",
                            "//button[contains(text(), '確認張數')]",
                            "//button[contains(text(), '確認')]",
                            "//a[contains(text(), '確認張數')]",
                            "//input[@type='submit']",
                            "//button[contains(@class, 'btn-primary')]"
                        ]
                        
                        for xpath in submit_xpaths:
                            try:
                                btns = self.driver.find_elements(By.XPATH, xpath)
                                for btn in btns:
                                    if btn.is_displayed() and btn.is_enabled():
                                        self.driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                                        time.sleep(0.2)
                                        try:
                                            btn.click() # 原生點擊
                                        except:
                                            self.driver.execute_script("arguments[0].click();", btn) # JS 強制點擊
                                        self.log(f"🚀 已成功點擊送出按鈕！等待伺服器回應...")
                                        submit_clicked = True
                                        break
                            except: pass
                            if submit_clicked: break
                            
                        if not submit_clicked:
                            self.log("❌ 徹底找不到送出按鈕！切換手動模式...")
                            for _ in range(120): 
                                if self.is_stopped() or "/ticket/ticket" not in self.driver.current_url: break
                                time.sleep(1)
                            continue

                        time.sleep(3)
                    except Exception as e: 
                        self.log(f"表單發生未知錯誤: {str(e).splitlines()[0]}")

                # ================= 排隊頁面 =================
                elif "/ticket/order" in curr_url or "/ticket/check" in curr_url:
                    self.log("排隊跳轉中...")
                    time.sleep(2)

                time.sleep(0.5)
        except SoldOutError as e: self.task.status = "failed"; self.log(f"已售完: {e}")
        except Exception as e: self.task.status = "failed"; self.log(f"系統錯誤: {e}"); self.log(traceback.format_exc())
        finally:
            self._running = False
            if self.driver: 
                try: self.driver.quit()
                except: pass

class BotThread(threading.Thread):
    def __init__(self, bot: SeleniumTixCraftBot):
        super().__init__(daemon=True)
        self.bot = bot
    def run(self): self.bot.run()