#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lldcard SEO/GEO 预渲染生成器
从本站公开 API 拉数据，生成爬虫可读的静态 HTML（不依赖 JS）。

输出到 /var/www/lldcard-seo/：
  index.html, products/<slug>.html, categories/<slug>.html,
  posts/<slug>.html, robots.txt, llms.txt

由 cron 定时重建；Caddy 对爬虫 UA 分流到此目录。
"""
import json, os, re, sys, html, urllib.request, urllib.parse, datetime

API = os.environ.get("LLD_API", "http://127.0.0.1:8320/api/v1/public")
OUT = os.environ.get("LLD_OUT", "/var/www/lldcard-seo")
SITE = os.environ.get("LLD_SITE", "https://lldcard.cc.cd")
BRAND = "LLDCard"
TG = "https://t.me/LLDCard"
TG_SERVICE = "https://t.me/LLDCardN"

ZH = "zh-CN"


def fetch(path):
    url = API + path
    req = urllib.request.Request(url, headers={"User-Agent": "lldcard-seo-builder/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def loc(obj, default=""):
    """多语言对象取值，优先 zh-CN。"""
    if isinstance(obj, str):
        return obj
    if not isinstance(obj, dict):
        return default
    for k in (ZH, "zh-TW", "en-US"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    for v in obj.values():
        if isinstance(v, str) and v.strip():
            return v.strip()
    return default


def e(s):
    return html.escape(str(s or ""), quote=True)


def strip_tags(s):
    s = re.sub(r"<script[\s\S]*?</script>", " ", s or "", flags=re.I)
    s = re.sub(r"<style[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def safe_name(slug):
    """文件名：保留可读性，把路径分隔符替换掉。"""
    return (slug or "").replace("/", "-").strip() or "item"


def write(relpath, content):
    path = os.path.join(OUT, relpath)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def now_iso():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 页面骨架

CSS = """
:root{--ink:#1f2937;--sub:#5b6b85;--line:#e3e8ef;--brand:#0a84ff;--bg:#fff}
*{box-sizing:border-box}
body{margin:0;font:16px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;color:var(--ink);background:var(--bg)}
a{color:var(--brand);text-decoration:none}
a:hover{text-decoration:underline}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header.site{border-bottom:1px solid var(--line);background:#fafcff}
header.site .wrap{display:flex;align-items:center;justify-content:space-between;padding:14px 20px;gap:16px}
header.site .brand{font-weight:800;font-size:18px;color:var(--ink)}
header.site nav a{margin-left:18px;font-size:14px;color:var(--sub)}
main{padding:28px 0 48px}
h1{font-size:30px;line-height:1.3;margin:0 0 12px}
h2{font-size:21px;margin:34px 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h3{font-size:17px;margin:22px 0 8px}
p{margin:0 0 12px}
ul,ol{margin:0 0 16px;padding-left:22px}
li{margin:4px 0}
.lead{font-size:17px;color:var(--sub);margin-bottom:22px}
.card{border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:0 0 16px;background:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;margin:0 0 8px}
.grid a.item{display:block;border:1px solid var(--line);border-radius:14px;padding:16px;color:inherit}
.grid a.item:hover{border-color:var(--brand)}
.grid .t{font-weight:700;margin-bottom:6px}
.grid .p{color:#d9480f;font-weight:800}
.grid .m{font-size:13px;color:var(--sub)}
table{width:100%;border-collapse:collapse;margin:0 0 18px;font-size:15px}
th,td{border:1px solid var(--line);padding:9px 12px;text-align:left;vertical-align:top}
th{background:#f7f9fc;width:34%;font-weight:700}
.crumb{font-size:13px;color:var(--sub);margin-bottom:14px}
.price{font-size:26px;font-weight:800;color:#d9480f}
.tag{display:inline-block;padding:2px 9px;border-radius:999px;background:#eef4ff;color:#0a5bd0;font-size:12px;margin-right:6px}
.note{background:#f6f9ff;border:1px solid #d8e6fb;border-radius:12px;padding:14px 16px;margin:16px 0;font-size:14px;color:#33517d}
footer.site{border-top:1px solid var(--line);padding:26px 0;color:var(--sub);font-size:13px;background:#fafcff}
footer.site a{color:var(--sub)}
.faq dt{font-weight:700;margin-top:14px}
.faq dd{margin:4px 0 0;color:var(--sub)}
.content img{max-width:100%;height:auto;border-radius:10px}
"""


def price_text(v):
    """118.00 -> 118；118.50 -> 118.5"""
    try:
        s = ("%.2f" % float(v)).rstrip("0").rstrip(".")
        return s or "0"
    except Exception:
        return str(v)


def apply_live_prices(html, price_map):
    """把 <span class="dj-price" data-pid="N">¥xxx</span> 替换为商品当前价。
    静态页因此永远显示实时价格，即使没人跑过 sync_prices.py。"""
    if not html:
        return html

    def repl(m):
        pid = m.group(1)
        if pid in price_map:
            return '<span class="dj-price" data-pid="%s">¥%s</span>' % (pid, price_map[pid])
        return m.group(0)

    return re.sub(r'<span class="dj-price" data-pid="(\d+)">¥[\d.]+</span>', repl, html)


def page(title, desc, keywords, canonical, body, jsonld=None, extra_head="", og_image=""):
    og_block = ""
    if og_image:
        og_block = (
            '\n  <meta property="og:image" content="%s">'
            '\n  <meta name="twitter:image" content="%s">' % (e(og_image), e(og_image))
        )
    ld = ""
    for item in (jsonld or []):
        ld += '\n  <script type="application/ld+json">%s</script>' % json.dumps(item, ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{e(title)}</title>
  <meta name="description" content="{e(desc)}">
  <meta name="keywords" content="{e(keywords)}">
  <link rel="canonical" href="{e(canonical)}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{BRAND}">
  <meta property="og:title" content="{e(title)}">
  <meta property="og:description" content="{e(desc)}">
  <meta property="og:url" content="{e(canonical)}">{og_block}
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{e(title)}">
  <meta name="twitter:description" content="{e(desc)}">
  <meta name="robots" content="index,follow,max-image-preview:large">
  <link rel="icon" href="/uploads/common/2026/11/96c19b7c-855d-4e92-82e4-2d28b9c3177f.jpg">{extra_head}{ld}
  <style>{CSS}</style>
</head>
<body>
<header class="site"><div class="wrap">
  <a class="brand" href="/">{BRAND}</a>
  <nav>
    <a href="/products">全部商品</a>
    <a href="/blog">教程</a>
    <a href="/notice">服务说明</a>
    <a href="{TG}" rel="nofollow noopener">Telegram</a>
  </nav>
</div></header>
<main><div class="wrap">
{body}
</div></main>
<footer class="site"><div class="wrap">
  <p><strong>{BRAND}</strong> · 海外会员代充服务 · 官网 <a href="{SITE}">{SITE.replace('https://','')}</a> · Telegram <a href="{TG}" rel="nofollow noopener">@LLDCard</a> · 客服 <a href="{TG_SERVICE}" rel="nofollow noopener">@LLDCardN</a></p>
  <p>ChatGPT、OpenAI、Codex 及相关功能名称归其各自权利方所有；功能、额度、价格、地区资格与审核结果以官方实际页面为准。本站为第三方代充/代付服务，与官方无隶属关系。</p>
  <p>页面更新：{now_iso()}</p>
</div></footer>
</body>
</html>
"""


def org_ld():
    return [
        {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": BRAND,
            "alternateName": ["LLDCard 卡网", "LLDCard 代充"],
            "url": SITE,
            "logo": SITE + "/uploads/common/2026/11/96c19b7c-855d-4e92-82e4-2d28b9c3177f.jpg",
            "description": f"{BRAND} 提供 ChatGPT Plus、Codex、菲律宾区卡支付等海外会员代充服务，支持 USDT 等加密货币结算，自动发货。",
            "sameAs": [TG, TG_SERVICE],
        },
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": BRAND,
            "url": SITE,
            "inLanguage": "zh-CN",
            "potentialAction": {
                "@type": "SearchAction",
                "target": SITE + "/products?q={search_term_string}",
                "query-input": "required name=search_term_string",
            },
        },
    ]


def breadcrumb_ld(items):
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": SITE + u}
            for i, (n, u) in enumerate(items)
        ],
    }


GENERAL_FAQ = [
    ("LLDCard 是做什么的？",
     "LLDCard 是一家海外会员代充/代付服务商，主要提供 ChatGPT Plus、Codex 额度充值、ChatGPT 菲区卡支付等虚拟商品的代充与代付，下单后自动发放 CDK，由兑换站自动处理。"),
    ("支持哪些付款方式？",
     "目前通过加密货币收款网关结算，支持 USDT 等主流币种与多条链（如 BEP20、TRC20、Polygon、Solana 等），按站内实时汇率折算成 CNY 价格。具体可用币种以下单页面的支付方式列表为准。"),
    ("多久能到账？",
     "正常订单通常 5 分钟内自动处理完成。高峰期或需要人工核验的订单可能延迟，请保留订单号在查单页查询进度，不要重复下单。"),
    ("充值到账后在哪里确认？",
     "充值成功后会收到官方确认邮件，也可以在账号的「设置 → 账单」中查看和下载收据；Plus 状态可在账号设置页的套餐信息中核对。"),
    ("有售后保障吗？",
     "充值成功后提供 30 天订阅保障。因服务未交付、充值失败或实际规格与购买内容不符，请联系客服并提供订单号与必要截图。因账号违规、反复共享、IP 频繁切换等违规行为导致的封号不在质保范围内。"),
]


def faq_ld(pairs):
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in pairs
        ],
    }


def faq_html(pairs):
    out = ['<dl class="faq">']
    for q, a in pairs:
        out.append("<dt>%s</dt><dd>%s</dd>" % (e(q), e(a)))
    out.append("</dl>")
    return "\n".join(out)


def price_str(p):
    try:
        return "%.2f" % float(p)
    except Exception:
        return str(p)


# ---------------------------------------------------------------- 生成

def build():
    products = fetch("/products?page=1&page_size=200").get("data") or []
    categories = fetch("/categories").get("data") or []
    try:
        posts = fetch("/posts?page=1&page_size=200").get("data") or []
    except Exception:
        posts = []
    try:
        cfg = fetch("/config").get("data") or {}
    except Exception:
        cfg = {}

    site_name = (cfg.get("brand") or {}).get("site_name") or BRAND

    price_map = {str(p.get("id")): price_text(p.get("price_amount")) for p in products}
    built = {"index": 0, "products": 0, "categories": 0, "posts": 0}
    urls = []

    # --- 商品页
    prod_items = []
    for p in products:
        slug = p.get("slug") or ("p%d" % p.get("id", 0))
        title = loc(p.get("title")) or slug
        seo = p.get("seo_meta") or {}
        desc = loc(seo.get("description")) or loc(p.get("description")) or strip_tags(loc(p.get("content")))[:140]
        keywords = loc(seo.get("keywords")) or title
        content_html = loc(p.get("content")) or ""
        price = price_str(p.get("price_amount"))
        stock_status = p.get("stock_status") or ""
        avail = "https://schema.org/InStock" if stock_status == "in_stock" else "https://schema.org/PreOrder"
        cat = p.get("category") or {}
        cat_name = loc(cat.get("name")) or "全部商品"
        cat_slug = cat.get("slug") or ""
        imgs = p.get("images") or []
        img = imgs[0] if imgs else ""
        img_url = (SITE + img) if img.startswith("/") else img

        url = SITE + "/products/" + urllib.parse.quote(slug, safe="-_.~")
        uniq = []
        for x in [cat_name, slug.replace("-", " "), "代充", "加密货币支付", "自动发货"]:
            if x and x not in uniq:
                uniq.append(x)

        body = f"""
<div class="crumb"><a href="/">首页</a> › <a href="/products">全部商品</a> › {e(cat_name)}</div>
<h1>{e(title)}</h1>
<p class="lead">{e(clip(desc, 160))}</p>
<p><span class="price">¥{e(price)}</span> <span class="tag">{e(cat_name)}</span>
<span class="tag">{'有货' if stock_status == 'in_stock' else '预售'}</span>
<span class="tag">自动发货</span></p>

<h2>这个商品是什么</h2>
<div class="card content">{content_html}</div>

<h2>规格与价格</h2>
<table>
<tr><th>商品名称</th><td>{e(title)}</td></tr>
<tr><th>售价</th><td>¥{e(price)}（人民币标价，下单时按实时汇率折算成加密货币）</td></tr>
<tr><th>分类</th><td>{e(cat_name)}</td></tr>
<tr><th>交付方式</th><td>{'自动发货（支付成功后立即发放 CDK）' if p.get('fulfillment_type') == 'auto' else '人工交付'}</td></tr>
<tr><th>库存状态</th><td>{'有货' if stock_status == 'in_stock' else '预售/待补货'}</td></tr>
<tr><th>下单地址</th><td><a href="{e(url)}">{e(url)}</a></td></tr>
</table>

<h2>怎么购买</h2>
<ol>
<li>在本页确认商品说明与规格，点击下方下单入口。</li>
<li>选择支付方式，按页面显示的金额与币种完成付款（支持 USDT 等加密货币）。</li>
<li>支付成功后系统自动发放 CDK，按说明到兑换站提交充值信息。</li>
<li>回到账号设置核对订阅状态；未跳转可用订单号在查单页查询。</li>
</ol>

<h2>常见问题</h2>
{faq_html(GENERAL_FAQ)}

<h2>相关商品</h2>
<div class="grid">
""" + "".join(
            '<a class="item" href="/products/%s"><div class="t">%s</div><div class="p">¥%s</div><div class="m">%s</div></a>'
            % (e(urllib.parse.quote(prod_slug(p2), safe="-_.~")), e(loc(p2.get("title"))), e(price_str(p2.get("price_amount"))), e(loc((p2.get("category") or {}).get("name"))))
            for p2 in [x for x in products if x.get("id") != p.get("id")][:4]
        ) + "</div>"

        ld = [
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": title,
                "description": clip(desc, 300),
                "sku": str(p.get("id", "")),
                "url": url,
                "image": [img_url] if img_url else [],
                "brand": {"@type": "Brand", "name": BRAND},
                "category": cat_name,
                "offers": {
                    "@type": "Offer",
                    "url": url,
                    "price": price,
                    "priceCurrency": "CNY",
                    "availability": avail,
                    "seller": {"@type": "Organization", "name": BRAND, "url": SITE},
                },
            },
            breadcrumb_ld([("首页", "/"), ("全部商品", "/products"), (cat_name, "/categories/" + urllib.parse.quote(cat_slug, safe="-_.~")), (title, "/products/" + urllib.parse.quote(slug, safe="-_.~"))]),
            faq_ld(GENERAL_FAQ),
        ]

        write("products/%s.html" % safe_name(slug),
              page(f"{title} - ¥{price} | {BRAND} 代充", clip(desc, 150), "、".join(uniq), url, body, ld,
                   og_image=img_url))
        built["products"] += 1
        urls.append(("/products/" + urllib.parse.quote(slug, safe="-_.~"), now_iso(), "0.8"))

    # --- 分类页
    for c in categories:
        cslug = c.get("slug") or ("c%d" % c.get("id", 0))
        cname = loc(c.get("name")) or cslug
        members = [p for p in products if (p.get("category") or {}).get("id") == c.get("id")]
        url = SITE + "/categories/" + urllib.parse.quote(cslug, safe="-_.~")
        cards = "".join(
            '<a class="item" href="/products/%s"><div class="t">%s</div><div class="p">¥%s</div><div class="m">%s</div></a>'
            % (e(urllib.parse.quote(p.get("slug") or "", safe="-_.~")), e(loc(p.get("title"))), e(price_str(p.get("price_amount"))), e(clip(strip_tags(loc(p.get("description"))), 48)))
            for p in members
        )
        body = f"""
<div class="crumb"><a href="/">首页</a> › <a href="/products">全部商品</a> › {e(cname)}</div>
<h1>{e(cname)}</h1>
<p class="lead">{e(cname)} 分类下共 {len(members)} 个商品，全部支持加密货币支付与自动发货，下单后按说明完成兑换即可。</p>
<div class="grid">{cards or '<p>该分类暂无在售商品。</p>'}</div>
<h2>分类说明</h2>
<p>{BRAND} 的 {e(cname)} 分类提供海外会员代充/代付服务。价格以人民币标价，结算时按站内实时汇率折算成 USDT 等加密货币，具体可用币种以下单页面为准。</p>
<h2>常见问题</h2>
{faq_html(GENERAL_FAQ[:3])}
"""
        ld = [breadcrumb_ld([("首页", "/"), ("全部商品", "/products"), (cname, "/categories/" + urllib.parse.quote(cslug, safe="-_.~"))]), faq_ld(GENERAL_FAQ[:3])]
        write("categories/%s.html" % safe_name(cslug),
              page(f"{cname} - {len(members)} 个商品 | {BRAND}", f"{cname} 分类共 {len(members)} 个商品，支持加密货币支付、自动发货。{BRAND} 海外会员代充服务。", f"{cname},{BRAND},代充", url, body, ld))
        built["categories"] += 1
        urls.append(("/categories/" + urllib.parse.quote(cslug, safe="-_.~"), now_iso(), "0.7"))

    # --- 文章页
    for po in posts:
        pslug = po.get("slug") or ("post%d" % po.get("id", 0))
        ptitle = loc(po.get("title")) or pslug
        psum = loc(po.get("summary")) or strip_tags(loc(po.get("content")))[:120]
        pcontent = apply_live_prices(loc(po.get("content")) or "", price_map)
        ptype = po.get("type") or "post"
        url = SITE + "/%s/%s" % ("notice" if ptype == "notice" else "blog", urllib.parse.quote(pslug, safe="-_.~"))
        cover = po.get("thumbnail") or ""
        cover_url = (SITE + cover) if cover.startswith("/") else cover
        cover_html = ('<img src="%s" alt="%s" width="1200" height="630" '
                      'style="width:100%%;height:auto;border-radius:14px;margin:0 0 20px" loading="lazy">'
                      % (e(cover), e(ptitle))) if cover else ""
        body = f"""
<div class="crumb"><a href="/">首页</a> › {e('服务说明' if ptype == 'notice' else '教程')} › {e(ptitle)}</div>
<h1>{e(ptitle)}</h1>
<p class="lead">{e(clip(psum, 160))}</p>
{cover_html}
<div class="card content">{pcontent}</div>
<h2>常见问题</h2>
{faq_html(GENERAL_FAQ[:3])}
"""
        write("%s/%s.html" % ("notice" if ptype == "notice" else "blog", safe_name(pslug)),
              page(f"{ptitle} | {BRAND}", clip(psum, 150), f"{ptitle},{BRAND}", url, body,
                   [breadcrumb_ld([("首页", "/"), (ptitle, "/")]), faq_ld(GENERAL_FAQ[:3])],
                   og_image=cover_url))
        built["posts"] += 1
        urls.append(("/%s/%s" % ("notice" if ptype == "notice" else "blog", urllib.parse.quote(pslug, safe="-_.~")), now_iso(), "0.5"))

    # --- 静态页：关于 / 服务条款 / 隐私政策 / 博客列表 / 公告列表
    about = cfg.get("about") or {}
    legal = cfg.get("legal") or {}
    site_desc = loc((cfg.get("brand") or {}).get("site_description")) or ""
    intro = loc(about.get("introduction")) or site_desc or f"{BRAND} 提供 ChatGPT Plus、Codex 额度充值、ChatGPT 菲区卡支付等海外会员代充与代付服务。"

    pages = []

    # /about
    pages.append(("/about", "about.html", "关于我们", f"关于 {BRAND}", f"""
<div class="crumb"><a href="/">首页</a> › 关于我们</div>
<h1>关于 {BRAND}</h1>
<p class="lead">{e(intro)}</p>
<h2>我们做什么</h2>
<ul>
<li><strong>海外会员代充</strong>：ChatGPT Plus、Codex 额度等，充值到你本人的账号。</li>
<li><strong>区域支付代付</strong>：ChatGPT 菲区卡支付等，用当地支付渠道完成订阅。</li>
<li><strong>自动交付</strong>：支付成功后自动发放 CDK，由兑换站自动处理，正常 5 分钟内完成。</li>
</ul>
<h2>服务流程</h2>
<ol>
<li>在站内选择商品与规格，确认商品说明。</li>
<li>选择支付方式，按页面金额完成加密货币付款（支持 USDT 等，按实时汇率折算）。</li>
<li>支付成功后自动领取 CDK。</li>
<li>在兑换站提交账号与 CDK，完成充值。</li>
<li>在账号设置页确认订阅状态；异常可凭订单号联系客服。</li>
</ol>
<h2>价格与保障</h2>
<table>
<tr><th>标价货币</th><td>人民币（CNY）</td></tr>
<tr><th>结算方式</th><td>加密货币收款网关，多链多币种，按站内实时汇率折算</td></tr>
<tr><th>到账时间</th><td>正常订单 5 分钟内；高峰期或人工核验可能延迟</td></tr>
<tr><th>售后</th><td>充值成功后 30 天订阅保障</td></tr>
</table>
<h2>联系方式</h2>
<table>
<tr><th>Telegram 频道</th><td><a href="{TG}" rel="nofollow noopener">@LLDCard</a></td></tr>
<tr><th>Telegram 客服</th><td><a href="{TG_SERVICE}" rel="nofollow noopener">@LLDCardN</a></td></tr>
<tr><th>官网</th><td><a href="{SITE}">{SITE.replace('https://','')}</a></td></tr>
</table>
<h2>常见问题</h2>
{faq_html(GENERAL_FAQ[:4])}
"""))

    # /terms
    terms_txt = loc(legal.get("terms")) or ""
    pages.append(("/terms", "terms.html", "服务条款", f"{BRAND} 服务条款", f"""
<div class="crumb"><a href="/">首页</a> › 服务条款</div>
<h1>服务条款</h1>
<p class="lead">本页说明 {BRAND} 提供海外会员代充/代付服务的规则。下单即视为你已阅读并同意以下条款。</p>
<div class="card content">{terms_txt}</div>
<h2>1. 服务性质</h2>
<p>{BRAND} 是第三方代充/代付服务商，与 OpenAI、苹果、谷歌等官方平台无隶属关系。商品页面中的功能、额度、价格与地区资格均以官方实际页面为准。</p>
<h2>2. 下单与交付</h2>
<p>下单前请确认商品规格、账号状态与订阅平台。支付成功后系统自动发放 CDK，正常订单 5 分钟内完成；高峰期或需人工核验的订单可能延迟。请勿重复下单。</p>
<h2>3. 退款与售后</h2>
<p>充值成功后提供 30 天订阅保障。因服务未交付、充值失败或实际规格与购买内容不符，可联系客服处理。卡密或服务已成功交付且无可核实订单异常时，不支持退款或换货。因账号违规、反向工程、共享转售、IP 频繁切换等行为导致的封号不在质保范围。</p>
<h2>4. 用户责任</h2>
<p>你需保证提交的账号归你本人所有并可正常登录，不得利用本服务从事违法活动或规避平台风控。因你提供错误信息导致的失败，由你自行承担。</p>
<h2>5. 免责</h2>
<p>官方平台政策、地区资格与审核结果可能随时变化，由此导致的失败或延迟，{BRAND} 将协助处理但不承担超出订单金额的责任。</p>
<h2>联系方式</h2>
<p>Telegram 客服 <a href="{TG_SERVICE}" rel="nofollow noopener">@LLDCardN</a>。</p>
"""))

    # /privacy
    privacy_txt = loc(legal.get("privacy")) or ""
    pages.append(("/privacy", "privacy.html", "隐私政策", f"{BRAND} 隐私政策", f"""
<div class="crumb"><a href="/">首页</a> › 隐私政策</div>
<h1>隐私政策</h1>
<p class="lead">我们只收集完成代充所必需的信息，并尽量少地保留。</p>
<div class="card content">{privacy_txt}</div>
<h2>我们收集什么</h2>
<ul>
<li>下单信息：商品、规格、金额、订单号、支付状态。</li>
<li>履约信息：完成充值所需的账号标识或你主动提交的兑换信息。</li>
<li>技术信息：访问日志（IP、UA、时间）用于风控与故障排查。</li>
</ul>
<h2>我们不做什么</h2>
<ul>
<li>不要求你提供账号密码、验证码或支付密码。</li>
<li>不出售、不出租你的个人信息。</li>
<li>不将信息用于与履约无关的营销。</li>
</ul>
<h2>第三方</h2>
<p>支付由第三方加密货币收款网关处理，其数据处理遵循该服务商的隐私政策。充值由官方平台完成，受其服务条款约束。</p>
<h2>保留期限</h2>
<p>订单与履约记录在售后服务期内保留；访问日志按运维需要短期保留。</p>
<h2>联系方式</h2>
<p>如需查询、更正或删除你的信息，请联系 Telegram 客服 <a href="{TG_SERVICE}" rel="nofollow noopener">@LLDCardN</a>。</p>
"""))

    # /blog、/notice 列表
    for list_path, list_file, list_title, list_types in [
        ("/blog", "blog.html", "教程", ("blog", "post")),
        ("/notice", "notice.html", "服务说明与公告", ("notice",)),
    ]:
        members = [po for po in posts if (po.get("type") or "post") in list_types]
        items_html = "".join(
            '<div class="card"><h3 style="margin-top:0"><a href="/%s/%s">%s</a></h3><p>%s</p></div>'
            % ("notice" if (po.get("type") == "notice") else "blog",
               e(urllib.parse.quote(po.get("slug") or "", safe="-_.~")),
               e(loc(po.get("title"))),
               e(clip(loc(po.get("summary")) or strip_tags(loc(po.get("content"))), 160)))
            for po in members
        ) or "<p>暂无内容。</p>"
        pages.append((list_path, list_file, list_title, f"{list_title} - {BRAND}", f"""
<div class="crumb"><a href="/">首页</a> › {e(list_title)}</div>
<h1>{e(list_title)}</h1>
<p class="lead">{BRAND} 的使用教程、支付说明与服务公告，共 {len(members)} 篇。</p>
{items_html}
"""))

    for path, fname, label, title, body in pages:
        url = SITE + path
        desc = clip(strip_tags(body), 150)
        write(fname, page(f"{title} | {BRAND}", desc, f"{title},{BRAND},代充,海外会员", url, body,
                          [breadcrumb_ld([("首页", "/"), (label, path)])]))
        urls.append((path, now_iso(), "0.6"))

    # --- 首页
    urls.insert(0, ("/", now_iso(), "1.0"))
    urls.insert(1, ("/products", now_iso(), "0.9"))
    cards = "".join(
        '<a class="item" href="/products/%s"><div class="t">%s</div><div class="p">¥%s</div><div class="m">%s</div></a>'
        % (e(urllib.parse.quote(p.get("slug") or "", safe="-_.~")), e(loc(p.get("title"))), e(price_str(p.get("price_amount"))), e(loc((p.get("category") or {}).get("name"))))
        for p in products
    )
    cat_links = "".join(
        '<li><a href="/categories/%s">%s</a>（%d 个商品）</li>'
        % (e(urllib.parse.quote(c.get("slug") or "", safe="-_.~")), e(loc(c.get("name"))), len([p for p in products if (p.get("category") or {}).get("id") == c.get("id")]))
        for c in categories
    )
    home_body = f"""
<h1>{BRAND} · ChatGPT Plus / Codex 海外会员代充</h1>
<p class="lead">{BRAND} 提供 ChatGPT Plus、Codex 额度充值、ChatGPT 菲区卡支付等海外会员代充与代付服务。人民币标价，支持 USDT 等加密货币付款，支付成功后自动发放 CDK，正常订单通常 5 分钟内完成。</p>

<div class="note">
<strong>一句话了解我们：</strong>你下单 → 加密货币付款 → 自动拿到 CDK → 在兑换站提交账号完成充值 → 账号内确认订阅生效。全程无需代收密码，充值成功后提供 30 天订阅保障。
</div>

<h2>在售商品（{len(products)} 个）</h2>
<div class="grid">{cards}</div>

<h2>商品分类</h2>
<ul>{cat_links}</ul>

<h2>价格、支付与到账</h2>
<table>
<tr><th>标价货币</th><td>人民币（CNY）</td></tr>
<tr><th>结算方式</th><td>加密货币收款网关，支持 USDT 等币种与多条链，按站内实时汇率折算</td></tr>
<tr><th>到账时间</th><td>正常订单 5 分钟内自动处理，高峰期或需人工核验可能延迟</td></tr>
<tr><th>售后保障</th><td>充值成功后 30 天订阅保障，因未交付/失败/规格不符可联系客服处理</td></tr>
<tr><th>联系方式</th><td>Telegram <a href="{TG}" rel="nofollow noopener">@LLDCard</a> / 客服 <a href="{TG_SERVICE}" rel="nofollow noopener">@LLDCardN</a></td></tr>
</table>

<h2>下单前请确认</h2>
<ul>
<li>账号可以正常登录，提交的是你自己的 ChatGPT 账号。</li>
<li>菲区渠道可能受账号地区和当前订阅状态影响，部分账号需等现有订阅到期后才能续订。</li>
<li>若正在通过 Apple App Store、Google Play 或网页订阅，请先确认订阅管理平台，避免重复订阅或重复扣款。</li>
<li>本服务不承诺无限额度、突破平台限制、解除账号封禁或绕过官方风控。</li>
</ul>

<h2>常见问题</h2>
{faq_html(GENERAL_FAQ)}
"""
    home_ld = org_ld() + [
        {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": f"{BRAND} 在售商品",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "url": SITE + "/products/" + urllib.parse.quote(p.get("slug") or "", safe="-_.~"), "name": loc(p.get("title"))}
                for i, p in enumerate(products)
            ],
        },
        faq_ld(GENERAL_FAQ),
    ]
    home_og = SITE + "/uploads/common/2026/11/96c19b7c-855d-4e92-82e4-2d28b9c3177f.jpg"
    write("index.html", page(
        f"{BRAND} - ChatGPT Plus / Codex 海外会员代充 | USDT 支付 · 自动发货",
        f"{BRAND} 提供 ChatGPT Plus、Codex 额度充值、ChatGPT 菲区卡支付等海外会员代充服务。人民币标价，支持 USDT 等加密货币，支付后自动发放 CDK，正常 5 分钟内到账，充值成功提供 30 天订阅保障。",
        "ChatGPT Plus 代充,ChatGPT Plus 充值,Codex 额度充值,ChatGPT 菲区卡,海外会员代充,USDT 支付,自动发货,LLDCard",
        SITE + "/", home_body, home_ld, og_image=home_og))
    built["index"] = 1

    # --- products 列表页（同一份内容，路径 /products）
    write("products/index.html",
          page(f"全部商品 - {len(products)} 个在售 | {BRAND}",
               f"{BRAND} 全部在售商品列表，共 {len(products)} 个，涵盖 ChatGPT Plus、Codex 额度充值、菲区卡支付等，支持加密货币支付与自动发货。",
               "全部商品,ChatGPT Plus 代充,Codex 充值,LLDCard",
               SITE + "/products",
               f'<div class="crumb"><a href="/">首页</a> › 全部商品</div>\n<h1>全部商品</h1>\n<p class="lead">共 {len(products)} 个在售商品，点击查看详情、价格与下单说明。</p>\n<div class="grid">{cards}</div>\n<h2>常见问题</h2>\n{faq_html(GENERAL_FAQ[:3])}',
               [breadcrumb_ld([("首页", "/"), ("全部商品", "/products")]), faq_ld(GENERAL_FAQ[:3])]))

    # --- robots.txt（允许主流搜索与 AI 爬虫）
    robots = """# LLDCard robots.txt — 允许搜索引擎与 AI 爬虫抓取公开内容
User-agent: *
Allow: /
Disallow: /api/
Disallow: /admin/
Disallow: /me/
Disallow: /cart
Disallow: /checkout
Disallow: /pay
Disallow: /orders/
Disallow: /recharge-orders/
Disallow: /guest/
Disallow: /auth/

# 搜索引擎
User-agent: Googlebot
Allow: /
User-agent: Bingbot
Allow: /
User-agent: Baiduspider
Allow: /

# AI / 生成式引擎（GEO）
User-agent: GPTBot
Allow: /
User-agent: OAI-SearchBot
Allow: /
User-agent: ChatGPT-User
Allow: /
User-agent: ClaudeBot
Allow: /
User-agent: Claude-Web
Allow: /
User-agent: anthropic-ai
Allow: /
User-agent: PerplexityBot
Allow: /
User-agent: Perplexity-User
Allow: /
User-agent: Google-Extended
Allow: /
User-agent: Applebot-Extended
Allow: /
User-agent: CCBot
Allow: /
User-agent: Bytespider
Allow: /
User-agent: Amazonbot
Allow: /
User-agent: cohere-ai
Allow: /
User-agent: DeepSeek
Allow: /
User-agent: Kimi
Allow: /

Sitemap: %s/sitemap.xml
""" % SITE
    write("robots.txt", robots)

    # --- llms.txt（给 AI 的站点说明）
    prod_lines = "\n".join(
        "- [%s](%s/products/%s)：¥%s，%s"
        % (loc(p.get("title")), SITE, urllib.parse.quote(p.get("slug") or "", safe="-_.~"),
           price_str(p.get("price_amount")), loc((p.get("category") or {}).get("name")))
        for p in products
    )
    llms = f"""# {BRAND}

> {BRAND} 是一家海外会员代充/代付服务商，主营 ChatGPT Plus、Codex 额度充值、ChatGPT 菲区卡支付等虚拟商品。人民币标价，支持 USDT 等加密货币结算，支付成功后自动发放 CDK，正常订单 5 分钟内完成，充值成功提供 30 天订阅保障。

## 关键事实

- 服务类型：第三方代充/代付（与 OpenAI 及任何官方平台无隶属关系）
- 在售商品：{len(products)} 个
- 标价货币：CNY（人民币）
- 结算方式：加密货币收款网关（USDT 等，多链），按站内实时汇率折算
- 交付方式：支付成功后自动发放 CDK，由兑换站自动处理
- 到账时间：正常 5 分钟内；高峰期或人工核验可能延迟
- 售后：充值成功后 30 天订阅保障
- 联系方式：Telegram @LLDCard（频道）/ @LLDCardN（客服）
- 官网：{SITE}

## 商品

{prod_lines}

## 页面

- [首页]({SITE}/)：服务介绍、价格与常见问题
- [全部商品]({SITE}/products)：在售商品列表
- [服务说明]({SITE}/notice/LLDCard)：下单规则与售后政策
- [Sitemap]({SITE}/sitemap.xml)

## 说明

ChatGPT、OpenAI、Codex 及相关功能名称归其各自权利方所有。功能、额度、价格、地区资格与审核结果以官方实际页面为准。
"""
    write("llms.txt", llms)

    # --- sitemap（补充版，带 lastmod）
    items = "\n".join(
        "  <url><loc>%s%s</loc><lastmod>%s</lastmod><changefreq>daily</changefreq><priority>%s</priority></url>"
        % (SITE, u, d, pri) for u, d, pri in urls
    )
    write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n</urlset>\n' % items)

    print("built:", built, "urls:", len(urls))


def prod_slug(p):
    return p.get("slug") or ("p%d" % p.get("id", 0))


if __name__ == "__main__":
    try:
        build()
    except Exception as exc:
        print("FAILED:", exc, file=sys.stderr)
        sys.exit(1)
