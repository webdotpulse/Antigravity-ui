---
name: ui-live
description: "Phase 3 hybrid live rendered DOM, multi-viewport (375px, 768px, 1280px, 1440px), computed-style, horizontal overflow, broken image, dark-mode parity, and visual screenshot verification using Chrome DevTools MCP or the browser subagent."
license: MIT
metadata:
  author: webdotpulse
  version: "1.0.0"
  category: ui
---

# Phase 3: Live Rendered UI & Viewport Verification (`ui-live`)

Pair static codebase audits with live browser inspection so runtime CSS cascade overrides, font failures, horizontal scrollbars, clipped text, and computed dark-mode contrast regressions are verified against the real rendered DOM and merged directly into scored reports.

## Workflow

1. **Resolve Target URL**:
   - Accept an explicit URL from the user (e.g. `http://localhost:5173`, staging URL), or check `ui.yaml` (`target.url`) and `detect_ui_stack.py` (`dev_server_hint`).
   - Run `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run detect_ui_stack.py . --json` if stack context is missing.
2. **Inspect Across Canonical Viewports & Themes**:
   - Load the target page with `chrome-devtools-mcp` (`new_page` / `navigate_page` / `resize_page` / `emulate` / `evaluate_script` / `take_screenshot`) or delegate interactive visual checks to the `browser` subagent.
   - Evaluate `375x812` (mobile), `768x1024` (tablet), `1280x800` (laptop), and `1440x900` (desktop) in both `light` and `dark` color schemes using the diagnostic script in `skills/ui/references/live-browser-verification.md`.
   - Capture:
     - Horizontal overflow (`document.documentElement.scrollWidth > clientWidth`) and exact offending elements
     - Clipped text nodes (`overflow: hidden` with `scrollWidth > clientWidth`)
     - Broken images (`naturalWidth === 0`), failed stylesheet/font network requests, and console errors
     - Small interactive touch targets (`< 24x24px` WCAG 2.2 minimum; `< 44x44px` mobile recommended)
     - Computed foreground/effective-background contrast samples in both light and dark themes
3. **Merge Live Findings into Scored Reports**:
   - Write the collected viewport/theme snapshot array to `deliverables/live-findings.json` and merge into static findings, SARIF, and HTML dashboard:
     ```bash
     "$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py \
       --input deliverables/ui-findings.json \
       --merge-live deliverables/live-findings.json \
       --findings-out deliverables/ui-findings.json \
       --sarif-out deliverables/ui-report.sarif \
       --html-out deliverables/UI_AUDIT_REPORT.html \
       --json
     ```
   - For spot checks, also validate computed pairs via:
     `"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_a11y_contrast.py --fg "<color>" --bg "<color>" --json`
4. **Write Live Verification Deliverable (`deliverables/live_ui_verification.md`)**:
   - Record viewport-by-viewport pass/fail status, confirmed visual/layout bugs, computed WCAG + APCA contrast measurements, and screenshot paths.
