// Leitor independente do exemplo TCK1 publicado.
import { createPublicKey, verify } from "node:crypto";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

const dir = new URL("../public/padrao/", import.meta.url);
const key = JSON.parse(await readFile(new URL("issuer.json", dir), "utf8"));
const token = (await readFile(new URL("exemplo-qr.txt", dir), "utf8")).trim();
const [prefix, body, signature, extra] = token.split(".");
assert.equal(prefix, "TCK1");
assert.equal(extra, undefined);
const bytes = Buffer.from(body, "base64url");
const payload = JSON.parse(bytes);
assert.equal(payload.v, 1);
assert.equal(payload.bank, key.bank_code);
assert.equal(payload.kid, key.kid);
assert.equal(key.algorithm, "Ed25519");
assert.ok(
  verify(
    null,
    bytes,
    createPublicKey(key.public_key_pem),
    Buffer.from(signature, "base64url"),
  ),
);
console.log("Assinatura TCK1 do exemplo confirmada.");
