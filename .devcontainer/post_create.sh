#!/bin/bash

set -euo pipefail

[[ -n "${TRACE:-}" ]] && set -x

# Shims for non-interactive programs such as editors, full activation for interactive shells.
echo 'eval "$(mise activate bash --shims)"' >>~/.profile
echo 'eval "$(mise activate bash)"' >>~/.bashrc

mise trust .
mise install
mise exec -- bun install
# Hooks started by an editor only have the shims on PATH, and those fail outside this directory, where prek runs uv.
mise exec -- prek install --hook-command 'mise exec -- prek'

sudo apt-get update
sudo apt-get install -y xsel

mise use --global gh
mise exec -- gh extension install github/gh-actions-lock

# Optional per-user steps, not in version control. Keep them last, so that they can use and override everything above.
if [[ -f .devcontainer/post_create.local.sh ]]; then
  source .devcontainer/post_create.local.sh
fi

echo "Manual step left: run 'gh auth login'."
