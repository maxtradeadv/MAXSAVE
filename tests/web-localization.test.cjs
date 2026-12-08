const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const read = file => fs.readFileSync(path.join(__dirname, "..", file), "utf8");
const slots = text => [...text.matchAll(/\{(\d+)\}/g)].map(match => match[1]).sort();

function assertTranslations(dictionary, keys, count) {
  for (const key of new Set(keys)) {
    const row = dictionary[key];
    assert.equal(row?.length, count, key);
    const placeholders = slots(row[0]);
    for (const translation of row) {
      assert.ok(translation.trim(), key);
      assert.deepEqual(slots(translation), placeholders, key);
    }
  }
}

test("Coin supplies each selected language with the same inline content slots", () => {
  const html = read("pwa/index.html");
  const script = html.match(/src="\.\/(languages-[\w-]+\.js)"/)[1];
  const { messages, languages } = vm.runInNewContext(read("pwa/" + script) + "\n({messages, languages})");
  const keys = [...html.matchAll(/data-(?:inline-)?message(?:-aria-label|-alt)?="([^"]+)"/g)].map(match => match[1]);
  assertTranslations(messages, [...keys, "copied", "copyManual", "offlineError"], languages.length);
  assert.deepEqual(slots(messages.title[0]), ["0", "1"]);
  assert.deepEqual(slots(messages.fees[0]), ["0"]);
  assert.deepEqual(slots(messages.relayTailscale[0]), ["0", "1", "2", "3"]);
});

test("Wallet supplies translations for labels and transaction messages", () => {
  const folder = "maxsave/wallet_web/";
  const { translations, languageCodes } = vm.runInNewContext(
    read(folder + "languages.js") + "\n({translations, languageCodes})"
  );
  const html = read(folder + "index.html");
  const labels = [...html.matchAll(/data-en="([^"]+)"/g)].map(match =>
    match[1].replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&quot;", '"').replaceAll("&amp;", "&")
  );
  const script = read(folder + "wallet.js");
  const writtenMessages = [...script.matchAll(/\b(?:t|formatMessage)\(\s*"(?:[^"\\]|\\.)*"\s*,\s*("(?:[^"\\]|\\.)*")/g)]
    .map(match => JSON.parse(match[1]));
  // All non-Indonesian options share this numeric input format.
  const required = [...labels, ...writtenMessages].filter(key => !["0.00000001", ",", "."].includes(key));
  assertTranslations(translations, required, languageCodes.length);
});
