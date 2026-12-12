#!/usr/bin/env bash
# Stop the stack.
#   ./90-stop-stack.sh          stop and keep the database
#   ./90-stop-stack.sh --wipe   stop and delete the database (asks first)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

cd "$CONTAINER_DIR"

if [ "${1:-}" = "--wipe" ]; then
	read -r -p "This deletes the InvenTree database and uploads. Type YES to continue: " answer
	if [ "$answer" != "YES" ]; then
		echo "Cancelled."
		exit 0
	fi
	# The data folder is set by INVENTREE_EXT_VOLUME in .env
	volume="$(grep -E '^INVENTREE_EXT_VOLUME=' .env | cut -d= -f2- | tr -d '"')"
	docker compose down
	if [ -n "$volume" ] && [ -d "$volume" ]; then
		echo "Deleting data folder $volume"
		rm -rf "$volume"
	fi
	echo "Stack stopped and data removed."
else
	docker compose down
	echo "Stack stopped. The data is kept."
fi
