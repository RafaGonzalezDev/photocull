#!/bin/bash
# PhotoCull for macOS: cull only the photos from a date onwards (or a date range).
cd "$(dirname "$0")"
echo "Culls the photos on the SD card from the day you type."
echo
read -r -p "First day (YYYY-MM-DD, Enter = 2026-03-30): " FROM
FROM=${FROM:-2026-03-30}
read -r -p "Last day (YYYY-MM-DD, Enter = up to the newest photo): " TO
ARGS=(--from "$FROM")
[ -n "$TO" ] && ARGS+=(--to "$TO")
bash "./Cull photos.command" "${ARGS[@]}"
