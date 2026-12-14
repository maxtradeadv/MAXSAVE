import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import assert from "node:assert/strict";
import {test} from "node:test";
import {validPackageShape} from "../../../relay/worker.mjs";
import {balance, nextLedger, selectPackages} from "../../mobile-miner/ledger.mjs";
import {onlineWalletPolicy as policy} from "./production-policy.mjs";

test("relay and mobile ledger agree with desktop v2 migration and payment", async () => {
  const fixture = JSON.parse(execFileSync(process.env.MAXSAVE_PYTHON || "python", ["-c", `
from base64 import b64encode
import json
import sys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey
from maxsave.hashed_address import ML_DSA_65, encode_address
from maxsave.ledger import Coin, encode_payload
from maxsave.versioned_spend import apply_v2, encode_unsigned
from maxsave.hashed_spend import signing_message

genesis = bytes.fromhex(sys.argv[1])
activation = int(sys.argv[2])
legacy = Ed25519PrivateKey.generate()
owner = legacy.public_key().public_bytes_raw().hex()
key = MLDSA65PrivateKey.generate()
public = key.public_key().public_bytes_raw()
migrated = encode_address(ML_DSA_65, public)
destination = encode_address(ML_DSA_65, MLDSA65PrivateKey.generate().public_key().public_bytes_raw())
reward_id = "ab" * 32 + ":reward"
coins = {reward_id: Coin(owner, 100, 4)}
outputs = [[migrated, 100]]
migration = [2, [reward_id, outputs, legacy.sign(signing_message(genesis, 1, encode_unsigned(reward_id, outputs))).hex()]]
apply_v2(coins, migration, activation, genesis)
source, = coins
outputs = [[destination, 60], [migrated, 40]]
signature = key.sign(signing_message(genesis, 2, encode_unsigned(source, outputs)))
witness = [b64encode(value).decode("ascii") for value in (public, signature)]
payment = [2, [source, outputs, witness]]
apply_v2(coins, payment, activation + 1, genesis)
print(json.dumps(dict(genesis=genesis.hex(), reward_id=reward_id, owner=owner, migrated=migrated,
                      destination=destination, transactions=[migration, payment],
                      payloads=[encode_payload(owner, 0, [tx]).decode("ascii") for tx in [migration,payment]],
                      coins={key: [coin.owner, str(coin.atoms), coin.unlock_height] for key, coin in coins.items()})))
`, policy.genesis, String(policy.activationHeight)], {
    cwd: fileURLToPath(new URL("../", import.meta.url)),
    encoding: "utf8",
    env: {...process.env, PYTHONPATH: fileURLToPath(new URL("../../../", import.meta.url)),
      PYTHONDONTWRITEBYTECODE: "1"},
  }));

  const encoder = new TextEncoder();
  const [migration, payment] = fixture.transactions;
  const activation = policy.activationHeight;
  const options = {allowVersion2: true};
  assert.equal(validPackageShape([migration]), false);
  assert.equal(validPackageShape([payment]), false);
  assert.equal(validPackageShape([migration, payment], options), true);
  const broken = structuredClone(payment);
  broken[1][2][1] = "";
  assert.equal(validPackageShape([broken], options), false);

  const chain = {id: fixture.genesis, elapsed: () => 0n};
  const parent = {
    height: activation - 1, timestamp: 1795647480n,
    state: {
      issued: 0n, pendingMiner: fixture.owner,
      coins: new Map([[fixture.reward_id, {owner: fixture.owner, atoms: 100n, unlock: 4}]]),
    },
  };
  const [migratePayload, payPayload] = fixture.payloads.map(value => encoder.encode(value));
  await assert.rejects(nextLedger(chain, parent, migratePayload, "02".repeat(32)), /inactive/);
  await assert.rejects(nextLedger(chain, {...parent, height: activation - 2}, migratePayload, "02".repeat(32), policy), /inactive/);
  await assert.rejects(nextLedger({...chain, id: "03".repeat(32)}, parent, migratePayload, "02".repeat(32), policy), /inactive/);
  const state = await nextLedger(chain, parent, migratePayload, "02".repeat(32), policy);
  assert.equal(balance({height: activation, state}, fixture.migrated, policy).total, 100n);

  const nextParent = {...parent, height: activation, state};
  const queued = await selectPackages(nextParent, [encoder.encode(JSON.stringify([payment]))], fixture.genesis,
    fixture.owner, policy);
  assert.deepEqual(queued, payPayload);
  const final = await nextLedger(chain, nextParent, queued, "04".repeat(32), policy);
  const coins = Object.fromEntries(Array.from(final.coins, ([id, coin]) =>
    [id, [coin.owner, coin.atoms.toString(), coin.unlock]]));
  assert.deepEqual(coins, fixture.coins);
  await assert.rejects(nextLedger(chain, {...nextParent, height: activation + 1, state: final}, queued, "05".repeat(32), policy),
    /spent/);
});

test("legacy ledger verifies with and without browser Ed25519 support", async t => {
  const {generateKeyPairSync,sign} = await import("node:crypto");
  const {privateKey,publicKey} = generateKeyPairSync("ed25519");
  const owner = publicKey.export({format:"der",type:"spki"}).subarray(-32).toString("hex");
  const input = "ab".repeat(32)+":reward";
  const outputs = [[owner,100]];
  const unsigned = JSON.stringify([input,outputs]);
  const message = Buffer.concat([Buffer.from("MSVLOCAL-SIGNED-SPEND-v1\0"),Buffer.from(policy.genesis,"hex"),Buffer.from(unsigned)]);
  const signature = sign(null,message,privateKey);
  const payload = sig => Buffer.from(JSON.stringify([owner,0,[[input,outputs,sig.toString("hex")]]]));
  const chain = {id:policy.genesis,elapsed:()=>0n};
  const parent = {height:10,timestamp:1795647480n,state:{issued:0n,pendingMiner:owner,
    coins:new Map([[input,{owner,atoms:100n,unlock:4}]])}};
  const next = sig => nextLedger(chain,parent,payload(sig),"02".repeat(32),policy);
  const expected = await next(signature);
  const importKey = crypto.subtle.importKey.bind(crypto.subtle);
  t.mock.method(crypto.subtle,"importKey",async (...args) => {
    if(args[2]?.name==="Ed25519")throw new DOMException("Unrecognized name","NotSupportedError");
    return importKey(...args);
  });
  assert.deepEqual(await next(signature),expected);
  const altered = Buffer.from(signature);
  altered[0]^=1;
  await assert.rejects(next(altered),/invalid signature/);
});

test("monitor verifies signed device rates without native Ed25519", async t => {
  const {readFile,writeFile,mkdtemp,rm}=await import("node:fs/promises");
  const {tmpdir}=await import("node:os");
  const {join}=await import("node:path");
  const {pathToFileURL}=await import("node:url");
  const {build}=await import("esbuild");
  const dir=await mkdtemp(join(tmpdir(),"monitor-"));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  const file=join(dir,"public-telemetry-mobile.mjs");
  await writeFile(file,await readFile(new URL("../../mobile-miner/public-telemetry-mobile.mjs",import.meta.url)));
  await build({entryPoints:[fileURLToPath(new URL("./production-policy.mjs",import.meta.url))],bundle:true,format:"esm",outfile:join(dir,"online-wallet-policy.mjs")});
  const {createIdentity,signReport,verifyReport}=await import(pathToFileURL(file));
  const envelope=await signReport(await createIdentity(),70201,1000,crypto,"Windows","ab".repeat(32));
  for(const error of [new TypeError("Unrecognized name"),new DOMException("Unsupported","NotSupportedError")]){
    const mock=t.mock.method(crypto.subtle,"importKey",async()=>{throw error});
    assert.equal(await verifyReport(envelope,1000),true);
    assert.equal(await verifyReport({...envelope,report:{...envelope.report,rate_milli_hs:70202}},1000),false);
    mock.mock.restore();
  }
});
