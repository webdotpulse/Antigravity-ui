#!/usr/bin/env node
"use strict";

const { spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const DELIVERABLE_PATTERNS = [
  ".sarif",
  "deliverables/",
  "deliverables\\",
  "ui-findings.json",
  "ui_audit_report",
  "ui.yaml",
  "ui.yml",
];

const META_TAG_RE = /<meta\b[^>]*>/gi;
const VIEWPORT_NAME_RE = /\bname\s*=\s*["']viewport["']/i;
const VIEWPORT_LOCK_VALUE_RE = /(?:user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0+)?\b)/i;

const SUSPICIOUS_CMD_RE = new RegExp(
  [
    "\\brm\\s+-[a-z]*r[a-z]*f[a-z]*\\s+(?:/|~|\\$HOME)(?:\\s|$)",
    "\\brm\\s+-[a-z]*f[a-z]*r[a-z]*\\s+(?:/|~|\\$HOME)(?:\\s|$)",
    "\\b(?:curl|wget)\\b[\\s\\S]*\\|\\s*(?:ba|z|da)?sh\\b",
    "\\bnpm\\s+(?:i|install)\\s+(?:[^\\n]*\\s)?(?:-g|--global)\\b",
    "\\bpip3?\\s+install\\b[^\\n]*--break-system-packages\\b",
  ].join("|"),
  "i"
);

function isDeliverableTarget(filePath) {
  if (!filePath) return false;
  const norm = String(filePath).replace(/\\/g, "/").toLowerCase();
  const base = path.posix.basename(norm);
  if (["ui.yaml", "ui.yml"].includes(base)) {
    return true;
  }
  return DELIVERABLE_PATTERNS.some((p) => norm.includes(p));
}

function hasViewportLock(toolArgs) {
  const candidate = String(toolArgs.Content || toolArgs.Replacement || "");
  if (!candidate) return false;
  const tags = candidate.match(META_TAG_RE);
  if (!tags) return false;
  return tags.some((tag) => VIEWPORT_NAME_RE.test(tag) && VIEWPORT_LOCK_VALUE_RE.test(tag));
}

function mightNeedCommandGuard(cmdLine) {
  if (!cmdLine) return false;
  return SUSPICIOUS_CMD_RE.test(String(cmdLine));
}

function stripWrappingQuotes(value) {
  return value.replace(/^["']|["']$/g, "");
}

function pythonCandidates() {
  const candidates = [];
  if (process.env.AGY_UI_PYTHON) {
    candidates.push({
      exe: stripWrappingQuotes(process.env.AGY_UI_PYTHON),
      args: [],
    });
  }
  candidates.push(
    { exe: "py", args: ["-3"] },
    { exe: "python3", args: [] },
    { exe: "python", args: [] }
  );
  return candidates;
}

function isStoreStubOutput(text) {
  return /Microsoft Store|WindowsApps|App execution alias|was not found/i.test(text);
}

function probe(candidate) {
  const script = "import sys; raise SystemExit(0 if (3, 11) <= sys.version_info[:2] <= (3, 14) else 1)";
  const result = spawnSync(candidate.exe, [...candidate.args, "-c", script], {
    encoding: "utf8",
  });
  const output = `${result.stdout || ""}\n${result.stderr || ""}`;
  return result.status === 0 && !isStoreStubOutput(output);
}

function readStdinIfPiped() {
  if (process.stdin.isTTY) {
    return "";
  }
  try {
    return fs.readFileSync(0, "utf8");
  } catch (_) {
    return "";
  }
}

function allowAndExit(hookEventName) {
  if (hookEventName === "PostToolUse") {
    process.stdout.write("{}\n");
  } else {
    process.stdout.write(JSON.stringify({ decision: "allow" }) + "\n");
  }
  process.exit(0);
}

function main() {
  const [, , hookScript, ...hookArgs] = process.argv;
  if (!hookScript) {
    process.exit(0);
  }

  const base = path.basename(hookScript);
  let rawStdin = "";

  if (hookArgs.length === 0) {
    rawStdin = readStdinIfPiped();
    if (rawStdin.trim()) {
      try {
        const event = JSON.parse(rawStdin);
        const hookEventName = event.hookEventName || "PreToolUse";
        const toolArgs = (event.toolCall && event.toolCall.args) || {};

        if (base === "validate-ui-deliverable.py") {
          const targetPath = toolArgs.Path || toolArgs.path || "";
          if (!isDeliverableTarget(targetPath) && !hasViewportLock(toolArgs)) {
            allowAndExit(hookEventName);
          }
        } else if (base === "guard-ui-command.py") {
          const cmdLine = toolArgs.CommandLine || toolArgs.command || "";
          if (!mightNeedCommandGuard(cmdLine)) {
            allowAndExit(hookEventName);
          }
        }
      } catch (_) {
        // Fall through to Python hook for full handling.
      }
    }
  }

  for (const candidate of pythonCandidates()) {
    if (!probe(candidate)) {
      continue;
    }
    const spawnOpts = rawStdin
      ? { input: rawStdin, stdio: ["pipe", "inherit", "inherit"] }
      : { stdio: "inherit" };
    const result = spawnSync(candidate.exe, [...candidate.args, hookScript, ...hookArgs], spawnOpts);
    if (result.error) {
      continue;
    }
    process.exit(result.status === null ? 1 : result.status);
  }

  allowAndExit("PreToolUse");
}

main();
