#!/usr/bin/env bash
# Step 2: clone the InvenTree source and check out the recorded commit.
# This matches the recording: git clone ... inventree-src, git checkout 661af73
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

say() { printf '\n==> %s\n' "$*"; }

mkdir -p "$INVENTREE_HOME"

if [ -d "$SRC_DIR/.git" ]; then
	say "Source already exists in $SRC_DIR, fetching the latest commits"
	git -C "$SRC_DIR" fetch --all --tags --prune
else
	say "Cloning $REPO_URL into $SRC_DIR"
	say "This takes a few minutes and about 600 MB"
	git clone "$REPO_URL" "$SRC_DIR"
fi

say "Checking out commit $PINNED_COMMIT"
git -C "$SRC_DIR" checkout "$PINNED_COMMIT"

say "Source is ready"
git -C "$SRC_DIR" log -1 --format='  commit: %h  date: %ad  subject: %s' --date=short
echo "  folder: $SRC_DIR"
