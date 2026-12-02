#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""IndexNow 增量推送：sitemap 里的 URL 发生变化时，推给 Bing/Yandex。
由 cron 每天跑一次；无变化则不发请求，避免浪费配额。"""
import json, os, sys, hashlib, urllib.request

KEY = "ae1cfed7985bac2004bfe80724c5f985"
HOST = "lldcard.cc.cd"
SITEMAP = "https://lldcard.cc.cd/sitemap.xml"
STATE = "/opt/lldcard-seo/.indexnow-last.txt"
LOG = "/var/log/lldcard-indexnow.log"


def log(msg):
    line = "[%s] %s" % (__import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    req = urllib.request.Request(SITEMAP, headers={"User-Agent": "lldcard-indexnow/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        xml = r.read().decode("utf-8", "replace")

    urls = []
    for chunk in xml.split("<loc>")[1:]:
        urls.append(chunk.split("</loc>")[0].strip())
    if not urls:
        log("sitemap 为空，跳过")
        return

    digest = hashlib.sha256("\n".join(sorted(urls)).encode()).hexdigest()
    last = ""
    if os.path.exists(STATE):
        last = open(STATE).read().strip()
    if digest == last:
        log("URL 未变化（%d 条），跳过推送" % len(urls))
        return

    payload = {
        "host": HOST,
        "key": KEY,
        "keyLocation": "https://%s/%s.txt" % (HOST, KEY),
        "urlList": urls[:10000],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST")
    req.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            log("推送 %d 条，HTTP %d" % (len(urls), r.status))
    except Exception as exc:
        log("推送失败: %s" % exc)
        return
    with open(STATE, "w") as f:
        f.write(digest)


if __name__ == "__main__":
    main()
