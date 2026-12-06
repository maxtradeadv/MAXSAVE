import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import assert from "node:assert/strict";
import {test} from "node:test";
import {verifyStagingMlDsaSpend} from "./verify.mjs";

test("browser verifier accepts a Python ML-DSA-65 witness and rejects modified inputs", async () => {
  const fixture = JSON.parse(execFileSync(process.env.MAXSAVE_PYTHON || "python", ["-c", `
from hashlib import sha256
import json
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from maxsave.hashed_address import ML_DSA_65, encode_address
from maxsave.hashed_spend import signing_message
key = MLDSA65PrivateKey.generate()
public = key.public_key().public_bytes_raw()
genesis = sha256(b"browser interoperability staging").digest()
unsigned = b'["input",[["recipient",1]]]'
signature = key.sign(signing_message(genesis, ML_DSA_65, unsigned))
print(json.dumps(dict(address=encode_address(ML_DSA_65, public), public=public.hex(),
                      signature=signature.hex(), genesis=genesis.hex(), unsigned=unsigned.hex())))
`], {
    cwd: fileURLToPath(new URL("../", import.meta.url)),
    encoding: "utf8",
    env: {...process.env, PYTHONPATH: fileURLToPath(new URL("../../../", import.meta.url)),
      PYTHONDONTWRITEBYTECODE: "1"},
  }));

  const {address} = fixture;
  const [key, signature, genesis, unsigned] = ["public", "signature", "genesis", "unsigned"]
    .map(field => Uint8Array.from(Buffer.from(fixture[field], "hex")));
  const changed = bytes => {
    const copy = bytes.slice();
    copy[0] ^= 1;
    return copy;
  };

  assert.equal(await verifyStagingMlDsaSpend(address, key, signature, genesis, unsigned), true);
  assert.equal(await verifyStagingMlDsaSpend(address, changed(key), signature, genesis, unsigned), false);
  assert.equal(await verifyStagingMlDsaSpend(address, key, changed(signature), genesis, unsigned), false);
  assert.equal(await verifyStagingMlDsaSpend(address, key, signature, changed(genesis), unsigned), false);
  assert.equal(await verifyStagingMlDsaSpend(address, key, signature, genesis, changed(unsigned)), false);
  assert.equal(await verifyStagingMlDsaSpend(address.toUpperCase(), key, signature, genesis, unsigned), false);
});
