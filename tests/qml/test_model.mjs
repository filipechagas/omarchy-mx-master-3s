import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

function loadModel() {
  const modelPath = path.resolve(import.meta.dirname, "../../Model.js");
  const source = fs
    .readFileSync(modelPath, "utf8")
    .replace(/^\.pragma library\s*/m, "");
  const sandbox = {};
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return sandbox;
}

const Model = loadModel();

test("sanitizeText neutralizes markup-shaped input and control chars", () => {
  const raw = '<img src="https://example.invalid/tracker">\nMX\tMaster <b>3S</b>';
  const clean = Model.sanitizeText(raw, 80);
  assert.ok(!clean.includes("<"));
  assert.ok(!clean.includes(">"));
  assert.ok(!clean.includes("\n"));
  assert.ok(clean.includes("MX Master"));
});

test("deriveView builds connected view with battery, DPI, and tooltip", () => {
  const state = Model.emptyState();
  state.connected = true;
  state.status = "connected";
  state.device.name = "MX Master 3S";
  state.device.connection = "Logi Bolt";
  state.battery = { percent: 84, level: "good", status: "discharging" };
  state.dpi = { current: 2400, default: 1000, min: 200, max: 8000, step: 50 };
  state.hosts = { current: 0, count: 3, hosts: [] };

  const view = Model.deriveView(state, "running");
  assert.equal(view.connected, true);
  assert.equal(view.barPercentText, "84%");
  assert.equal(view.heroDetail, "2400 DPI");
  assert.match(view.heroMeta, /84%/);
  assert.match(view.heroMeta, /Logi Bolt/);
  assert.match(view.heroMeta, /Host 1/);
  assert.match(view.barTooltip, /2400 DPI/);
});

test("deriveView handles permission_denied state safely", () => {
  const state = Model.emptyState();
  state.status = "permission_denied";
  state.errorMessage = "<b>denied</b>";

  const view = Model.deriveView(state, "running");
  assert.equal(view.connected, false);
  assert.equal(view.permissionDenied, true);
  assert.equal(view.barPercentText, "");
  assert.equal(view.errorMessage, "denied");
});

test("summarizeButton formats default, click, and gesture counts", () => {
  assert.equal(Model.summarizeButton(null), "Hardware Default");
  assert.equal(
    Model.summarizeButton({
      click: { type: "hypr", value: "togglespecialworkspace" },
      gesturesEnabled: true,
      gestures: {
        up: { type: "hypr", value: "fullscreen 1" },
        down: { type: "none", value: "" },
        left: { type: "hypr", value: "workspace r+1" },
        right: { type: "hypr", value: "workspace r-1" },
      },
    }),
    "Toggle Scratchpad + 3 gestures",
  );
});
