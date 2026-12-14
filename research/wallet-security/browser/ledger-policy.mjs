import {ed25519} from "@noble/curves/ed25519.js";
import {bech32m} from "@scure/base";
import {concat, sha, unhex} from "../../mobile-miner/header-chain.mjs";
import {verifyStagingMlDsaSpend} from "./verify.mjs";

const encoder = new TextEncoder();
const addressDomain = encoder.encode("MAXSAVE-ADDRESS\0");
const spendDomain = encoder.encode("MAXSAVE-RESEARCH-HASHED-SPEND-v1\0");
const isHex = (value, size) => typeof value === "string" && value.length === size * 2 && /^[0-9a-f]+$/.test(value);

function addressVersion(address) {
  if (typeof address !== "string" || address.length !== 63 || address !== address.toLowerCase()) return null;
  try {
    const {prefix, words} = bech32m.decode(address);
    const [version, ...digest] = words;
    if (prefix === "msv" && (version === 1 || version === 2) && bech32m.fromWords(digest).length === 32) {
      return version;
    }
  } catch {
    // Invalid checksum or padding.
  }
  return null;
}

function decodeBase64(value, size) {
  if (typeof value !== "string" || value.length !== 4 * Math.ceil(size / 3)) return null;
  try {
    const raw = atob(value);
    if (raw.length === size && btoa(raw) === value) return Uint8Array.from(raw, character => character.charCodeAt(0));
  } catch {
    // Invalid encoding.
  }
  return null;
}

async function verifyEd25519(key, signature, message) {
  let verifier;
  try {
    verifier = await crypto.subtle.importKey("raw", key, {name: "Ed25519"}, false, ["verify"]);
  } catch (error) {
    if (error?.name !== "NotSupportedError" &&
        !(error instanceof TypeError && /unrecognized name|not supported/i.test(error.message))) throw error;
    return ed25519.verify(signature, message, key, {zip215: false});
  }
  return crypto.subtle.verify({name: "Ed25519"}, verifier, signature, message);
}

export function createWalletUpgradePolicy(genesis, activationHeight) {
  if (!isHex(genesis, 32) || !Number.isSafeInteger(activationHeight) || activationHeight < 1) {
    throw new Error("invalid wallet upgrade parameters");
  }
  const anchor = unhex(genesis);
  return Object.freeze({
    genesis,
    activationHeight,
    validOwner: owner => isHex(owner, 32) || addressVersion(owner) !== null,
    verifyLegacy: verifyEd25519,
    async verify(owner, witness, unsigned) {
      if (isHex(owner, 32)) {
        return isHex(witness, 64) && verifyEd25519(unhex(owner), unhex(witness), concat(spendDomain, anchor, Uint8Array.of(1), unsigned));
      }
      const version = addressVersion(owner);
      if (version === null || !Array.isArray(witness) || witness.length !== 2) return false;
      const key = decodeBase64(witness[0], version === 1 ? 32 : 1952);
      const signature = decodeBase64(witness[1], version === 1 ? 64 : 3309);
      if (!key || !signature) return false;
      if (version === 2) return verifyStagingMlDsaSpend(owner, key, signature, anchor, unsigned);
      const digest = await sha(concat(addressDomain, Uint8Array.of(1), key));
      if (bech32m.encode("msv", [version, ...bech32m.toWords(digest)]) !== owner) return false;
      return verifyEd25519(key, signature, concat(spendDomain, anchor, Uint8Array.of(1), unsigned));
    },
  });
}
