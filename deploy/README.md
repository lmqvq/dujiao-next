# deploy/ —— lldcard 卡网部署产物

这个目录放的是**跑在生产服务器上的实际配置**，全部经过脱敏，可以直接进版本库。
含密钥的文件（`config.yml`、`.env`）不在这里，它们被 `.gitignore` 忽略，需要单独保管。

## 目录内容

| 文件 | 说明 |
|---|---|
| `compose.yaml` | 主 compose：应用 + Redis，应用绑 127.0.0.1:8320 |
| `compose.override.yaml` | 固定镜像 digest + `pull_policy: never`，防止 tag 漂移 |
| `Caddyfile.lldcard` | Caddy 站点配置，反代到 8320，屏蔽敏感路径 |
| `.env.example` | `.env` 模板（Redis 密码、初始管理员） |
| `upgrade.sh` | 服务器升级/回滚脚本，部署到 `/opt/lldcard-deploy/upgrade.sh` |

## 在一台新服务器上还原

```bash
# 1. 取代码
git clone --branch lldcard https://github.com/lmqvq/dujiao-next.git /opt/lldcardujie-next
cd /opt/lldcardujie-next

# 2. 铺配置
cp config.yml.example config.yml          # 然后手改：三个 secret、web.admin_path、redis 密码
cp deploy/.env.example .env               # 填 REDIS_PASSWORD（openssl rand -hex 32）

# 3. 三个必须生成的密钥（config.yml）
openssl rand -hex 32   # → app.secret_key
openssl rand -hex 32   # → jwt.secret
openssl rand -hex 32   # → user_jwt.secret

# 4. 起服务
docker compose up -d

# 5. 反向代理
cp deploy/Caddyfile.lldcard /etc/caddy/sites/lldcard.cc.cd.caddy
systemctl reload caddy

# 6. 部署升级脚本
install -m 755 deploy/upgrade.sh /opt/lldcard-deploy/upgrade.sh
```

## 不进版本库、必须单独保管的东西

| 文件/数据 | 位置 | 说明 |
|---|---|---|
| `config.yml` | `/opt/lldcardujie-next/` | 含 `app.secret_key`/`jwt.secret`/`user_jwt.secret`/Redis 密码 |
| `.env` | 同上 | 含 `REDIS_PASSWORD` |
| `db/dujiao.db` | 同上 | 全部业务数据（SQLite） |
| `uploads/` | 同上 | 商品图等上传文件 |
| `backup/` | 同上 | 每次升级前的自动快照 |

**换机 / 灾备只需要这四样**：`config.yml`、`.env`、`db/`、`uploads/`。

## 升级

```bash
/opt/lldcard-deploy/upgrade.sh status
/opt/lldcard-deploy/upgrade.sh check  v1.6.2   # 演练，不切换
/opt/lldcard-deploy/upgrade.sh apply  v1.6.2
/opt/lldcard-deploy/upgrade.sh rollback <备份目录> [--with-db]
```

脚本会自动处理 `compose.yaml` 的 tag 和 `compose.override.yaml` 的 digest 两处，
漏改任何一处镜像都不会变——这是历史上踩过的坑。

## 镜像来源

- **默认**：官方公开镜像 `dujiaonext/dujiao-next:<tag>`，零构建成本，多架构（amd64 + arm64）。
- **改了后端代码时**：打 tag `vX.Y.Z-lld.N`，`build-image.yml` 产出
  `ghcr.io/lmqvq/dujiao-next:vX.Y.Z-lld.N`（另有浮动 tag `lldcard-latest`），
  单架构 `linux/amd64`，实测可匿名 `docker pull`。把 `compose.yaml` 的仓库地址换过去即可。

首次构建记录：2026-12-03，tag `v1.6.1-lld.1`，耗时约 3 分钟，`completed / success`。

## 仓库侧必须确认的开关

> Settings → Actions → General → **Workflow permissions** → 选 **Read and write permissions** → Save

- `build-image` 已实测可用（GITHUB_TOKEN 推 GHCR 成功），不依赖这个开关。
- `sync-upstream` 需要它把上游提交 `git push` 回 `main`；若仓库是新建/fork 且沿用
  GitHub 默认的只读策略，第一次定时运行会在 push 步骤失败。


## 与上游的分支关系

```
main      ← 官方镜像，永不提交
lldcard   ← main + deploy/ + .github/workflows/{sync-upstream,build-image}.yml + release.yml 收窄触发
```

合并官方更新：`sync-upstream` 流水线自动开 PR，人工审查后合并。
