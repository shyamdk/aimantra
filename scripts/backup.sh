#!/usr/bin/env bash
# make backup: studio database (pg_dump -Fc) + media copy (intermediates excluded) into BACKUP_ROOT.
#   backup.sh [nightly|pre-release|manual]   pre-release = database + media manifest only (fast)
source "$(dirname "$0")/lib.sh"
KIND="${1:-manual}"
load_env "$ROOT/.env.studio"
studio_db_running || die "studio database is not running (make studio-up)"
dest="$BACKUP_ROOT/$(date +%Y%m%d-%H%M%S)-$KIND"
mkdir -p "$dest"
say "backing up studio to $dest"
studio exec -T db pg_dump -U aimantra -Fc aimantra_studio > "$dest/db.dump"
[[ -s "$dest/db.dump" ]] || die "database dump is empty"
mkdir -p "$STUDIO_MEDIA_ROOT"
(cd "$STUDIO_MEDIA_ROOT" && find . -type f -not -path './tmp/*' -not -path './smoke/*' -print0 \
  | xargs -0 shasum -a 256 2>/dev/null || true) > "$dest/media-manifest.txt"
if [[ "$KIND" != pre-release ]]; then
  rsync -a --exclude tmp/ --exclude smoke/ "$STUDIO_MEDIA_ROOT/" "$dest/media/"
fi
echo "version=$(studio_version) kind=$KIND created=$(date -u +%FT%TZ)" > "$dest/BACKUP_INFO"
echo "$dest" > "$STATE/last-backup"
# retention: 14 nightly, 5 pre-release (manual backups are never pruned)
prune() {
  local old
  old="$(find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -name "*-$1" | sort -r | tail -n +$(( $2 + 1 )))"
  [[ -z "$old" ]] || printf '%s\n' "$old" | while IFS= read -r d; do rm -rf "$d"; done
}
prune nightly 14
prune pre-release 5
say "backup done: $dest ($(du -sh "$dest" | cut -f1))"
