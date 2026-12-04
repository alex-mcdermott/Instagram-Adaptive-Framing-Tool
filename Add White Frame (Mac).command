#!/bin/bash
# Runs the Instagram Adaptive Framing Tool (white border) from source.
# Double-click this file in Finder. The first run sets up a private Python
# environment in this folder.

cd "$(dirname "$0")" || exit 1
printf '\033]0;Instagram Adaptive Framing Tool - White\007'

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 is not installed."
    echo "Install it from https://www.python.org/downloads/macos/"
    echo "or download the ready-made app from the Releases page instead."
    read -r -p "Press Enter to close..."
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "First run: setting up, this takes a minute..."
    if ! python3 -m venv .venv || ! .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt; then
        echo
        echo "Setup failed. Check your internet connection and try again."
        rm -rf .venv
        read -r -p "Press Enter to close..."
        exit 1
    fi
fi

exec .venv/bin/python frame_white.py "$@"
