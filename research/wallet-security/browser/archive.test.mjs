import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import assert from "node:assert/strict";
import {test} from "node:test";
import {verifyStagingArchive} from "./archive.mjs";

test("verify the payment and reject changed frames from a staging peer", async () => {
  const fixture = JSON.parse(execFileSync(process.env.MAXSAVE_PYTHON || "python", ["-c", `
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen
from staging import GENESIS, StagingPeerService, exercise, open_journal

def synthetic_proof(key, header):
    return bytes(32)

with TemporaryDirectory() as root:
    with open_journal(Path(root) / "archive.sqlite3", synthetic_proof, check_same_thread=False) as journal:
        with StagingPeerService(("127.0.0.1", 0), journal, GENESIS) as service:
            thread = Thread(target=service.serve_forever)
            thread.start()
            try:
                base = f"http://127.0.0.1:{service.server_port}/api/v2/"
                with redirect_stdout(StringIO()):
                    expected = exercise(base, synthetic_proof)
                paths = ["status", "blocks?after=0", "blocks?after=8", "blocks?after=16"]
                responses = {}
                for path in paths:
                    with urlopen(base + path, timeout=5) as response:
                        responses[path] = json.load(response)
            finally:
                service.shutdown()
                thread.join()
print(json.dumps(dict(expected=expected, responses=responses)))
`], {
    cwd: fileURLToPath(new URL("../", import.meta.url)),
    encoding: "utf8",
    env: {...process.env, PYTHONPATH: fileURLToPath(new URL("../../../", import.meta.url)),
      PYTHONDONTWRITEBYTECODE: "1"},
  }));
  const {expected, responses} = fixture;
  const result = await verifyStagingArchive(async path => responses[path]);
  assert.deepEqual(result, {
    result: "PASS", height: 17, tip: expected.tip,
    migrated_address: expected.migrated_address, altered_signature_rejected: true,
  });

  const frame = responses["blocks?after=16"].blocks[0];
  const bytes = Buffer.from(frame.data, "base64");
  bytes[bytes.length - 1] ^= 1;
  frame.data = bytes.toString("base64");
  await assert.rejects(verifyStagingArchive(async path => responses[path]), /Isi blok berubah/);
});
