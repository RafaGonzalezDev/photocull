#!/bin/bash
# Redo the AI picks of the latest run with the current rules (no copying).
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.npm-global/bin:$PATH"
.venv/bin/python cull.py rejudge latest
