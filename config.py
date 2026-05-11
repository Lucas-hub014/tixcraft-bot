#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
config.py - 全域設定與常數
"""

import os

# 伺服器設定
SERVER_HOST = os.environ.get("TIX_HOST", "0.0.0.0")
SERVER_PORT = int(os.environ.get("TIX_PORT", "8080"))

# 路徑設定
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_DIR = os.path.join(BASE_DIR, "sessions")
TASK_LOG_DIR = os.path.join(BASE_DIR, "task_logs")
CAPTCHA_DIR = os.path.join(BASE_DIR, "captcha_images")

os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(TASK_LOG_DIR, exist_ok=True)
os.makedirs(CAPTCHA_DIR, exist_ok=True)

# TixCraft 相關
BASE_URL = "https://tixcraft.com"
LOGIN_URL = f"{BASE_URL}/login"

# HTTP Headers
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

# Selenium 設定
SELENIUM_PAGE_ZOOM = "50%"

CHROME_OPTIONS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--window-size=1280,900",
    "--lang=zh-TW",
]

# 搶票行為設定
DEFAULT_TICKET_NUMBER = 1
DEFAULT_ACTIVITY_INDEX = 0
DEFAULT_RULE = "random"

# 重試與等待 (秒)
REQUEST_TIMEOUT = 15
RETRY_INTERVAL = 2
MAX_RETRY_COUNT = 50
SOLD_OUT_REFRESH_INTERVAL = 3

# OCR 設定
OCR_ENABLE = True
OCR_IMAGE_SOURCE = "canvas"  # canvas | network
