#!/usr/bin/env bash
# make rollback VERSION=x.y.z: stop studio, restore the backup taken before the last release, start VERSION's images.
source "$(dirname "$0")/lib.sh"
VERSION="${1:?usage: rollback.sh x.y.z}"
docker image inspect "aimantra-api:$VERSION" >/dev/null 2>&1 || die "images for $VERSION are not on this machine (make images VERSION=$VERSION)"
backup="$(cat "$STATE/last-backup" 2>/dev/null || true)"
say "rolling studio back to $VERSION"
VERSION="$VERSION" studio stop api worker web renderer || true
VERSION="$VERSION" studio up -d --wait db
if [[ -n "$backup" && -s "$backup/db.dump" ]]; then
  CONFIRM=yes VERSION="$VERSION" "$ROOT/scripts/restore.sh" "$backup" studio
else
  echo "  no pre-release backup recorded: keeping the current database"
fi
VERSION="$VERSION" studio up -d --wait db api worker renderer web
echo "$VERSION" > "$STATE/current-version"
"$ROOT/scripts/smoke.sh" studio
say "studio is on $VERSION"
