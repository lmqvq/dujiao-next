#!/usr/bin/env bash
# /opt/lldcard-deploy/upgrade.sh
# lldcard 卡网一键升级 / 回滚脚本
#
# 用法:
#   ./upgrade.sh check <tag>       只做预检+备份+拉镜像，不切换
#   ./upgrade.sh apply <tag>       完整升级（备份 → 拉镜像 → 改 compose → 切换 → 健康检查）
#   ./upgrade.sh rollback <备份目录>  回滚 compose 与数据库
#   ./upgrade.sh status            查看当前状态
#
# 例:
#   ./upgrade.sh apply v1.6.2
#   ./upgrade.sh rollback /opt/lldcardujie-next/backup/pre-v1.6.2-20261210T010203Z
set -euo pipefail

APP_DIR=/opt/lldcardujie-next
BK_ROOT=$APP_DIR/backup
CONTAINER=lldcardujie-next
# 镜像仓库优先级：环境变量 > /opt/lldcard-deploy/image-repo > 官方默认
if [ -z "${IMAGE_REPO:-}" ]; then
  if [ -s /opt/lldcard-deploy/image-repo ]; then
    IMAGE_REPO=$(tr -d '[:space:]' < /opt/lldcard-deploy/image-repo)
  else
    IMAGE_REPO=dujiaonext/dujiao-next
  fi
fi
HEALTH_TIMEOUT=120

c_ok()   { printf '\033[1;32m%s\033[0m\n' "$*"; }
c_info() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
c_err()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; }
die()    { c_err "ERROR: $*"; exit 1; }

need_root() { [ "$(id -u)" = "0" ] || die "需要 root 执行"; }

wait_healthy() {
  local i status
  for i in $(seq 1 $((HEALTH_TIMEOUT / 3))); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo missing)
    if [ "$status" = "healthy" ]; then c_ok "容器健康: healthy"; return 0; fi
    if [ "$status" = "missing" ]; then die "容器不存在"; fi
    sleep 3
  done
  c_err "超过 ${HEALTH_TIMEOUT}s 未变为 healthy（当前: $status）"
  return 1
}

cmd_status() {
  c_info "容器"
  docker ps --filter "name=$CONTAINER" --format '  {{.Names}} | {{.Image}} | {{.Status}} | {{.Ports}}'
  c_info "镜像版本"
  docker inspect "$CONTAINER" --format '  Image={{.Config.Image}}' 2>/dev/null || true
  docker exec "$CONTAINER" ./dujiao-next version 2>/dev/null | grep -i 'Version:' || true
  c_info "代码版本"
  git -C "$APP_DIR" describe --tags 2>/dev/null || echo '  (非 git 仓库)'
  c_info "健康接口"
  curl -s -o /dev/null -w '  /health = %{http_code}\n' http://127.0.0.1:8320/health || true
  c_info "最近备份"
  ls -1dt "$BK_ROOT"/pre-v* 2>/dev/null | head -3 | sed 's/^/  /' || echo '  (无)'
}

cmd_check() {
  local tag=${1:?用法: upgrade.sh check <tag>}
  need_root
  c_info "1/4 预检"
  [ -d "$APP_DIR" ] || die "缺少 $APP_DIR"
  [ -f "$APP_DIR/config.yml" ] || die "缺少 config.yml"
  local ic
  ic=$(sqlite3 "$APP_DIR/db/dujiao.db" 'pragma integrity_check;' | head -1)
  [ "$ic" = "ok" ] || die "SQLite 完整性检查失败: $ic"
  c_ok "  SQLite integrity_check = ok"
  local tables rows
  tables=$(sqlite3 "$APP_DIR/db/dujiao.db" "select count(*) from sqlite_master where type='table';")
  rows=$(sqlite3 "$APP_DIR/db/dujiao.db" 'select count(*) from orders;')
  c_ok "  表=$tables 订单=$rows"

  c_info "2/4 备份"
  local ts bk
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  bk=$BK_ROOT/pre-$tag-$ts
  mkdir -p "$bk"; chmod 700 "$bk"
  sqlite3 "$APP_DIR/db/dujiao.db" ".backup '$bk/dujiao.db'"
  cp -a "$APP_DIR/config.yml" "$APP_DIR/compose.yaml" "$APP_DIR/compose.override.yaml" "$bk/"
  [ -f "$APP_DIR/Caddyfile.lldcard" ] && cp -a "$APP_DIR/Caddyfile.lldcard" "$bk/" || true
  docker inspect "$CONTAINER" > "$bk/container-inspect.json" 2>/dev/null || true
  docker exec "$CONTAINER" ./dujiao-next version > "$bk/version-before.txt" 2>&1 || true
  echo "$bk" > /tmp/lldcard-last-backup
  c_ok "  $bk"

  c_info "3/4 备份校验"
  [ "$(sqlite3 "$bk/dujiao.db" 'pragma integrity_check;' | head -1)" = "ok" ] || die "备份库校验失败"
  [ "$(sqlite3 "$bk/dujiao.db" 'select count(*) from orders;')" = "$rows" ] || die "备份行数不一致"
  c_ok "  备份可用"

  c_info "4/4 拉取镜像 $IMAGE_REPO:$tag"
  docker pull "$IMAGE_REPO:$tag"
  docker inspect --format '  本地镜像 ID = {{.Id}}' "$IMAGE_REPO:$tag"
  c_ok "预检全部通过；执行 apply 前不会做任何切换"
}

cmd_apply() {
  local tag=${1:?用法: upgrade.sh apply <tag>}
  need_root
  cmd_check "$tag"
  local bk new_id
  bk=$(cat /tmp/lldcard-last-backup)
  new_id=$(docker inspect --format '{{.Id}}' "$IMAGE_REPO:$tag")

  c_info "切换 compose 到 $tag"
  # 只替换第一处 image:（app 服务），redis 那行不动；兼容从官方仓库切到自建仓库
  sed -i "0,/^\([[:space:]]*\)image: .*/s||\1image: ${IMAGE_REPO}:${tag}|" "$APP_DIR/compose.yaml"
  python3 - "$APP_DIR/compose.override.yaml" "$new_id" <<'PY'
import json, sys
path, new_id = sys.argv[1], sys.argv[2]
with open(path) as f:
    data = json.load(f)
data.setdefault("services", {}).setdefault("app", {})["image"] = new_id
data["services"]["app"]["pull_policy"] = "never"
with open(path, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
PY
grep -n 'image:' "$APP_DIR/compose.yaml" | sed 's/^/  /'
python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print('  override app.image =',d['services']['app']['image'])" "$APP_DIR/compose.override.yaml"

  c_info "重建容器"
  ( cd "$APP_DIR" && docker compose up -d app )

  c_info "等待健康检查"
  if ! wait_healthy; then
    c_err "升级失败，自动回滚..."
    cmd_rollback_internal "$bk" yes
    die "已回滚到升级前状态，请检查日志: docker logs --tail 100 $CONTAINER"
  fi

  c_info "冒烟验证"
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8320/health || true)
  c_ok "  /health = $code"
  local admin_path
  admin_path=$(awk '/^web:/{f=1} f&&/admin_path:/{gsub(/[" ]/,"");split($0,a,":");print a[2];exit}' "$APP_DIR/config.yml")
  code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8320${admin_path}/" || true)
  c_ok "  后台 ${admin_path}/ = $code"
  local orders
  orders=$(sqlite3 "$APP_DIR/db/dujiao.db" 'select count(*) from orders;')
  c_ok "  订单数 = $orders"
  c_info "升级完成"
  echo "  备份: $bk"
  echo "  回滚: $0 rollback $bk"
}

cmd_rollback_internal() {
  local bk=$1 with_db=${2:-no}
  [ -d "$bk" ] || die "备份目录不存在: $bk"
  cp -a "$bk/compose.yaml" "$APP_DIR/compose.yaml"
  cp -a "$bk/compose.override.yaml" "$APP_DIR/compose.override.yaml"
  if [ "$with_db" = "yes" ] && [ -f "$bk/dujiao.db" ]; then
    c_info "恢复数据库（会丢弃升级后产生的新数据）"
    ( cd "$APP_DIR" && docker compose stop app ) || true
    cp -a "$bk/dujiao.db" "$APP_DIR/db/dujiao.db"
    rm -f "$APP_DIR/db/dujiao.db-wal" "$APP_DIR/db/dujiao.db-shm"
    c_ok "  数据库已回滚"
  fi
  ( cd "$APP_DIR" && docker compose up -d app )
  wait_healthy || c_err "回滚后仍不健康，请人工介入"
}

cmd_rollback() {
  local bk=${1:?用法: upgrade.sh rollback <备份目录> [--with-db]}
  local with_db=no
  [ "${2:-}" = "--with-db" ] && with_db=yes
  need_root
  c_info "回滚 compose 到 $bk"
  [ "$with_db" = "yes" ] && c_err "注意：--with-db 会用备份覆盖数据库，升级后的数据会丢失"
  cmd_rollback_internal "$bk" "$with_db"
  cmd_status
}

case "${1:-}" in
  status)   cmd_status ;;
  check)    shift; cmd_check "$@" ;;
  apply)    shift; cmd_apply "$@" ;;
  rollback) shift; cmd_rollback "$@" ;;
  *) sed -n '2,20p' "$0"; exit 1 ;;
esac
