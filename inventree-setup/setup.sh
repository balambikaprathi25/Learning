#!/usr/bin/env bash
# Run the whole setup in order: source, then stack. The admin user is interactive.
#   ./setup.sh            normal run
#   ./setup.sh --prereqs  also install docker and git first (needs sudo)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

step() { printf '\n\033[1m### %s\033[0m\n' "$*"; }

if [ "${1:-}" = "--prereqs" ]; then
	step "Step 1: prerequisites"
	"$here/01-prereqs.sh"
fi

step "Step 2: source code"
"$here/02-fetch-source.sh"

step "Step 3: start the stack"
"$here/03-start-stack.sh"

cat <<EOF

The stack is running. Next steps:

  1. Create the admin user:
       $here/04-create-admin.sh

  2. Get an API token for that user:
       $here/05-get-token.sh <username>

  3. Check the setup and write a proof file:
       $here/06-health-check.sh

  4. Open $SITE_URL in the browser.

Other scripts:
  $here/90-stop-stack.sh     stop the stack (add --wipe to delete the data)
  $here/91-logs.sh           follow the logs

Data folder: $INVENTREE_HOME/inventree-src/contrib/container/.env (INVENTREE_EXT_VOLUME)
EOF
