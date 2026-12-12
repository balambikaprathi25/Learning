#!/usr/bin/env bash
# Step 4: create the administrator account.
#
# Interactive (as in the recording):
#   ./04-create-admin.sh
# Non-interactive:
#   ./04-create-admin.sh <username> <email> <password>
#
# Note: 'python manage.py createsuperuser' does not work in this image, because
# manage.py is not in the work folder. This script uses the full path instead.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

if [ ! -d "$CONTAINER_DIR" ]; then
	echo "ERROR: container folder not found: $CONTAINER_DIR" >&2
	echo "Run ./02-fetch-source.sh and ./03-start-stack.sh first." >&2
	exit 1
fi

cd "$CONTAINER_DIR"

if ! docker inspect --format '{{.State.Running}}' inventree-server 2>/dev/null | grep -q true; then
	echo "ERROR: the inventree-server container is not running. Run ./03-start-stack.sh first." >&2
	exit 1
fi

if [ "$#" -ge 3 ]; then
	username="$1"
	email="$2"
	password="$3"

	docker compose exec -T -e DJANGO_SUPERUSER_PASSWORD="$password" inventree-server \
		python src/backend/InvenTree/manage.py createsuperuser \
		--noinput --username "$username" --email "$email"
	echo
	echo "Admin user '$username' is ready."
else
	echo "Enter the admin user name, email and password when asked."
	echo "For a script without questions, run: $0 <username> <email> <password>"
	echo
	docker compose exec inventree-server invoke superuser
fi
