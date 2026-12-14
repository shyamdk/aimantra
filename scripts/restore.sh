#!/usr/bin/env bash
# make restore FILE=<backup dir or db.dump> [TARGET=scratch|studio]
#   scratch (default): restore into a throwaway database on the studio server, check the schema, drop it.
#   studio: replace the studio database (asks for confirmation unless CONFIRM=yes).
source "$(dirname "$0")/lib.sh"
SRC="${1:?usage: restore.sh <backup dir or db.dump> [scratch|studio]}"
TARGET="${2:-scratch}"
[[ -d "$SRC" ]] && SRC="$SRC/db.dump"
[[ -s "$SRC" ]] || die "no dump at $SRC"
load_env "$ROOT/.env.studio"
studio_db_running || die "studio database is not running (make studio-up)"

psql_admin() { studio exec -T db psql -v ON_ERROR_STOP=1 -U aimantra -d postgres -qc "$1"; }

if [[ "$TARGET" == scratch ]]; then
  db=aimantra_restore_check
  say "restoring $SRC into scratch database $db"
  psql_admin "DROP DATABASE IF EXISTS $db WITH (FORCE)"
  psql_admin "CREATE DATABASE $db"
  studio exec -T db pg_restore -U aimantra -d "$db" --no-owner --exit-on-error < "$SRC"
  say "checking the restored schema"
  studio run --rm -T -e DATABASE_URL="postgresql://aimantra:$POSTGRES_PASSWORD@db:5432/$db" migrate aimantra-migrate check
  psql_admin "DROP DATABASE $db WITH (FORCE)"
  say "restore test passed"
elif [[ "$TARGET" == studio ]]; then
  if [[ "${CONFIRM:-}" != yes ]]; then
    read -r -p "Replace the STUDIO database with $SRC? Type yes: " ans
    [[ "$ans" == yes ]] || die "cancelled"
  fi
  say "restoring studio database from $SRC"
  studio stop api worker web
  psql_admin "DROP DATABASE IF EXISTS aimantra_studio WITH (FORCE)"
  psql_admin "CREATE DATABASE aimantra_studio"
  studio exec -T db pg_restore -U aimantra -d aimantra_studio --no-owner --exit-on-error < "$SRC"
  say "studio database restored (media is not touched; copy it back from the backup's media/ folder if needed)"
else
  die "TARGET must be scratch or studio"
fi
