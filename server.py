#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
server.py - TixCraft 搶票控制伺服器

提供 REST API 與網頁介面：
- Session 管理 (FB 登入)
- 搶票任務 CRUD
- 即時日誌 (Server-Sent Events)
- 任務啟動/停止
"""

import os
import json
import time
import uuid
import threading
from typing import Optional

from flask import Flask, request, jsonify, render_template, Response

from tix import (
    SessionManager,
    FBLoginHelper,
    TixCraftBot,
    SeleniumTixCraftBot,
    TicketTask,
    TASK_LOG_DIR,
    SESSION_DIR,
)
from config import SERVER_HOST, SERVER_PORT

app = Flask(__name__)

# 全域狀態
session_manager = SessionManager(SESSION_DIR)
fb_helper: Optional[FBLoginHelper] = None

# 任務儲存
tasks: dict[str, TicketTask] = {}
tasks_lock = threading.Lock()

# 執行中 bot
running_bots: dict[str, TixCraftBot] = {}


def _task_path(task_id: str) -> str:
    return os.path.join(TASK_LOG_DIR, f"{task_id}.json")


def save_task(task: TicketTask):
    with open(_task_path(task.id), "w", encoding="utf-8") as f:
        json.dump(task.to_dict(), f, ensure_ascii=False, indent=2)


def load_tasks():
    global tasks
    if not os.path.exists(TASK_LOG_DIR):
        return
    for fname in os.listdir(TASK_LOG_DIR):
        if fname.endswith(".json"):
            try:
                with open(os.path.join(TASK_LOG_DIR, fname), "r", encoding="utf-8") as f:
                    d = json.load(f)
                    t = TicketTask.from_dict(d)
                    # 重啟後狀態歸為 idle/stopped
                    if t.status == "running":
                        t.status = "stopped"
                        t.logs.append(f"[系統] 伺服器重啟，任務已停止")
                    tasks[t.id] = t
            except Exception:
                continue


# =============================================================================
# API 路由
# =============================================================================

@app.route("/")
def index():
    return render_template("index.html")


# ---------------------------------------------------------------------------
# Session (FB 登入)
# ---------------------------------------------------------------------------

@app.route("/api/sessions", methods=["GET"])
def list_sessions():
    return jsonify({"sessions": session_manager.list_sessions()})


@app.route("/api/sessions/<name>", methods=["DELETE"])
def delete_session(name: str):
    ok = session_manager.delete_session(name)
    return jsonify({"success": ok})


@app.route("/api/fb_login/start", methods=["POST"])
def fb_login_start():
    global fb_helper
    if fb_helper:
        try:
            fb_helper.close()
        except Exception:
            pass
    fb_helper = FBLoginHelper()
    url = fb_helper.start_browser()
    return jsonify({"success": True, "url": url, "message": "瀏覽器已開啟，請手動點選 Facebook 登入"})


@app.route("/api/fb_login/click_fb", methods=["POST"])
def fb_login_click_fb():
    global fb_helper
    if not fb_helper or not fb_helper.driver:
        return jsonify({"success": False, "error": "瀏覽器尚未啟動"}), 400
    current_url = fb_helper.click_fb_login()
    return jsonify({"success": True, "url": current_url})


@app.route("/api/fb_login/status", methods=["GET"])
def fb_login_status():
    global fb_helper
    if not fb_helper or not fb_helper.driver:
        return jsonify({"success": False, "error": "瀏覽器尚未啟動"}), 400
    is_logged = fb_helper.is_logged_in()
    cookies = fb_helper.get_current_cookies()
    return jsonify({"success": True, "is_logged_in": is_logged, "cookie_count": len(cookies)})


@app.route("/api/fb_login/save", methods=["POST"])
def fb_login_save():
    global fb_helper
    if not fb_helper or not fb_helper.driver:
        return jsonify({"success": False, "error": "瀏覽器尚未啟動"}), 400
    data = request.get_json(force=True) or {}
    name = data.get("name", "default").strip()
    if not name:
        name = "default"
    cookies = fb_helper.get_current_cookies()
    session_manager.save_session(name, cookies, extra={"saved_via": "fb_login", "saved_at": time.time()})
    fb_helper.close()
    fb_helper = None
    return jsonify({"success": True, "session_name": name, "cookie_count": len(cookies)})


@app.route("/api/fb_login/close", methods=["POST"])
def fb_login_close():
    global fb_helper
    if fb_helper:
        fb_helper.close()
        fb_helper = None
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# Task 管理
# ---------------------------------------------------------------------------

@app.route("/api/tasks", methods=["GET"])
def list_tasks():
    with tasks_lock:
        arr = [t.to_dict() for t in tasks.values()]
    return jsonify({"tasks": arr})


@app.route("/api/tasks", methods=["POST"])
def create_task():
    data = request.get_json(force=True) or {}
    task = TicketTask(
        id=str(uuid.uuid4())[:8],
        name=data.get("name", "未命名任務"),
        activity_url=data.get("activity_url", "").strip(),
        activity_index=int(data.get("activity_index", 0)),
        ticket_number=int(data.get("ticket_number", 1)),
        area_name=data.get("area_name", "").strip(),
        area_price=int(data.get("area_price", 0) or 0),
        rule=data.get("rule", "random"),
        mode=data.get("mode", "requests").strip(),
        payment_method=data.get("payment_method", "ATM").strip(), # 接收前端的付款方式
        session_name=data.get("session_name", "default").strip(),
    )
    with tasks_lock:
        tasks[task.id] = task
    save_task(task)
    return jsonify({"success": True, "task": task.to_dict()})


@app.route("/api/tasks/<task_id>", methods=["DELETE"])
def delete_task(task_id: str):
    with tasks_lock:
        bot = running_bots.pop(task_id, None)
        if bot:
            bot.stop()
        tasks.pop(task_id, None)
    path = _task_path(task_id)
    if os.path.exists(path):
        os.remove(path)
    return jsonify({"success": True})


@app.route("/api/tasks/<task_id>/start", methods=["POST"])
def start_task(task_id: str):
    with tasks_lock:
        task = tasks.get(task_id)
        if not task:
            return jsonify({"success": False, "error": "任務不存在"}), 404
        if task_id in running_bots and running_bots[task_id]._running:
            return jsonify({"success": False, "error": "任務已在執行中"}), 400

        task.status = "running"
        task.logs = []
        task.updated_at = time.time()
        if task.mode == "selenium":
            bot = SeleniumTixCraftBot(task, session_manager)
        else:
            bot = TixCraftBot(task, session_manager)
        running_bots[task_id] = bot

    def runner():
        try:
            bot.run()
        finally:
            with tasks_lock:
                running_bots.pop(task_id, None)
            save_task(task)

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    return jsonify({"success": True})


@app.route("/api/tasks/<task_id>/stop", methods=["POST"])
def stop_task(task_id: str):
    with tasks_lock:
        bot = running_bots.get(task_id)
        if bot:
            bot.stop()
            task = tasks.get(task_id)
            if task:
                task.status = "stopped"
    return jsonify({"success": True})


@app.route("/api/tasks/<task_id>/logs", methods=["GET"])
def get_logs(task_id: str):
    with tasks_lock:
        task = tasks.get(task_id)
    if not task:
        return jsonify({"success": False, "error": "任務不存在"}), 404
    return jsonify({"logs": task.logs})


@app.route("/api/tasks/<task_id>/logs/stream")
def stream_logs(task_id: str):
    def event_stream():
        last_len = 0
        while True:
            with tasks_lock:
                task = tasks.get(task_id)
            if not task:
                yield "event: end\ndata: done\n\n"
                break
            current = task.logs
            if len(current) > last_len:
                for line in current[last_len:]:
                    yield f"data: {line}\n\n"
                last_len = len(current)
            if task.status not in ("running",):
                yield "event: end\ndata: done\n\n"
                break
            time.sleep(0.5)
    return Response(event_stream(), mimetype="text/event-stream")


# =============================================================================
# 啟動
# =============================================================================
if __name__ == "__main__":
    load_tasks()
    port = SERVER_PORT
    host = SERVER_HOST
    print("=" * 50)
    print("TixCraft 搶票助手伺服器已啟動")
    print(f"請開啟瀏覽器: http://127.0.0.1:{port}")
    print(f"監聽介面: {host}:{port}")
    print("=" * 50)
    app.run(host=host, port=port, debug=False, threaded=True)