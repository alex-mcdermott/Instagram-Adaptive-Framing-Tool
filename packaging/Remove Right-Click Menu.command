#!/bin/bash
# Removes "Add White Frame" and "Add Black Frame" from Finder's Quick Actions menu.

cd "$(dirname "$0")" || exit 1
printf '\033]0;Remove Right-Click Menu - Instagram Adaptive Framing Tool\007'

if [ -x "./Add White Frame" ]; then
    "./Add White Frame" --uninstall-context-menu
elif [ -x "./Add Black Frame" ]; then
    "./Add Black Frame" --uninstall-context-menu
else
    rm -rf "$HOME/Library/Services/Add White Frame.workflow" \
           "$HOME/Library/Services/Add Black Frame.workflow"
    /System/Library/CoreServices/pbs -update 2>/dev/null || true
    echo 'Removed "Add White Frame" and "Add Black Frame" from Finder Quick Actions.'
    read -r -p "Press Return to close..."
fi
