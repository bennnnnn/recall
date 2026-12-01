#!/usr/bin/env bash
# Prints the Fly app's name, read from fly.toml (`app = "..."`), the one place it is set.
# Every deploy script, the Deploy workflow and the runbooks take it from here (or from
# FLY_APP when set). Fails while fly.toml still holds the placeholder: production has
# no app name yet (docs/PRODUCTION.md §0, §4).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PLACEHOLDER_PREFIX="change-me-"

name="$(sed -n 's/^app = "\([^"]*\)".*/\1/p' "$ROOT/fly.toml" | head -n 1)"
if [[ -z "$name" ]]; then
  echo "fly.toml has no app = \"...\" line" >&2
  exit 1
fi
if [[ "$name" == "$PLACEHOLDER_PREFIX"* ]]; then
  echo "fly.toml's app name is still the placeholder '$name'. Create the Fly app" >&2
  echo "(fly apps create <name>), put its name in fly.toml's app = line, and point" >&2
  echo "EXPO_PUBLIC_API_URL at https://<name>.fly.dev (docs/PRODUCTION.md §4)." >&2
  exit 1
fi
echo "$name"
