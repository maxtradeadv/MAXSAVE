import {verifyStagingMlDsaSpend} from "./verify.mjs";

const GENESIS = "1e1f17dac80d7c0ffd5bbb6ebc34d8880e224a7a8609e31317e552365a283017";
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8", {fatal: true});

const hex = bytes => Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
const fromHex = value => Uint8Array.from(value.match(/../g), byte => Number.parseInt(byte, 16));
const sha = async bytes => new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));

function requireCheck(condition, message) {
  if (!condition) throw new Error(message);
}

function fromBase64(value, maxLength) {
  requireCheck(typeof value === "string" && value.length <= maxLength, "Ukuran data tidak valid.");
  const raw = atob(value);
  requireCheck(btoa(raw) === value, "Data Base64 tidak kanonis.");
  return Uint8Array.from(raw, character => character.charCodeAt(0));
}

async function parseFrame(row, cursor, parent) {
  requireCheck(row.seq === cursor + 1 && row.parent === parent, "Urutan blok staging tidak cocok.");
  const frame = fromBase64(row.data, 87600);
  requireCheck(frame.length >= 120 && frame.length <= 65656, "Ukuran frame staging tidak valid.");
  const header = frame.subarray(0, 120);
  const payload = frame.subarray(120);
  requireCheck(decoder.decode(header.subarray(0, 8)) === "MSVPOW02", "Header blok tidak dikenal.");
  requireCheck(hex(header.subarray(8, 40)) === parent, "Hash induk blok tidak cocok.");
  requireCheck(hex(await sha(payload)) === hex(header.subarray(40, 72)), "Isi blok berubah.");
  requireCheck(hex(await sha(await sha(header))) === row.id, "Hash blok tidak cocok.");
  const [miner, tier, transactions] = JSON.parse(decoder.decode(payload));
  requireCheck(/^[a-f0-9]{64}$/.test(miner) && tier === 0 && Array.isArray(transactions), "Payload blok tidak valid.");
  return transactions;
}

function unpackV2(transactions) {
  requireCheck(transactions.length === 1, "Blok uji harus punya satu transaksi.");
  const item = transactions[0];
  requireCheck(Array.isArray(item) && item.length === 2 && item[0] === 2, "Transaksi bukan format uji versi 2.");
  const fields = item[1];
  requireCheck(Array.isArray(fields) && fields.length === 3, "Bentuk transaksi tidak valid.");
  const [input, outputs, witness] = fields;
  requireCheck(typeof input === "string" && Array.isArray(outputs) && outputs.length > 0 &&
    outputs.every(output => Array.isArray(output) && output.length === 2 && typeof output[0] === "string" &&
      Number.isSafeInteger(output[1]) && output[1] > 0), "Input atau output transaksi tidak valid.");
  return [input, outputs, witness];
}

async function outputID(input, outputs) {
  // Genesis is binary; construct the preimage without UTF-8 encoding it.
  const domain = encoder.encode("MAXSAVE-RESEARCH-TX-v2\0");
  const unsigned = encoder.encode(JSON.stringify([input, outputs]));
  const message = new Uint8Array(domain.length + 32 + unsigned.length);
  message.set(domain);
  message.set(fromHex(GENESIS), domain.length);
  message.set(unsigned, domain.length + 32);
  return hex(await sha(await sha(message))) + ":0";
}

export async function verifyStagingArchive(getJSON) {
  const status = await getJSON("status");
  requireCheck(status.genesis === GENESIS && status.database_ok === true, "Peer memakai genesis yang berbeda.");
  requireCheck(status.local_height === 17 && status.journal_sequence === 17, "Jalankan uji peer sampai blok 17 dahulu.");

  let cursor = 0;
  let parent = GENESIS;
  let migration;
  let payment;
  while (cursor < 17) {
    const {blocks} = await getJSON("blocks?after=" + cursor);
    requireCheck(Array.isArray(blocks) && blocks.length > 0 && blocks.length <= 8, "Halaman blok tidak lengkap.");
    for (const row of blocks) {
      requireCheck(cursor < 17, "Riwayat staging berubah saat dibaca.");
      const transactions = await parseFrame(row, cursor, parent);
      cursor++;
      parent = row.id;
      if (cursor === 16) migration = unpackV2(transactions);
      if (cursor === 17) payment = unpackV2(transactions);
    }
  }
  requireCheck(parent === status.local_tip, "Tip staging berubah saat dibaca.");
  requireCheck(migration && payment, "Blok migrasi atau pembayaran tidak ditemukan.");
  const [source, migratedOutputs] = migration;
  const [input, outputs, witness] = payment;
  requireCheck(migratedOutputs.length === 1 && input === await outputID(source, migratedOutputs),
    "Pembayaran tidak memakai output migrasi.");
  requireCheck(outputs.reduce((total, output) => total + output[1], 0) === migratedOutputs[0][1],
    "Jumlah output berbeda dari saldo yang dimigrasikan.");
  requireCheck(Array.isArray(witness) && witness.length === 2, "Bukti pembayaran tidak lengkap.");

  const owner = migratedOutputs[0][0];
  const publicKey = fromBase64(witness[0], 2604);
  const signature = fromBase64(witness[1], 4412);
  const unsigned = encoder.encode(JSON.stringify([input, outputs]));
  const genesis = fromHex(GENESIS);
  requireCheck(await verifyStagingMlDsaSpend(owner, publicKey, signature, genesis, unsigned),
    "Tanda tangan ML-DSA-65 tidak valid.");
  const modified = signature.slice();
  modified[0] ^= 1;
  requireCheck(!await verifyStagingMlDsaSpend(owner, publicKey, modified, genesis, unsigned),
    "Tanda tangan yang diubah diterima.");
  return {result: "PASS", height: cursor, tip: parent, migrated_address: owner, altered_signature_rejected: true};
}
