# -*- coding: utf-8 -*-
"""一次性改造：把博客正文里写死的价格标记成 <span data-pid="N">，供后续同步。
幂等：已标记的会被排除，可重复执行。"""
import json, re, sqlite3

DB = "/opt/lldcardujie-next/db/dujiao.db"

PRICE_PID = {
    "3188": 12,  # ChatGPT Pro Max（25X）
    "1050": 2,   # ChatGPT Pro 20X
    "650": 6,    # ChatGPT Pro 5X
    "268": 11,   # Codex 1000 额度
    "140": 10,   # Codex 500 额度
    "118": 1,    # ChatGPT Plus
    "70": 9,     # Codex 250 额度
}
# ¥145 是「美区官方参考价」，不参与


def migrate(html):
    for price in sorted(PRICE_PID, key=len, reverse=True):
        pid = PRICE_PID[price]
        # 只排除「已被本规则包裹」的上下文，普通标签后的文本照常替换
        guard = '(?<!data-pid="%d">)' % pid
        pat = re.compile(guard + r"(¥" + price + r")(?!\d)")
        repl = '<span class="dj-price" data-pid="%d">\\1</span>' % pid
        html = pat.sub(repl, html)
    return html


def main():
    con = sqlite3.connect(DB)
    cur = con.cursor()
    rows = cur.execute("SELECT id, slug, content_json FROM posts WHERE type='blog'").fetchall()
    changed_docs = 0
    for rowid, slug, raw in rows:
        data = json.loads(raw)
        before = json.dumps(data, ensure_ascii=False, sort_keys=True)
        for lang in ("zh-CN", "zh-TW"):
            data[lang] = migrate(data.get(lang) or "")
        after = json.dumps(data, ensure_ascii=False, sort_keys=True)
        n = data["zh-CN"].count('data-pid="')
        if after != before:
            out = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            cur.execute("UPDATE posts SET content_json=? WHERE id=?", (out, rowid))
            changed_docs += 1
        print("%-32s 已标记 %d 处" % (slug, n))
    con.commit()
    con.close()
    print("更新 %d 篇" % changed_docs)


if __name__ == "__main__":
    main()
