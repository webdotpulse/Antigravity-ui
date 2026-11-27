# Live Rendered DOM & Multi-Viewport Verification Guide

Use this reference during `/ui live` or Phase 3 of `/ui audit` when a local dev server (e.g. `http://localhost:5173`) or staging URL is available.

## Verification Matrix

Test every target URL across four canonical viewports and both color schemes:

| Profile | Width x Height | Focus |
| :--- | :---: | :--- |
| Mobile | `375x812` | Horizontal overflow, Bootstrap `.table-responsive`, mobile navbar collapse, touch targets >= 24px (44px ideal) |
| Tablet | `768x1024` | `md:` / `col-md-*` grid inflection, sidebar collapse, card wrapping |
| Laptop | `1280x800` | Above-the-fold hierarchy, navigation wrapping, modal centering |
| Desktop | `1440x900` | Max-width container alignment, readable line lengths (45-75ch), whitespace balance |

## Chrome DevTools MCP Diagnostic Script

Run via `chrome-devtools-mcp`'s `evaluate_script` tool at each viewport (after `resize_page` and `emulate` for light/dark `colorScheme`). It walks ancestor elements to resolve effective opaque backgrounds for computed contrast sampling, detects `overflow: hidden` text clipping, and returns JSON directly consumable by `generate_ui_report.py --merge-live`:

```javascript
(theme = "light") => {
  const vw = document.documentElement.clientWidth;
  const sw = document.documentElement.scrollWidth;
  const overflowNodes = [];
  const clippedTextNodes = [];
  const smallTargets = [];
  const contrastSamples = [];

  const effectiveBg = (el) => {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const bg = getComputedStyle(cur).backgroundColor;
      if (bg && bg !== "transparent" && !/^rgba\([^,]+,[^,]+,[^,]+,\s*0(?:\.0+)?\)$/.test(bg)) {
        return bg;
      }
      cur = cur.parentElement;
    }
    return getComputedStyle(document.documentElement).backgroundColor || "rgb(255, 255, 255)";
  };

  for (const el of document.querySelectorAll("*")) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.right > vw + 1 && overflowNodes.length < 10) {
      overflowNodes.push({
        tag: el.tagName.toLowerCase(),
        cls: typeof el.className === "string" ? el.className.slice(0, 80) : "",
        right: Math.round(r.right),
        overflowPx: Math.round(r.right - vw),
      });
    }
    const cs = getComputedStyle(el);
    if (
      clippedTextNodes.length < 10 &&
      (cs.overflowX === "hidden" || cs.overflow === "hidden") &&
      el.scrollWidth > el.clientWidth + 2 &&
      el.childElementCount === 0 &&
      (el.textContent || "").trim().length > 0
    ) {
      clippedTextNodes.push({
        tag: el.tagName.toLowerCase(),
        text: (el.textContent || "").trim().slice(0, 50),
        clientWidth: Math.round(el.clientWidth),
        scrollWidth: Math.round(el.scrollWidth),
      });
    }
  }

  const brokenImages = [...document.querySelectorAll("img")]
    .filter((img) => img.complete && img.naturalWidth === 0)
    .map((img) => img.getAttribute("src") || "(no src)");

  for (const el of document.querySelectorAll("a[href], button, input:not([type=hidden]), select, [role=button]")) {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0 && (r.width < 24 || r.height < 24) && smallTargets.length < 15) {
      smallTargets.push({
        tag: el.tagName.toLowerCase(),
        text: (el.textContent || el.getAttribute("aria-label") || "").trim().slice(0, 40),
        w: Math.round(r.width),
        h: Math.round(r.height),
      });
    }
  }

  for (const el of document.querySelectorAll("h1, h2, h3, p, a, button, label, .badge, .alert, small")) {
    if (contrastSamples.length >= 25) break;
    const r = el.getBoundingClientRect();
    const txt = (el.textContent || "").trim();
    if (r.width <= 0 || r.height <= 0 || !txt) continue;
    const cs = getComputedStyle(el);
    const fontSize = parseFloat(cs.fontSize) || 16;
    const fontWeight = parseInt(cs.fontWeight, 10) || 400;
    contrastSamples.push({
      tag: el.tagName.toLowerCase(),
      text: txt.slice(0, 40),
      fg: cs.color,
      bg: effectiveBg(el),
      isLarge: fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700),
    });
  }

  return {
    url: location.href,
    viewport: `${vw}x${window.innerHeight}`,
    theme,
    viewportWidth: vw,
    scrollWidth: sw,
    hasHorizontalOverflow: sw > vw + 1,
    overflowNodes,
    clippedTextNodes,
    brokenImages,
    smallTargets,
    contrastSamples,
    styleSheetsCount: document.styleSheets.length,
    fontsLoaded: document.fonts ? document.fonts.size : 0,
    title: document.title,
  };
}
```

## Merging Live Findings into Score, SARIF & HTML Dashboard

Save the array of per-viewport/theme snapshot objects to `deliverables/live-findings.json` and merge them directly into `ui-findings.json`, `ui-report.sarif`, and `UI_AUDIT_REPORT.html`:

```bash
"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run generate_ui_report.py \
  --input deliverables/ui-findings.json \
  --merge-live deliverables/live-findings.json \
  --findings-out deliverables/ui-findings.json \
  --sarif-out deliverables/ui-report.sarif \
  --html-out deliverables/UI_AUDIT_REPORT.html \
  --json
```

For targeted ad-hoc WCAG 2.2 + APCA `Lc` checks (supports `#hex`, `rgba()`, `hsla()`, `oklch()`, `oklab()`, Tailwind, and Bootstrap tokens):

```bash
"$HOME/.gemini/config/plugins/antigravity-ui/scripts/agy-ui" run audit_a11y_contrast.py --fg "oklch(0.65 0.03 255)" --bg "rgb(255, 255, 255)" --json
```
