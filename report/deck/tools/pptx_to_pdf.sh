#!/bin/bash
# Export a .pptx to PDF with Microsoft PowerPoint (macOS), for checking how slides render.
# Usage: pptx_to_pdf.sh <input.pptx> <output.pdf> [work_dir]
#
# PowerPoint is sandboxed: a scripted "open" only works on files the user has granted it (the
# "Grant File Access" dialog). The deck is therefore copied over the same two files in one fixed folder
# (work_dir, default /private/tmp/pptx_to_pdf) on every run, so one grant of that folder covers all
# later runs. The input file is never modified.
set -euo pipefail

if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
  echo "usage: $0 <input.pptx> <output.pdf> [work_dir]" >&2
  exit 2
fi

in_path="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
out_dir="$(cd "$(dirname "$2")" && pwd)"
out_path="$out_dir/$(basename "$2")"
work="${3:-/private/tmp/pptx_to_pdf}"

if [ ! -f "$in_path" ]; then
  echo "not found: $in_path" >&2
  exit 1
fi
case "$work" in
  *\"*|*\\*) echo "work_dir must not contain quotes or backslashes: $work" >&2; exit 2 ;;
esac

mkdir -p "$work"

# One export at a time: there is one PowerPoint and one work folder. Wait up to 10 minutes for the lock.
lock="$work.lock"
for _ in $(seq 1 600); do
  if mkdir "$lock" 2>/dev/null; then break; fi
  # a lock older than 5 minutes was left by an interrupted run
  if [ -n "$(find "$lock" -maxdepth 0 -mmin +5 2>/dev/null)" ]; then rmdir "$lock" 2>/dev/null || true; fi
  sleep 1
done
if [ ! -d "$lock" ]; then echo "could not get the export lock: $lock" >&2; exit 1; fi
trap 'rmdir "$lock" 2>/dev/null || true' EXIT
# overwrite in place, so the files PowerPoint was granted keep their identity
cat "$in_path" > "$work/render.pptx"
: > "$work/render.pdf"

# The paths are written into the script as literals: PowerPoint rejects "POSIX file <variable>".
osascript <<APPLESCRIPT
with timeout of 180 seconds
  tell application "Microsoft PowerPoint"
    try
      repeat with p in (get presentations)
        if (name of p) is "render.pptx" then close p saving no
      end repeat
    end try
    open POSIX file "$work/render.pptx"
    delay 4
    -- by name, never "active presentation": another deck may be open and in front
    save presentation "render.pptx" in (POSIX file "$work/render.pdf") as save as PDF
    delay 2
    close presentation "render.pptx" saving no
  end tell
end timeout
APPLESCRIPT

# PowerPoint writes the file a moment after the call returns.
for _ in $(seq 1 30); do
  [ -s "$work/render.pdf" ] && break
  sleep 1
done

if [ ! -s "$work/render.pdf" ]; then
  echo "PowerPoint did not produce a PDF (is a dialog open in PowerPoint?)" >&2
  exit 1
fi
cp "$work/render.pdf" "$out_path"
echo "$out_path"
