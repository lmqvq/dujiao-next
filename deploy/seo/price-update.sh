#!/usr/bin/env bash
# /opt/lldcard-seo/price-update.sh
# 改价后一键同步：博客正文 + 静态页 + 封面图 + IndexNow
#
# 用法：
#   /opt/lldcard-seo/price-update.sh            # 有变化才处理
#   /opt/lldcard-seo/price-update.sh --force    # 强制全量刷新
#   /opt/lldcard-seo/price-update.sh --dry-run  # 只看会改什么
set -euo pipefail

SEO_DIR=/opt/lldcard-seo
UPLOAD_DIR=/opt/lldcardujie-next/uploads/post/2026/12

c_info() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
c_ok()   { printf '\033[1;32m%s\033[0m\n' "$*"; }
c_err()  { printf '\033[1;31m%s\033[0m\n' "$*" >&2; }

ARGS=""
for a in "$@"; do
  case "$a" in
    --force|--dry-run) ARGS="$ARGS $a" ;;
    *) c_err "未知参数: $a"; exit 1 ;;
  esac
done

c_info "1/4 同步博客正文里的价格"
python3 "$SEO_DIR/sync_prices.py" $ARGS

if echo " $ARGS " | grep -q -- " --dry-run "; then
  c_ok "dry-run 结束，未做任何改动"
  exit 0
fi

c_info "2/4 重建静态页"
python3 "$SEO_DIR/generate.py"

c_info "3/4 重绘封面（图上有价格）"
python3 "$SEO_DIR/make_covers.py" | tail -2
cd "$UPLOAD_DIR"
for f in *.svg; do
  [ -f "$f" ] || continue
  rsvg-convert -w 1200 -h 630 -o "${f%%.svg}.png" "$f"
done
rm -f ./*.svg
c_ok "封面已更新：$(ls -1 *.png | wc -l) 张"

c_info "4/4 推送 IndexNow"
python3 "$SEO_DIR/indexnow_push.py"

c_info "完成"
echo "  博客正文、静态页、封面、IndexNow 均已同步"
