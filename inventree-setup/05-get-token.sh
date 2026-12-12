#!/usr/bin/env bash
# Step 5: create an API token for a user.
#
# Note: the recording used this Django shell call:
#   t, _ = ApiToken.objects.get_or_create(user=u, name='lab-cli')
#   print(t.key)
# That prints only the token identifier, so the API answers "Invalid token.".
# In this InvenTree version (v2 tokens) the full token is the t.token property,
# and it is readable only once, right after creation.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

USERNAME="${1:-${INVENTREE_ADMIN_USER:-}}"
TOKEN_NAME="${2:-lab-cli}"

if [ -z "$USERNAME" ]; then
	echo "Usage: $0 <username> [token-name]" >&2
	echo "Example: $0 admin lab-cli" >&2
	exit 1
fi

if ! printf '%s' "$USERNAME" | grep -qE '^[A-Za-z0-9_.@+-]+$'; then
	echo "ERROR: the user name can only hold letters, digits and _ . @ + -" >&2
	exit 1
fi
if ! printf '%s' "$TOKEN_NAME" | grep -qE '^[A-Za-z0-9_.-]+$'; then
	echo "ERROR: the token name can only hold letters, digits and _ . -" >&2
	exit 1
fi

if [ ! -d "$CONTAINER_DIR" ]; then
	echo "ERROR: container folder not found: $CONTAINER_DIR" >&2
	echo "Run ./02-fetch-source.sh and ./03-start-stack.sh first." >&2
	exit 1
fi

cd "$CONTAINER_DIR"

echo "Creating a new token '$TOKEN_NAME' for user '$USERNAME'."
echo "An older token with the same name is deleted first."
echo "The new token is shown one time only."

TOKEN="$(docker compose exec -T inventree-server \
	python src/backend/InvenTree/manage.py shell -v 0 -c "
from django.contrib.auth import get_user_model
from users.models import ApiToken
u = get_user_model().objects.get(username='$USERNAME')
ApiToken.objects.filter(user=u, name='$TOKEN_NAME').delete()
t = ApiToken.objects.create(user=u, name='$TOKEN_NAME')
print(t.token)
" | grep -oE 'inv-2-[0-9a-f]+\.[0-9a-f]+(-[0-9]{8})?' | tail -1)"

if [ -z "$TOKEN" ]; then
	echo "ERROR: no token returned. Check that the user '$USERNAME' exists." >&2
	echo "Run ./04-create-admin.sh to create the user." >&2
	exit 1
fi

mkdir -p "$EVIDENCE_DIR"
printf 'export TOKEN="%s"\n' "$TOKEN" >"$EVIDENCE_DIR/.lab_env"
chmod 600 "$EVIDENCE_DIR/.lab_env"

echo
echo "Token: $TOKEN"
echo "Saved to $EVIDENCE_DIR/.lab_env"
echo "Test it with:"
echo "  source $EVIDENCE_DIR/.lab_env"
echo "  curl -s -H \"Authorization: Token \$TOKEN\" $SITE_URL/api/part/"
