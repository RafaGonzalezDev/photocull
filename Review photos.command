#!/bin/bash
# Reopen the review page for the latest run.
cd "$(dirname "$0")"
.venv/bin/python cull.py review latest
