#!/usr/bin/env bash
# Step 3: start the stack with docker compose.
# This matches the recording:
#   cp -n .env.example .env
#   sed -i 's|^INVENTREE_SITE_URL=.*|INVENTREE_SITE_URL="http://localhost"|' .env
#   docker compose up -d
#
#   ./03-start-stack.sh --check   prepare the files and validate the compose file,
#                                 but do not start the containers
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[ -d "$CONTAINER_DIR" ] || fail "Container folder not found: $CONTAINER_DIR
Run ./02-fetch-source.sh first."

cd "$CONTAINER_DIR"

# Port 80 and 443 must be free. The proxy publishes them.
for p in "$HTTP_PORT" "$HTTPS_PORT"; do
	if command -v ss >/dev/null 2>&1 && ss -ltn "sport = :$p" 2>/dev/null | grep -q LISTEN; then
		fail "Port $p is already in use. Stop the other service, or set INVENTREE_HTTP_PORT in config.env."
	fi
done

# The repo ships its own .env at this commit. .env.example is a fallback for
# other versions of the repo.
if [ -f .env ]; then
	say "Using the .env that comes with the repo"
elif [ -f .env.example ]; then
	say "Creating .env from .env.example"
	cp .env.example .env
else
	fail "No .env or .env.example in $CONTAINER_DIR"
fi

say "Setting INVENTREE_SITE_URL=$SITE_URL"
if grep -q '^INVENTREE_SITE_URL=' .env; then
	sed -i "s|^INVENTREE_SITE_URL=.*|INVENTREE_SITE_URL=\"$SITE_URL\"|" .env
else
	printf '\nINVENTREE_SITE_URL="%s"\n' "$SITE_URL" >>.env
fi

# The proxy publishes these ports on the host
for pair in "INVENTREE_HTTP_PORT:$HTTP_PORT" "INVENTREE_HTTPS_PORT:$HTTPS_PORT"; do
	key="${pair%%:*}"
	val="${pair##*:}"
	if grep -q "^$key=" .env; then
		sed -i "s|^$key=.*|$key=$val|" .env
	else
		printf '%s=%s\n' "$key" "$val" >>.env
	fi
done

grep -E '^(INVENTREE_SITE_URL|INVENTREE_DB_NAME|INVENTREE_DB_USER|INVENTREE_EXT_VOLUME|INVENTREE_HTTP_PORT|INVENTREE_HTTPS_PORT)=' .env

if [ "${1:-}" = "--check" ]; then
	say "Checking the compose file (nothing is started)"
	docker compose config --quiet
	say "The compose file is valid"
	docker compose config --services
	exit 0
fi

say "Starting the containers (first run pulls about 1 GB of images)"
docker compose up -d

# The web page loads its JavaScript and CSS from /static. The init script does
# not always fill that folder, and then the browser shows a blank page.
has_static() {
	docker compose exec -T inventree-proxy sh -c 'test -d /var/www/static/web/assets' >/dev/null 2>&1
}

say "Waiting for the proxy to become healthy (up to 10 minutes)"
deadline=$((SECONDS + 600))
while [ "$SECONDS" -lt "$deadline" ]; do
	status="$(docker inspect --format '{{.State.Health.Status}}' inventree-proxy 2>/dev/null || echo missing)"
	case "$status" in
					healthy)
			say "The stack is up"
			if has_static; then
				say "The static files are in place"
			else
				say "The static files are missing. Collecting them (about 20 seconds)"
				docker compose exec -T inventree-server \
					python src/backend/InvenTree/manage.py collectstatic --noinput | tail -2
				has_static || fail "collectstatic did not fill /var/www/static. Read the logs with ./91-logs.sh"
				say "The static files are in place"
			fi
			docker compose ps
			echo
			echo "Open $SITE_URL in the browser."
			exit 0
			;;
		unhealthy)
			docker compose ps
			fail "The proxy reported unhealthy. Read the logs with ./91-logs.sh"
			;;
	esac
	sleep 10
	printf '.'
done

docker compose ps
fail "The stack did not become healthy in time. Read the logs with ./91-logs.sh"
