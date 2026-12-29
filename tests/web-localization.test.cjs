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

test("Coin download commands pin each community relay launcher", () => {
  const html = read("pwa/index.html");
  for (const file of ["macOS.command", "Linux.sh", "Windows.ps1"]) {
    const name = "MAXSAVE-relay-" + file;
    const hash = require("node:crypto").createHash("sha256").update(read("pwa/" + name)).digest("hex");
    assert.ok(html.includes('href="./' + name + '" download'));
    const code = html.split('id="start-' + file.split(".")[0] + '">')[1].split("</code>")[0];
    assert.ok(code.includes(hash) && code.includes(name));
  }
});

test("Coin links to the Mobile Kit, standard monitor and exchange sandbox", () => {
  const html = read("pwa/index.html");
  const kit = html.split('<section id="mobile-mining-kit">')[1].split("</section>")[0];
  assert.ok(html.includes('href="#mobile-mining-kit"'));
  assert.ok(kit.includes("research/mobile-miner/package-mesh.py"));
  assert.ok(kit.includes('data-copy="mobile-kit-package"'));
  assert.ok(kit.includes('data-platform="posix"'));
  assert.ok(kit.includes('data-platform="windows"'));
  assert.ok(kit.includes("research/mobile-miner/KIT.md"));
  assert.ok(html.includes('href="https://mobile.maxsave.workers.dev/monitor/"'));
  assert.ok(!html.includes("#wallet-local"));
  assert.ok(html.includes('href="https://exchange.maxsave.workers.dev/"'));
});
