#!/usr/bin/env bash
# Step 1: install the tools that the InvenTree stack needs.
# Needs sudo. Run this once on a new machine.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=config.env
source "$here/config.env"

say() { printf '\n==> %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

missing=0
for tool in git curl; do
	if have "$tool"; then
		say "$tool found: $($tool --version | head -1)"
	else
		say "$tool is missing"
		missing=1
	fi
done

if have docker; then
	say "docker found: $(docker --version)"
else
	say "docker is missing"
	missing=1
fi

if docker compose version >/dev/null 2>&1; then
	say "compose found: $(docker compose version)"
else
	say "docker compose (v2) is missing"
	missing=1
fi

if [ "$missing" -eq 0 ]; then
	say "All tools are present. Nothing to install."
	exit 0
fi

if ! have apt-get; then
	echo "This script can only install tools on Debian or Ubuntu (apt-get)."
	echo "Install git, curl, docker and the docker compose plugin by hand, then run this again."
	exit 1
fi

say "Installing git, curl, docker and the docker compose plugin (apt-get)"
sudo apt-get update
sudo apt-get install -y git curl ca-certificates docker.io docker-compose-v2

say "Starting the docker service"
sudo systemctl enable --now docker

# Let the current user run docker without sudo
if ! id -nG "$USER" | tr ' ' '\n' | grep -qx docker; then
	say "Adding $USER to the docker group"
	sudo usermod -aG docker "$USER"
	echo "Log out and log in again (or run 'newgrp docker') so the group applies."
fi

say "Done. Check with: docker run --rm hello-world"
