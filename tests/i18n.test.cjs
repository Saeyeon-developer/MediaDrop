const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");

const read = name => readFileSync(join(__dirname, "..", "static", name), "utf8");

function loadUI() {
  const document = { documentElement: {}, querySelectorAll: () => [] };
  const source = read("i18n.js") + "\n({ applyLanguage, errorText, t })";
  return runInNewContext(source, { document });
}

test("all interface labels have English and Korean text", () => {
  const ui = loadUI();
  const keys = [...read("index.html").matchAll(/data-i18n(?:-[\w-]+)?="(\w+)"/g)];
  assert.ok(keys.length > 0);
  for (const language of ["en", "ko"]) {
    ui.applyLanguage(language);
    for (const [, key] of keys) assert.ok(ui.t(key).trim(), key);
  }
});

test("queue text and errors follow language changes and fall back to English", () => {
  const ui = loadUI();
  const error = "저장 폴더를 찾을 수 없습니다.";
  ui.applyLanguage("ko");
  assert.equal(ui.t("queuedAt", 3), "대기 3번");
  assert.equal(ui.errorText(error), error);
  for (const language of ["en", undefined, "unsupported"]) {
    ui.applyLanguage(language);
    assert.equal(ui.t("queuedAt", 3), "Queued #3");
    assert.equal(ui.errorText(error), "The destination folder could not be found.");
    assert.equal(ui.errorText("external message"), "external message");
  }
});
