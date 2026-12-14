#!/usr/bin/env bash
# make smoke ENV=dev|studio: health, web, and a 3-second test render checked with ffprobe.
source "$(dirname "$0")/lib.sh"
TARGET="${1:-dev}"
case "$TARGET" in
  dev) API=http://127.0.0.1:8000; WEB=http://127.0.0.1:3000 ;;
  studio) API=http://127.0.0.1:8100; WEB=http://127.0.0.1:3100 ;;
  *) die "usage: smoke.sh dev|studio" ;;
esac
fail=0
check() { if "$@"; then echo "  ok   $desc"; else echo "  FAIL $desc"; fail=1; fi; }
http_ok() { curl -fsS --max-time 10 -o /dev/null "$1"; }
ready_ok() { curl -fsS --max-time 10 "$API/health/ready" | grep -q '"status":"ok"'; }

say "smoke test: $TARGET"
desc="API live";           check http_ok "$API/health/live"
desc="API ready";          check ready_ok
desc="web home";           check http_ok "$WEB/"
desc="web health proxy";   check http_ok "$WEB/api/health"
# F2 adds: list channels; F4 adds: list topics

name="smoke/test-$(date +%Y%m%d-%H%M%S).mp4"
if [[ "$TARGET" == studio ]]; then
  load_env "$ROOT/.env.studio"
  render_test() { studio exec -T renderer node render.mjs Test "/media/$name" >/dev/null; }
  desc="render 3-s test video"; check render_test
  out="$STUDIO_MEDIA_ROOT/$name"
else
  use_node22
  out="$ROOT/var/media/$name"
  render_test() { (cd "$ROOT/apps/renderer" && node render.mjs Test "$out" >/dev/null); }
  desc="render 3-s test video"; check render_test
fi
probe_ok() {
  local d; d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out") || return 1
  awk -v d="$d" 'BEGIN { exit !(d > 2.8 && d < 3.2) }'
}
desc="test video is 3 s (ffprobe)"; check probe_ok
rm -f "$out"
[[ $fail == 0 ]] && say "smoke test passed" || die "smoke test failed"
