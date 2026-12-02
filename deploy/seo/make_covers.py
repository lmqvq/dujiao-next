# -*- coding: utf-8 -*-
"""为 9 篇博客生成统一风格的 SVG 封面，写入 uploads 并更新 posts.thumbnail。"""
import json, os, sqlite3, uuid

OUT_ROOT = "/opt/lldcardujie-next/uploads/post/2026/12"
URL_PREFIX = "/uploads/post/2026/12"
DB = "/opt/lldcardujie-next/db/dujiao.db"

FONT = "system-ui,-apple-system,'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC',sans-serif"

W, H = 1200, 630

def shell(theme, icon, line1, line2, kicker="LLDCard · 教程"):
    c1, c2, accent = theme
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/>
</linearGradient>
<linearGradient id="ac" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="{accent}" stop-opacity="0.95"/><stop offset="1" stop-color="{accent}" stop-opacity="0.55"/>
</linearGradient>
</defs>
<rect width="{W}" height="{H}" fill="url(#bg)"/>
<circle cx="1042" cy="132" r="236" fill="{accent}" opacity="0.10"/>
<circle cx="1112" cy="42" r="120" fill="#ffffff" opacity="0.05"/>
<circle cx="128" cy="588" r="150" fill="{accent}" opacity="0.07"/>
<rect x="0" y="0" width="{W}" height="6" fill="url(#ac)"/>
<text x="72" y="104" fill="#bfdbfe" font-size="25" font-family="{FONT}" letter-spacing="1.2">{kicker}</text>
<g transform="translate(760,150)">{icon}</g>
<text x="72" y="430" fill="#ffffff" font-size="62" font-weight="700" font-family="{FONT}">{line1}</text>
<text x="72" y="512" fill="#e2e8f0" font-size="52" font-weight="600" font-family="{FONT}">{line2}</text>
<rect x="72" y="556" width="86" height="4" rx="2" fill="{accent}"/>
<text x="72" y="598" fill="#94a3b8" font-size="24" font-family="{FONT}">lldcard.cc.cd · 更新于 2026-12</text>
</svg>'''


DEEP = ("#0f172a", "#1e3a8a", "#3b82f6")
CYAN = ("#0b1a2b", "#0e4f6b", "#22d3ee")
VIOLET = ("#150f2b", "#3b1d78", "#a78bfa")
GREEN = ("#071c17", "#0f5140", "#34d399")
AMBER = ("#1f1405", "#7c3a06", "#fbbf24")
ROSE = ("#1f0a12", "#7f1d3a", "#fb7185")
SLATE = ("#0b1220", "#26364f", "#60a5fa")

# --- 图标：纯几何，无外部依赖
IC_PH = '''<rect x="0" y="60" width="300" height="76" rx="14" fill="#2563eb"/>
<rect x="0" y="152" width="300" height="76" rx="14" fill="#dc2626"/>
<path d="M0 60 L150 190 L0 320 Z" fill="#ffffff" opacity="0.92"/>'''

IC_USDT = '''<circle cx="150" cy="176" r="118" fill="none" stroke="#34d399" stroke-width="14" opacity="0.85"/>
<text x="150" y="228" text-anchor="middle" fill="#34d399" font-size="150" font-weight="700" font-family="system-ui,sans-serif">₮</text>'''

IC_STEPS = '''<rect x="10" y="238" width="80" height="86" rx="12" fill="#60a5fa" opacity="0.55"/>
<rect x="110" y="170" width="80" height="154" rx="12" fill="#60a5fa" opacity="0.75"/>
<rect x="210" y="86" width="80" height="238" rx="12" fill="#bfdbfe"/>
<path d="M50 214 L150 146 L250 62" stroke="#e2e8f0" stroke-width="6" fill="none" stroke-dasharray="10 10" opacity="0.6"/>'''

IC_SHIELD = '''<path d="M150 40 L268 96 L268 196 C268 268 214 318 150 336 C86 318 32 268 32 196 L32 96 Z" fill="none" stroke="#34d399" stroke-width="14"/>
<path d="M96 186 L138 230 L212 142" stroke="#34d399" stroke-width="20" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'''

def ic_vs(price="118"):
    """价格由 API 实时注入；$20 是美区官方参考值，保持固定。"""
    return '''<rect x="4" y="96" width="126" height="200" rx="18" fill="#a78bfa" opacity="0.35"/>
<rect x="170" y="56" width="126" height="240" rx="18" fill="#a78bfa" opacity="0.85"/>
<text x="67" y="352" text-anchor="middle" fill="#c4b5fd" font-size="34" font-family="system-ui,sans-serif">$20</text>
<text x="233" y="352" text-anchor="middle" fill="#ede9fe" font-size="34" font-family="system-ui,sans-serif">¥%s</text>''' % price

IC_BATTERY = '''<rect x="10" y="122" width="248" height="112" rx="20" fill="none" stroke="#fbbf24" stroke-width="12"/>
<rect x="262" y="158" width="24" height="40" rx="8" fill="#fbbf24"/>
<rect x="30" y="142" width="66" height="72" rx="10" fill="#fbbf24" opacity="0.9"/>
<rect x="108" y="142" width="66" height="72" rx="10" fill="#fbbf24" opacity="0.45"/>
<text x="150" y="300" text-anchor="middle" fill="#fde68a" font-size="30" font-family="system-ui,sans-serif">LOW</text>'''

IC_CHAIN = '''<path d="M40 176 a58 58 0 0 1 58-58 h34 a58 58 0 0 1 0 116 h-18" fill="none" stroke="#fb7185" stroke-width="14" stroke-linecap="round"/>
<path d="M260 176 a58 58 0 0 0-58-58 h-30 a58 58 0 0 0 0 116 h18" fill="none" stroke="#fb7185" stroke-width="14" stroke-linecap="round" opacity="0.55"/>
<path d="M150 96 L150 46 M150 256 L150 306" stroke="#fda4af" stroke-width="8" stroke-linecap="round" stroke-dasharray="6 12"/>'''

IC_TWOBOX = '''<rect x="0" y="76" width="136" height="220" rx="20" fill="#60a5fa" opacity="0.35"/>
<rect x="164" y="76" width="136" height="220" rx="20" fill="#60a5fa" opacity="0.9"/>
<text x="68" y="336" text-anchor="middle" fill="#93c5fd" font-size="30" font-family="system-ui,sans-serif">FREE</text>
<text x="232" y="336" text-anchor="middle" fill="#dbeafe" font-size="30" font-family="system-ui,sans-serif">PLUS</text>'''

IC_PATHS = '''<circle cx="60" cy="120" r="34" fill="#38bdf8" opacity="0.9"/>
<circle cx="150" cy="120" r="34" fill="#38bdf8" opacity="0.55"/>
<circle cx="240" cy="120" r="34" fill="#38bdf8" opacity="0.3"/>
<path d="M60 168 L60 246 M150 168 L150 246 M240 168 L240 246" stroke="#7dd3fc" stroke-width="8" stroke-linecap="round"/>
<rect x="24" y="246" width="72" height="72" rx="16" fill="#e0f2fe" opacity="0.85"/>'''

POSTS = [
    ("feiquka-shi-shenme", DEEP, IC_PH, "菲区卡是什么？", "菲律宾区订阅原理"),
    ("usdt-buy-chatgpt-plus", GREEN, IC_USDT, "USDT 怎么买", "ChatGPT Plus 全流程"),
    ("chatgpt-plus-pro-duibi", VIOLET, IC_STEPS, "Plus / Pro 5X / 20X", "档位怎么选"),
    ("daichong-kaopu-ma", CYAN, IC_SHIELD, "ChatGPT Plus 代充", "靠谱吗？三个标准"),
    ("chatgpt-feiqu-meiqu-jiage", AMBER, ic_vs, "菲区 vs 美区", "价格差多少"),
    ("codex-edu-yongwan", AMBER, IC_BATTERY, "Codex 额度用完了", "四种处理方式"),
    ("usdt-zhuan-cuo-lian", ROSE, IC_CHAIN, "USDT 转错链", "能找回与找不回"),
    ("chatgpt-plus-vs-free", SLATE, IC_TWOBOX, "Plus 和免费版", "到底差在哪"),
    ("guonei-chongzhi-chatgpt-plus", DEEP, IC_PATHS, "国内怎么充值", "ChatGPT Plus"),
]


def fetch_price(slug="ChatGPT-Plus", default="118"):
    """从公开 API 取指定商品的当前价，失败则用默认值。"""
    try:
        import urllib.request
        url = "http://127.0.0.1:8320/api/v1/public/products?page=1&page_size=200"
        req = urllib.request.Request(url, headers={"User-Agent": "lldcard-covers/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
        for p in data.get("data") or []:
            if p.get("slug") == slug:
                return ("%.2f" % float(p["price_amount"])).rstrip("0").rstrip(".")
    except Exception as e:
        print("fetch_price failed:", e)
    return default


def main():
    os.makedirs(OUT_ROOT, exist_ok=True)
    plus_price = fetch_price()
    print("ChatGPT Plus 当前价: ¥%s" % plus_price)
    con = sqlite3.connect(DB)
    cur = con.cursor()
    done = 0
    for slug, theme, icon, l1, l2 in POSTS:
        icon_svg = icon(plus_price) if callable(icon) else icon
        svg = shell(theme, icon_svg, l1, l2)
        name = "%s.svg" % slug  # 固定命名：改价重跑会覆盖，thumbnail 无需变更
        path = os.path.join(OUT_ROOT, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        # DB 指向 PNG：SVG 只是源文件，随后由 rsvg-convert 转成 PNG 供页面与 og:image 使用
        url = "%s/%s.png" % (URL_PREFIX, slug)
        cur.execute("UPDATE posts SET thumbnail=? WHERE slug=?", (url, slug))
        print("%-32s %-42s %d bytes" % (slug, url, len(svg.encode())))
        done += 1
    con.commit()
    con.close()
    print("完成 %d 张，目录 %s" % (done, OUT_ROOT))


if __name__ == "__main__":
    main()
