#!/bin/bash
# Adds "Add White Frame" and "Add Black Frame" to Finder's Quick Actions menu.

cd "$(dirname "$0")" || exit 1
printf '\033]0;Install Right-Click Menu - Instagram Adaptive Framing Tool\007'

# Clear quarantine on the apps in this folder so Finder and Capture One can open them.
for app in "Add White Frame.app" "Add Black Frame.app"; do
    if [ -d "$app" ]; then
        xattr -dr com.apple.quarantine "$app" 2>/dev/null || true
    fi
done

if [ -x "./Add White Frame.app/Contents/MacOS/Add White Frame" ]; then
    "./Add White Frame.app/Contents/MacOS/Add White Frame" --install-context-menu --no-pause
    echo 'Added "Add White Frame" and "Add Black Frame" to Finder Quick Actions!'
    echo "Right-click one or more photos in Finder > Quick Actions."
    read -r -p "Press Return to close..."
elif [ -x "./Add Black Frame.app/Contents/MacOS/Add Black Frame" ]; then
    "./Add Black Frame.app/Contents/MacOS/Add Black Frame" --install-context-menu --no-pause
    echo 'Added "Add White Frame" and "Add Black Frame" to Finder Quick Actions!'
    read -r -p "Press Return to close..."
else
    echo 'Could not find "Add White Frame.app" in this folder.'
    read -r -p "Press Return to close..."
    exit 1
fi
