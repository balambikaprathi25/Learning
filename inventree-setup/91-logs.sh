#!/usr/bin/env bash
# Follow the logs. Give a service name to see one service:
#   ./91-logs.sh
#   ./91-logs.sh inventree-server
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

cd "$CONTAINER_DIR"

if [ "$#" -gt 0 ]; then
	exec docker compose logs -f --tail=200 "$@"
fi

exec docker compose logs -f --tail=100
