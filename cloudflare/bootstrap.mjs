import { DurableObject } from "cloudflare:workers";

// Match maxsave/core.py, maxsave/network.py, and maxsave/ledger.py.
const PROTOCOL = "maxsave-bootstrap-v1";
const OBJECT_NAME = "public-testnet-v1";
const GENESIS = "d642f34e839db8247fedf957ba66b6669cea8481e6051a17be6a7dde6b1983af";
const DOMAIN = "MSVLOCAL";
const TARGET = "0000" + "ff".repeat(30);
const HEADER_BYTES = 112;
const GENESIS_BYTES = 147;
const BLOCK_BYTES = HEADER_BYTES + 73;
const MAX_HEIGHT = 2048;
const BATCH_SIZE = 8;
const BODY_TIMEOUT_MS = 5000;
const PAYLOAD = /^\["[0-9a-f]{64}",0,\[\]\]$/;

class InvalidBlock extends Error {}

function json(value, status = 200) {
  const headers = { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" };
  if (status === 503) headers["Retry-After"] = "1";
  return Response.json(value, { status, headers });
}

function failure(status, error) {
  return json({ error }, status);
}

function route(request) {
  const { pathname, search } = new URL(request.url);
  if (request.method === "GET" && pathname === "/v1/status" && !search) return { action: "status" };
  if (request.method === "GET" && pathname === "/v1/blocks") {
    const match = /^\?after=([0-9a-f]{64})$/.exec(search);
    return match ? { action: "blocks", after: match[1] } : failure(400, "expected an after block ID");
  }
  if (request.method === "POST" && pathname === "/v1/blocks" && !search) return { action: "submit" };
  return failure(404, "unknown endpoint");
}

function checkHeaders(request, action) {
  const length = request.headers.get("Content-Length");
  if (action !== "submit") {
    if (request.headers.has("Transfer-Encoding") || (length !== null && length !== "0")) {
      return failure(400, "GET does not accept a request body");
    }
    return null;
  }
  if (request.headers.get("Content-Type")?.toLowerCase() !== "application/octet-stream") {
    return failure(400, "expected application/octet-stream");
  }
  if (request.headers.has("Transfer-Encoding")) {
    return failure(400, "transfer encoding is not supported");
  }
  // Some transports omit Content-Length. The streaming read still enforces the exact bound.
  if (length !== null && (!/^\d{1,5}$/.test(length) || Number(length) < HEADER_BYTES || Number(length) > BLOCK_BYTES)) {
    return failure(400, "invalid block length");
  }
  return null;
}

async function blockBytes(request) {
  if (!request.body) throw new InvalidBlock("incomplete block body");
  const reader = request.body.getReader();
  const bytes = new Uint8Array(BLOCK_BYTES);
  let size = 0;
  let expired = false;
  const deadline = setTimeout(() => {
    expired = true;
    void reader.cancel().catch(() => {});
  }, BODY_TIMEOUT_MS);
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (size + value.byteLength > BLOCK_BYTES) {
        void reader.cancel().catch(() => {});
        throw new InvalidBlock("invalid block length");
      }
      bytes.set(value, size);
      size += value.byteLength;
    }
  } finally {
    clearTimeout(deadline);
    reader.releaseLock();
  }
  const declaredLength = request.headers.get("Content-Length");
  if (expired || size < HEADER_BYTES || (declaredLength !== null && Number(declaredLength) !== size)) {
    throw new InvalidBlock("incomplete block body");
  }
  return bytes.subarray(0, size);
}

function hex(bytes) {
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

async function sha256d(bytes) {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return new Uint8Array(await crypto.subtle.digest("SHA-256", digest));
}

async function validateBlock(bytes) {
  const header = bytes.subarray(0, HEADER_BYTES);
  if (String.fromCharCode(...header.subarray(0, 8)) !== DOMAIN) throw new InvalidBlock("invalid header domain");
  if (bytes.length !== BLOCK_BYTES) {
    if (bytes.length === GENESIS_BYTES && hex(await sha256d(header)) === GENESIS) {
      throw new InvalidBlock("genesis cannot be submitted");
    }
    throw new InvalidBlock("invalid block length");
  }
  if (hex(header.subarray(72, 104)) !== TARGET) throw new InvalidBlock("unexpected target");
  const payload = bytes.subarray(HEADER_BYTES);
  if (!PAYLOAD.test(String.fromCharCode(...payload))) {
    throw new InvalidBlock("public testnet blocks require a canonical miner, zero reserved tier and no transfers");
  }
  const [blockId, payloadHash] = await Promise.all([sha256d(header), sha256d(payload)]);
  if (hex(payloadHash) !== hex(header.subarray(40, 72))) throw new InvalidBlock("payload commitment mismatch");
  // For target 2**240 - 1, the leading two bytes must be zero.
  if (blockId[0] || blockId[1]) throw new InvalidBlock("insufficient proof of work");
  return { id: hex(blockId), parent: hex(header.subarray(8, 40)), encoded: hex(bytes) };
}

export class Bootstrap extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec(`
      CREATE TABLE IF NOT EXISTS blocks (
        height INTEGER PRIMARY KEY CHECK (height BETWEEN 1 AND ${MAX_HEIGHT}),
        id TEXT NOT NULL UNIQUE CHECK (length(id) = 64),
        encoded TEXT NOT NULL CHECK (length(encoded) = ${BLOCK_BYTES * 2})
      )
    `);
  }

  #head() {
    const row = this.sql.exec("SELECT height, id FROM blocks ORDER BY height DESC LIMIT 1").toArray()[0];
    return { genesis: GENESIS, height: row?.height ?? 0, tip: row?.id ?? GENESIS };
  }

  #status(head = this.#head()) {
    return json({ protocol: PROTOCOL, ...head, max_height: MAX_HEIGHT });
  }

  #blocks(after) {
    const height = after === GENESIS
      ? 0 : this.sql.exec("SELECT height FROM blocks WHERE id = ?", after).toArray()[0]?.height;
    if (height === undefined) return failure(409, "parent is not on the active chain");
    const blocks = this.sql.exec("SELECT encoded FROM blocks WHERE height > ? ORDER BY height LIMIT ?",
      height, BATCH_SIZE).toArray().map(row => row.encoded);
    return json({ ...this.#head(), parent: after, blocks });
  }

  #submit(block) {
    // All asynchronous proof checks have finished. Read and extend the tip in one SQLite transaction.
    return this.ctx.storage.transactionSync(() => {
      const stored = this.sql.exec("SELECT encoded FROM blocks WHERE id = ?", block.id).toArray()[0];
      if (stored) {
        return stored.encoded === block.encoded
          ? this.#status() : failure(400, "block payload does not match the stored block");
      }
      const head = this.#head();
      if (block.parent !== head.tip) return failure(409, "candidate does not extend the current tip");
      if (head.height >= MAX_HEIGHT) return failure(409, "the public testnet height limit was reached");
      this.sql.exec("INSERT INTO blocks(height, id, encoded) VALUES (?, ?, ?)",
        head.height + 1, block.id, block.encoded);
      return this.#status({ ...head, height: head.height + 1, tip: block.id });
    });
  }

  async fetch(request) {
    const target = route(request);
    if (target instanceof Response) return target;
    try {
      if (target.action === "status") return this.#status();
      if (target.action === "blocks") return this.#blocks(target.after);
      return this.#submit(await validateBlock(await blockBytes(request)));
    } catch (error) {
      if (error instanceof InvalidBlock) return failure(400, error.message);
      console.error("Bootstrap request failed", error);
      return failure(500, "block storage failed");
    }
  }
}

export default {
  async fetch(request, env) {
    const target = route(request);
    if (target instanceof Response) return target;
    const rejected = checkHeaders(request, target.action);
    if (rejected) return rejected;
    try {
      const id = env.BOOTSTRAP.idFromName(OBJECT_NAME);
      return await env.BOOTSTRAP.get(id).fetch(request);
    } catch (error) {
      console.error("Bootstrap object unavailable", error);
      return failure(503, "bootstrap unavailable");
    }
  },
};
