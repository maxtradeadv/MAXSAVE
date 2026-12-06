import {ml_dsa65} from "@noble/post-quantum/ml-dsa.js";
import {bech32m} from "@scure/base";

const encoder = new TextEncoder();
const addressDomain = encoder.encode("MAXSAVE-ADDRESS\0");
const spendDomain = encoder.encode("MAXSAVE-RESEARCH-HASHED-SPEND-v1\0");
const mlDsaVersion = 2;

function joinBytes(...parts) {
  const joined = new Uint8Array(parts.reduce((size, part) => size + part.length, 0));
  let cursor = 0;
  for (const part of parts) {
    joined.set(part, cursor);
    cursor += part.length;
  }
  return joined;
}

export async function verifyStagingMlDsaSpend(address, publicKey, signature, genesis, unsigned) {
  if (typeof address !== "string" || address.length !== 63 || address !== address.toLowerCase() ||
      !(publicKey instanceof Uint8Array) || publicKey.length !== 1952 ||
      !(signature instanceof Uint8Array) || signature.length !== 3309 ||
      !(genesis instanceof Uint8Array) || genesis.length !== 32 ||
      !(unsigned instanceof Uint8Array)) {
    return false;
  }

  const scheme = Uint8Array.of(mlDsaVersion);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256",
    joinBytes(addressDomain, scheme, publicKey)));
  const expected = bech32m.encode("msv", [mlDsaVersion, ...bech32m.toWords(digest)]);
  if (address !== expected) {
    return false;
  }
  try {
    return ml_dsa65.verify(signature, joinBytes(spendDomain, genesis, scheme, unsigned), publicKey);
  } catch {
    return false;
  }
}
