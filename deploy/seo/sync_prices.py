# -*- coding: utf-8 -*-
"""改价后一键同步：把博客正文里的 <span data-pid="N"> 更新为商品当前价。

用法：
    python3 /opt/lldcard-seo/sync_prices.py           # 同步
    python3 /opt/lldcard-seo/sync_prices.py --dry-run # 只看差异，不写库
    python3 /opt/lldcard-seo/sync_prices.py --force   # 忽略快照，按商品当前价全量刷新

同步完成后自动重建静态页并推送 IndexNow。
"""
import json, os, re, sqlite3, sys, urllib.request

DB = "/opt/lldcardujie-next/db/dujiao.db"
API = "http://127.0.0.1:8320/api/v1/public/products?page=1&page_size=200"
GEN = "/opt/lldcard-seo/generate.py"
SNAP = "/opt/lldcard-seo/.price-snapshot.json"
LOG = "/var/log/lldcard-sync-prices.log"


def log(msg):
    import datetime
    line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def fetch_prices():
    req = urllib.request.Request(API, headers={"User-Agent": "lldcard-sync/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    return {str(p["id"]): "%.2f" % float(p["price_amount"]) for p in data.get("data") or []}


def fmt(v):
    """118.00 -> 118；118.50 -> 118.5"""
    s = ("%.2f" % float(v)).rstrip("0").rstrip(".")
    return s


def sync(dry_run=False, force=False):
    prices = fetch_prices()
    snap = {}
    if os.path.exists(SNAP) and not force:
        try:
            snap = json.load(open(SNAP, encoding="utf-8"))
        except Exception:
            snap = {}

    changed_ids = [pid for pid, v in prices.items() if snap.get(pid) != v]
    if not force and not changed_ids:
        log("价格无变化（%d 个商品），跳过" % len(prices))
        return 0

    log("价格变化：%s" % ", ".join("id=%s %s→%s" % (pid, snap.get(pid, "?"), prices[pid]) for pid in changed_ids))

    con = sqlite3.connect(DB)
    cur = con.cursor()
    rows = cur.execute("SELECT id, slug, content_json FROM posts WHERE type='blog'").fetchall()
    touched = 0
    for rowid, slug, raw in rows:
        data = json.loads(raw)
        orig = json.dumps(data, ensure_ascii=False)
        hits = 0
        for lang in ("zh-CN", "zh-TW"):
            text = data.get(lang) or ""
            for pid in prices:
                if not force and pid not in changed_ids:
                    continue
                pat = re.compile(r'(<span class="dj-price" data-pid="%s">)¥[\d.]+(</span>)' % pid)
                new_text, n = pat.subn(lambda m: m.group(1) + "¥" + fmt(prices[pid]) + m.group(2), text)
                if n:
                    hits += n
                    text = new_text
            data[lang] = text
        if hits:
            touched += hits
            print("  %-32s 更新 %d 处" % (slug, hits))
            if not dry_run:
                out = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                cur.execute("UPDATE posts SET content_json=? WHERE id=?", (out, rowid))
    if not dry_run:
        con.commit()
    con.close()

    log(("预览" if dry_run else "同步") + "完成：%d 处价格更新" % touched)
    if dry_run:
        return touched

    with open(SNAP, "w", encoding="utf-8") as f:
        json.dump(prices, f, ensure_ascii=False, indent=2)

    # 重建静态页 + 推送
    if os.path.exists(GEN):
        os.system("/usr/bin/python3 %s > /dev/null 2>&1" % GEN)
        log("静态页已重建")
    os.system("/usr/bin/python3 /opt/lldcard-seo/indexnow_push.py > /dev/null 2>&1")
    log("IndexNow 已推送")
    return touched


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv
    force = "--force" in sys.argv
    sync(dry_run=dry, force=force)
