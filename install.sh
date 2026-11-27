#!/usr/bin/env bash
set -euo pipefail

# Antigravity UI Installer (Google Antigravity Plugin)
# Wraps everything in main() to prevent partial execution on network failure.

main() {
    PLUGIN_DIR="${HOME}/.gemini/config/plugins/antigravity-ui"
    REPO_URL="https://github.com/webdotpulse/Antigravity-ui"
    # Pin to a specific release tag to prevent silent updates from main.
    # Enforced by tests/test_manifest_consistency.py to match plugin.json.
    # Override: AGY_UI_TAG=main bash install.sh
    REPO_TAG="${AGY_UI_TAG:-v1.0.0}"

    echo "============================================"
    echo "|   Antigravity UI - Installer             |"
    echo "|   Google Antigravity Native Plugin       |"
    echo "============================================"
    echo ""

    SCRIPT_SOURCE=""
    if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
        CANDIDATE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
        if [ -f "${CANDIDATE_ROOT}/plugin.json" ] && [ -d "${CANDIDATE_ROOT}/skills/ui" ] && [ -z "${AGY_UI_TAG:-}" ]; then
            SCRIPT_SOURCE="${CANDIDATE_ROOT}"
        fi
    fi

    TEMP_DIR=""
    cleanup() {
        if [ -n "${TEMP_DIR}" ] && [ -d "${TEMP_DIR}" ]; then
            rm -rf -- "${TEMP_DIR}"
        fi
    }
    trap cleanup EXIT

    if [ -n "${SCRIPT_SOURCE}" ]; then
        SOURCE_ROOT="${SCRIPT_SOURCE}"
        echo "-> Installing from local checkout: ${SOURCE_ROOT}"
    else
        command -v git >/dev/null 2>&1 || { echo "x Git is required for remote installation."; exit 1; }
        TEMP_DIR=$(mktemp -d)
        SOURCE_ROOT="${TEMP_DIR}/antigravity-ui"
        echo "-> Downloading Antigravity UI (${REPO_TAG})..."
        git clone --depth 1 --branch "${REPO_TAG}" "${REPO_URL}" "${SOURCE_ROOT}" 2>/dev/null
    fi

    mkdir -p "${PLUGIN_DIR}"

    echo "-> Installing plugin manifests, rules, skills, hooks, and subagents..."
    cp "${SOURCE_ROOT}/plugin.json" "${PLUGIN_DIR}/plugin.json"
    cp "${SOURCE_ROOT}/hooks.json" "${PLUGIN_DIR}/hooks.json"
    cp "${SOURCE_ROOT}/ui.yaml.example" "${PLUGIN_DIR}/ui.yaml.example" 2>/dev/null || true
    cp "${SOURCE_ROOT}/README.md" "${PLUGIN_DIR}/README.md" 2>/dev/null || true
    cp "${SOURCE_ROOT}/LICENSE" "${PLUGIN_DIR}/LICENSE" 2>/dev/null || true

    for subdir in assets rules skills agents scripts hooks; do
        if [ -d "${SOURCE_ROOT}/${subdir}" ]; then
            rm -rf "${PLUGIN_DIR:?}/${subdir}"
            mkdir -p "${PLUGIN_DIR}/${subdir}"
            cp -r "${SOURCE_ROOT}/${subdir}/"* "${PLUGIN_DIR}/${subdir}/"
        fi
    done

    chmod +x "${PLUGIN_DIR}/scripts/agy-ui"
    chmod +x "${PLUGIN_DIR}/scripts/"*.py 2>/dev/null || true
    chmod +x "${PLUGIN_DIR}/hooks/"*.py 2>/dev/null || true
    chmod +x "${PLUGIN_DIR}/hooks/"*.js 2>/dev/null || true

    echo "-> Verifying zero-dependency Python 3.11-3.14 runtime..."
    "${PLUGIN_DIR}/scripts/agy-ui" doctor

    echo ""
    echo "+ Antigravity UI installed successfully!"
    echo "  Plugin path: ${PLUGIN_DIR}"
    echo "  Manage in Antigravity: customization://antigravity-ui"
    echo ""
    echo "Usage in Google Antigravity:"
    echo "  /ui audit"
    echo "  /ui scan"
    echo "  /ui tailwind"
    echo "  /ui bootstrap"
    echo "  /ui live"
    echo ""
    echo "To uninstall: bash uninstall.sh (or manage at customization://antigravity-ui)"
}

main "$@"
