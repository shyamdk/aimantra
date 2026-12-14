#!/usr/bin/env bash
# make release VERSION=x.y.z (docs/04 §4): checks -> changelog + tag -> images -> backup -> migrate -> restart -> smoke.
# Any failure after the backup rolls studio back to the previous version automatically.
source "$(dirname "$0")/lib.sh"
VERSION="${1:?usage: release.sh x.y.z}"
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "VERSION must look like 0.1.0"
cd "$ROOT"

say "1/8 checks"
[[ -z "$(git status --porcelain)" ]] || die "working tree is not clean"
[[ "$(git branch --show-current)" == main ]] || die "releases are made from main"
git fetch -q origin main --tags
[[ "$(git rev-parse HEAD)" == "$(git rev-parse origin/main)" ]] || die "main is not in sync with origin/main (pull or push first)"
last="$(git tag -l 'v*' --sort=-v:refname | head -1)"
if [[ -n "$last" ]]; then
  newest="$(printf '%s\n%s\n' "${last#v}" "$VERSION" | sort -V | tail -1)"
  [[ "$newest" == "$VERSION" && "${last#v}" != "$VERSION" ]] || die "VERSION $VERSION must be greater than $last"
fi
if [[ "${SKIP_CI_CHECK:-}" == 1 ]]; then
  echo "  WARNING: CI check skipped (SKIP_CI_CHECK=1)"
else
  command -v gh >/dev/null || die "gh is needed to check CI (or SKIP_CI_CHECK=1)"
  ci="$(gh run list --commit "$(git rev-parse HEAD)" --workflow ci.yml --json conclusion,status -q '.[0] | "\(.status) \(.conclusion)"' 2>/dev/null || true)"
  [[ "$ci" == "completed success" ]] || die "CI for HEAD is not green (got: '${ci:-no run}')"
fi
grep -q '^## \[Unreleased\]' CHANGELOG.md || die "CHANGELOG.md has no [Unreleased] section"

say "2/8 changelog and tag v$VERSION"
today="$(date +%Y-%m-%d)"
awk -v v="$VERSION" -v d="$today" '
  /^## \[Unreleased\]/ && !done { print; print ""; print "## [" v "] - " d; done=1; next } { print }' CHANGELOG.md > CHANGELOG.tmp
mv CHANGELOG.tmp CHANGELOG.md
git commit -qam "chore(release): v$VERSION"
git tag -a "v$VERSION" -m "v$VERSION"

say "3/8 build images aimantra-*:$VERSION (linux/arm64)"
"$ROOT/scripts/images.sh" "$VERSION"

previous="$(studio_version)"
rollback() {
  echo
  if [[ -n "$previous" ]]; then
    say "release failed: rolling back to $previous"
    "$ROOT/scripts/rollback.sh" "$previous" || true
  else
    say "release failed on a first install: stopping studio"
    VERSION="$VERSION" studio down || true
  fi
  die "release v$VERSION failed (the tag stays; fix forward with a patch release)"
}

say "4/8 back up studio"
if [[ -n "$previous" ]] && studio_db_running; then
  "$ROOT/scripts/backup.sh" pre-release || die "backup failed: nothing changed in studio"
else
  echo "  first install: nothing to back up"
fi
trap rollback ERR

say "5/8 migrate studio"
load_env "$ROOT/.env.studio"
mkdir -p "$STUDIO_MEDIA_ROOT"
VERSION="$VERSION" studio up -d --wait db
VERSION="$VERSION" studio run --rm migrate

say "6/8 restart studio on $VERSION"
VERSION="$VERSION" studio up -d --wait --remove-orphans db api worker renderer web
echo "$VERSION" > "$STATE/current-version"

say "7/8 smoke test"
"$ROOT/scripts/smoke.sh" studio

trap - ERR
say "8/8 push the release commit and tag"
git push -q origin main "v$VERSION"
say "v$VERSION is live in studio: web http://127.0.0.1:3100  api http://127.0.0.1:8100"
