#!/usr/bin/env bash
# Step 6: check the stack and write a proof file.
# This is the check block from the recording (Lab 04).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

cd "$CONTAINER_DIR"
mkdir -p "$EVIDENCE_DIR"
out="$EVIDENCE_DIR/bringup_evidence.txt"

# Load the database user and name from .env, and the token if it exists
set -a
# shellcheck disable=SC1091
source .env
set +a
[ -f "$EVIDENCE_DIR/.lab_env" ] && . "$EVIDENCE_DIR/.lab_env"

{
	echo "=== 1. CONTAINER STATE ==="
	docker compose ps

	echo
	echo "=== 2. WEB PAGE ==="
	curl -s -o /dev/null -w 'HTTP %{http_code} from %{url_effective}\n' "$SITE_URL/" ||
		echo "No reply from $SITE_URL. Is the stack running?"

	echo
	echo "=== 2b. WEB PAGE FILES (JavaScript and CSS) ==="
	asset="$(curl -s "$SITE_URL/web/login" | grep -oE '/static/web/assets/[^"]+\.js' | head -1)"
	if [ -n "$asset" ]; then
		curl -s -o /dev/null -w "$asset -> HTTP %{http_code}\n" "$SITE_URL$asset"
	else
		echo "The login page did not name any asset. Static files may be missing."
	fi

	echo
	echo "=== 3. AUTHENTICATED API CALL (/api/part/) ==="
	if [ -n "${TOKEN:-}" ]; then
		curl -s -H "Authorization: Token $TOKEN" "$SITE_URL/api/part/" |
			python3 -m json.tool 2>/dev/null | head -20 || echo "No JSON reply"
	else
		echo "No token yet. Run ./05-get-token.sh <username>"
	fi

	echo
	echo "=== 4. DATABASE PROOF (part_part count) ==="
	docker compose exec -T inventree-db \
		psql -U "$INVENTREE_DB_USER" -d "$INVENTREE_DB_NAME" -c 'SELECT count(*) FROM part_part;' ||
		echo "Database check failed. Is the stack running?"
} 2>&1 | tee "$out"

echo
echo "Proof written to $out"
