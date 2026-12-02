# SEO / GEO 预渲染设施

这套东西让搜索引擎和 AI 爬虫看到**完整的 HTML**，而不只是 SPA 空壳。
它完全独立于 dujiao-next 代码，升级官方版本不受影响。

## 组件

| 文件 | 部署到 | 作用 |
|---|---|---|
| `seo/generate.py` | `/opt/lldcard-seo/generate.py` | 从站内公开 API 生成 30 个静态 HTML（首页/商品/分类/文章/静态页）+ robots.txt + llms.txt + sitemap.xml |
| `seo/indexnow_push.py` | `/opt/lldcard-seo/indexnow_push.py` | 每天比对 sitemap 变化，有更新才推 IndexNow（Bing/Yandex） |
| `Caddyfile.lldcard` | `/etc/caddy/sites/lldcard.cc.cd.caddy` | 按 UA 分流：爬虫读静态 HTML，用户走 SPA；敏感路径正则拦截 |

## 新机器还原步骤

```bash
# 1. 目录与脚本
mkdir -p /opt/lldcard-seo /var/www/lldcard-seo
install -m 755 deploy/seo/generate.py        /opt/lldcard-seo/generate.py
install -m 755 deploy/seo/indexnow_push.py   /opt/lldcard-seo/indexnow_push.py

# 2. 首次生成（依赖站内 API 已启动）
python3 /opt/lldcard-seo/generate.py
# 输出：built: {'index': 1, 'products': N, 'categories': N, 'posts': N}

# 3. Caddy 配置
cp deploy/Caddyfile.lldcard /etc/caddy/sites/lldcard.cc.cd.caddy
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload caddy

# 4. 定时任务
cat > /etc/cron.d/lldcard-seo <<'EOF'
*/30 * * * * root /usr/bin/python3 /opt/lldcard-seo/generate.py >> /var/log/lldcard-seo.log 2>&1
30 4 * * * root /usr/bin/python3 /opt/lldcard-seo/indexnow_push.py >> /var/log/lldcard-indexnow.log 2>&1
EOF
chmod 644 /etc/cron.d/lldcard-seo
```

## IndexNow Key

```
ae1cfed7985bac2004bfe80724c5f985
```

必须满足两个条件才能推送成功：

1. `https://lldcard.cc.cd/ae1cfed7985bac2004bfe80724c5f985.txt` 可访问，内容就是这串 key
2. Caddyfile 里有对应的 `handle /<key>.txt` 路由

换域名时需要重新生成 key（`openssl rand -hex 16`），并同步改 `indexnow_push.py` 里的常量。

## 验证

```bash
# 爬虫视角（应有完整 title/description/h1）
curl -s -A 'bingbot/2.0' https://lldcard.cc.cd/ | head -20

# 用户视角（仍是 472 字节 SPA）
curl -s -A 'Mozilla/5.0 Chrome/131' https://lldcard.cc.cd/ | wc -c

# 敏感路径必须 404
for p in /.env /public/.env //app/.env /token.json /config.yml; do
  printf '%-16s ' "$p"; curl -s -o /dev/null -w '%{http_code}\n' "https://lldcard.cc.cd$p"
done
```

## 已知坑

| 坑 | 说明 |
|---|---|
| 裸 `respond` 会失效 | Caddy 把 `respond` 排到 `reverse_proxy` 之后，敏感路径拦截必须用 `handle` 包裹并放在最前 |
| `try_files` 对目录不生效 | `{path}` 命中目录时 file_server 会 404，需要补 `{path}/index.html` 候选 |
| 静态页标题取不到 | 后端 `jsonmap.JSON.Scan` 只接受 `[]byte`，手动写库时 JSON 必须存 BLOB，存 TEXT 会读成 null |
| 导航入口不显示 | `nav_config.builtin.blog` 改完要**冷重启**（stop + start），restart 会读到旧快照 |
