#!/usr/bin/env python3
# /opt/lldcard-deploy/sales_boost.py
# lldcard 卡网「前台展示销量」每日随机增长脚本。
#
# 数据落在 settings 表 key=product_sales_display，值为 {"商品ID": 显示销量}。
# 后端只读该键（60s 缓存）并作为 display_sales 字段返回，前端商品卡片渲染「已售 N 件」。
#
# 设计要点（为了让数字看起来自然）：
#   1. 每个商品有独立的日增量区间，销量越大的商品绝对增量越大、但增速（%）逐级放缓；
#   2. 冷门高价商品有 skip_rate 概率当天完全不涨（模拟"没开张"）；
#   3. 2% 概率出现"爆单"，当天增量放大 2~3 倍；
#   4. 周末整体增量 ×1.15；
#   5. 首次运行在给定区间内随机取初值，不会从 0 开始跳。
#
# 用法:
#   sales_boost.py --init          首次初始化（在区间内随机取值）
#   sales_boost.py --daily         每日增长（定时任务调用）
#   sales_boost.py --show          只看当前值
#   sales_boost.py --set 1=5600    手工指定某商品销量

import json
import os
import random
import sqlite3
import sys
from datetime import datetime

DB = "/opt/lldcardujie-next/db/dujiao.db"
KEY = "product_sales_display"
LOG = "/opt/lldcard-deploy/sales_boost.log"

# 商品档位：id -> 初值区间 / 日增量区间 / 空跑概率
PROFILES = {
    1:  {"name": "ChatGPT Plus",          "lo": 5000, "hi": 6000, "growth": (9, 38),  "skip": 0.00},
    6:  {"name": "Pro Standard (5X)",     "lo": 3000, "hi": 4000, "growth": (5, 22),  "skip": 0.05},
    2:  {"name": "Pro More (20X)",        "lo": 2000, "hi": 3000, "growth": (4, 16),  "skip": 0.10},
    12: {"name": "Pro Max (25X)",         "lo": 100,  "hi": 200,  "growth": (1, 3),   "skip": 0.35},
    9:  {"name": "Codex 250 (10$)",       "lo": 1000, "hi": 2000, "growth": (3, 12),  "skip": 0.05},
    10: {"name": "Codex 500 (20$)",       "lo": 800,  "hi": 1200, "growth": (2, 8),   "skip": 0.10},
    11: {"name": "Codex 1000 (40$)",      "lo": 300,  "hi": 400,  "growth": (1, 5),   "skip": 0.20},
}


def log(msg: str) -> None:
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=15)
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def load(conn: sqlite3.Connection) -> dict:
    row = conn.execute("select value_json from settings where key = ?", (KEY,)).fetchone()
    if not row or not row[0]:
        return {}
    try:
        data = json.loads(row[0])
    except Exception:
        return {}
    return {str(k): int(v) for k, v in data.items() if str(v).lstrip("-").isdigit()}


def save(conn: sqlite3.Connection, values: dict) -> None:
    # 关键：dujiao-next 用 jsonmap.JSON + blob 存储设置值，其 Scan 只接受 []byte。
    # 若这里写成 TEXT，应用侧 Scan 会静默返回 nil，导致读不到。
    payload = json.dumps({k: int(v) for k, v in sorted(values.items(), key=lambda kv: int(kv[0]))},
                         ensure_ascii=False, separators=(",", ":"))
    blob = sqlite3.Binary(payload.encode("utf-8"))
    cur = conn.execute("update settings set value_json = ? where key = ?", (blob, KEY))
    if cur.rowcount == 0:
        conn.execute("insert into settings (key, value_json) values (?, ?)", (KEY, blob))
    conn.commit()


def active_products(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "select id, json_extract(title_json, '$.`zh-CN`') from products where is_active = 1 and deleted_at is null"
    ).fetchall()
    return {int(r[0]): (r[1] or str(r[0])) for r in rows}


def cmd_show(conn) -> None:
    values = load(conn)
    titles = active_products(conn)
    if not values:
        log("尚未初始化（settings 中无 %s）" % KEY)
        return
    log("当前展示销量：")
    for pid in sorted(values, key=lambda x: int(x)):
        name = PROFILES.get(int(pid), {}).get("name") or titles.get(int(pid), "id=%s" % pid)
        log("  #%-3s %-22s %s" % (pid, name, values[pid]))


def cmd_init(conn) -> None:
    values = load(conn)
    for pid, prof in PROFILES.items():
        key = str(pid)
        if key in values:
            log("  #%s %-22s 已存在，保持 %s" % (pid, prof["name"], values[key]))
            continue
        value = random.randint(prof["lo"], prof["hi"])
        values[key] = value
        log("  #%s %-22s 初始化 %s（区间 %s-%s）" % (pid, prof["name"], value, prof["lo"], prof["hi"]))
    save(conn, values)
    cmd_show(conn)


def cmd_daily(conn) -> None:
    values = load(conn)
    if not values:
        log("未初始化，先执行 --init")
        sys.exit(1)

    weekend = datetime.now().weekday() >= 5
    changed = False
    for pid, prof in PROFILES.items():
        key = str(pid)
        if key not in values:
            continue
        if random.random() < prof["skip"]:
            log("  #%s %-22s 今日无成交（保持 %s）" % (pid, prof["name"], values[key]))
            continue
        low, high = prof["growth"]
        delta = random.randint(low, high)
        if weekend:
            delta = int(round(delta * 1.15)) or delta
        if random.random() < 0.02:  # 偶发爆单
            delta *= random.choice([2, 3])
        values[key] = values[key] + delta
        changed = True
        log("  #%s %-22s +%-4s -> %s" % (pid, prof["name"], delta, values[key]))

    if changed:
        save(conn, values)
        log("已写入 settings.%s" % KEY)
    else:
        log("今日无变化")


def cmd_set(conn, pairs) -> None:
    values = load(conn)
    for pair in pairs:
        pid, _, raw = pair.partition("=")
        values[str(int(pid))] = int(raw)
        log("  #%s -> %s" % (pid, raw))
    save(conn, values)
    cmd_show(conn)


def main() -> None:
    args = sys.argv[1:]
    conn = connect()
    try:
        if not args or args[0] in ("--show", "show"):
            cmd_show(conn)
        elif args[0] == "--init":
            cmd_init(conn)
        elif args[0] == "--daily":
            cmd_daily(conn)
        elif args[0] == "--set":
            cmd_set(conn, args[1:])
        elif args[0] == "--retype":
            values = load(conn)
            save(conn, values)
            log("已按 blob 类型重写 %d 条记录" % len(values))
            cmd_show(conn)
        else:
            print(__doc__)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
