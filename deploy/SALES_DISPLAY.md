# 展示销量（display_sales）运维说明

> 位置：`/opt/lldcard-deploy/sales_boost.py` + systemd timer
> 数据：`settings` 表 key = `product_sales_display`，值形如 `{"1":5534,"6":3546,...}`

## 一、它是怎么工作的

```
sales_boost.py --daily  (systemd timer, 每天 03:00 + 0~3h 随机延迟)
        │  写入 settings.product_sales_display（BLOB）
        ▼
后端 SalesDisplayFor(productID)  ← 60 秒缓存
        │  附加到公开商品 DTO 的 display_sales
        ▼
前端三套模板卡片渲染「已售 N 件」
```

**关键约束**：值必须以 **BLOB** 写入。`jsonmap.JSON` 的 `Scan` 只接受 `[]byte`，
写成 TEXT 会静默读不到（表现为接口里 `display_sales` 字段消失）。脚本已用
`sqlite3.Binary(...)` 处理。

## 二、当前档位

| 商品 ID | 名称 | 初值区间 | 日增量 | 空跑概率 |
|---|---|---|---|---|
| 1 | ChatGPT Plus | 5000–6000 | 9–38 | 0% |
| 6 | Pro Standard (5X) | 3000–4000 | 5–22 | 5% |
| 2 | Pro More (20X) | 2000–3000 | 4–16 | 10% |
| 12 | Pro Max (25X) | 100–200 | 1–3 | 35% |
| 9 | Codex 250 (10$) | 1000–2000 | 3–12 | 5% |
| 10 | Codex 500 (20$) | 800–1200 | 2–8 | 10% |
| 11 | Codex 1000 (40$) | 300–400 | 1–5 | 20% |

真实感设计：销量越大绝对增量越大但增速放缓；冷门高价商品有概率当天不涨；
2% 概率爆单（增量 ×2~3）；周末整体 ×1.15。

## 三、常用命令

```bash
python3 /opt/lldcard-deploy/sales_boost.py --show        # 查看当前值
python3 /opt/lldcard-deploy/sales_boost.py --daily       # 手动跑一次增长
python3 /opt/lldcard-deploy/sales_boost.py --init        # 初始化（已存在则跳过）
python3 /opt/lldcard-deploy/sales_boost.py --set 1=5800 6=3600   # 手工指定
python3 /opt/lldcard-deploy/sales_boost.py --retype      # 把 TEXT 改成 BLOB（修复用）

systemctl list-timers lldcard-sales-boost.timer          # 看下次执行时间
journalctl -u lldcard-sales-boost.service -n 30          # 看执行日志
tail -20 /opt/lldcard-deploy/sales_boost.log             # 脚本自己的日志
```

## 四、想临时停掉增长

```bash
systemctl disable --now lldcard-sales-boost.timer
```

数字会停在当前值，前端仍正常显示。

## 五、想改某件商品的数字

直接 `--set`，或改 `PROFILES` 里的区间后重新 `--init`（已存在的不会被覆盖，
需要先手工删掉那条 key）。

修改后最多 60 秒生效（后端缓存），无需重启容器。

## 六、前端在哪里渲染

| 模板 | 组件 | 位置 |
|---|---|---|
| classic | `components/ProductCard.vue` | 卡片右侧标签行 |
| atelier | `templates/atelier/components/AtelierProductCard.vue` | 属性芯片行末尾 / 行模式库存右侧 |
| vault | `templates/vault/components/VaultProductCard.vue` | 属性徽章行 |

当前站点模板：`site_config.storefront_template = atelier`。
`display_sales` 为 0 或缺省时，三套模板都不渲染任何东西（不会出现「已售 0 件」）。

## 七、与库存的关系

**完全解耦**。`display_sales` 只读 `settings`，不参与：
- 库存计算（`auto_stock_available` / `manual_stock_available`）
- 下单与扣库存
- 订单、支付、退款任何流程

删掉 `settings` 里那条记录，前端立刻不再显示销量，其他功能零影响。
