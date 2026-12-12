// Independent reader for the published Tcheka v1 test vector (Node.js).
import { createPublicKey, verify } from "node:crypto";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
const dir = new URL("../public/padrao/", import.meta.url);
const registry = JSON.parse(
  await readFile(new URL("issuer.json", dir), "utf8"),
);
const [header, payload, signature] = (
  await readFile(new URL("example.jws", dir), "utf8")
)
  .trim()
  .split(".");
const decode = (value) => JSON.parse(Buffer.from(value, "base64url"));
assert.deepEqual(decode(header), { alg: "ES256", kid: registry.kid });
assert.equal(decode(payload).issuer, registry.id);
assert.equal(decode(payload).v, 1);
assert.ok(
  verify(
    "sha256",
    Buffer.from(header + "." + payload),
    {
      key: createPublicKey({ key: registry.jwk, format: "jwk" }),
      dsaEncoding: "ieee-p1363",
    },
    Buffer.from(signature, "base64url"),
  ),
);
console.log("Assinatura do exemplo confirmada.");
