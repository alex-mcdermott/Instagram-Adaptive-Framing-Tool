#!/bin/bash
# Adds "Add White Frame" and "Add Black Frame" to Finder's Quick Actions menu.

cd "$(dirname "$0")" || exit 1
printf '\033]0;Install Right-Click Menu - Instagram Adaptive Framing Tool\007'

# Clear quarantine on the folder so Finder can launch both apps cleanly.
xattr -dr com.apple.quarantine . 2>/dev/null || true
chmod +x "Add White Frame" "Add Black Frame" 2>/dev/null || true

if [ -x "./Add White Frame" ]; then
    "./Add White Frame" --install-context-menu
elif [ -x "./Add Black Frame" ]; then
    "./Add Black Frame" --install-context-menu
else
    echo 'Could not find "Add White Frame" in this folder.'
    read -r -p "Press Return to close..."
    exit 1
fi
