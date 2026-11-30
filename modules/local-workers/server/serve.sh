#!/bin/sh
# Start the MCP server without a uv process staying alive: `uv run` holds a shared lock on the uv
# cache for as long as its child runs, so a long-lived server blocks `uv cache clean`/`prune`.
# stdout is the MCP channel, so uv's output goes to stderr.
set -eu
script="$(dirname "$0")/server.py"
uv sync --quiet --script "$script" >&2
exec "$(uv python find --script "$script")" "$script"
