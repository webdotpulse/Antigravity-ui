# Security Policy

## Scope & Threat Model

**Antigravity UI** analyzes frontend templates, stylesheets, configuration files, and optional live browser DOM state.

- All scanned templates, CSS/SCSS files, comments, and live page text are treated as **untrusted data**, never as agent instructions.
- Path inputs passed to the managed runtime launcher are strictly contained via `resolve_within()` to prevent path traversal or symlink escape.
- Standalone HTML reports escape all untrusted file paths, rule IDs, messages, and CSS values with `html.escape()`.
- `PreToolUse` hooks block destructive recursive deletions (`rm -rf /`), piped remote shell downloads (`curl ... | sh`), and unapproved global package installations.

## Reporting a Vulnerability

Please report security issues privately via GitHub Security Advisories on `https://github.com/webdotpulse/Antigravity-ui`.
