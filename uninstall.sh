#!/usr/bin/env bash
# Antigravity UI uninstaller (Unix / macOS / Linux)
# Removes the installed Google Antigravity plugin bundle (~/.gemini/config/plugins/antigravity-ui).
set -euo pipefail

PLUGIN_DIR="${HOME}/.gemini/config/plugins/antigravity-ui"

main() {
    echo "-> Uninstalling Antigravity UI..."

    if [ ! -d "${PLUGIN_DIR}" ]; then
        echo "  Nothing to remove. Antigravity UI is not installed at ${PLUGIN_DIR}."
        return 0
    fi

    rm -rf -- "${PLUGIN_DIR}"
    echo "  Removed: ${PLUGIN_DIR}"
    echo "+ Antigravity UI uninstalled."
}

main "$@"
