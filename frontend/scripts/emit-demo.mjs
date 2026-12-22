// Apenas dados fictícios. A chave privada nunca é escrita em disco.
import { generateKeyPairSync, sign } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { receiptPdf } from "../src/qr/template.mjs";

const dir = new URL("../public/padrao/", import.meta.url);
const { publicKey, privateKey } = generateKeyPairSync("ed25519");
const name = "Banco Fictício de Testes";
const payload = {
  v: 1,
  bank: "9999",
  ref: "TST0000012345",
  amt: 12550000,
  cur: "AOA",
  ts: "2026-11-30T14:22:00+01:00",
  dst: "9000",
  kid: "demo-1",
};

// Mesma serialização de scripts.make_qr_keys.canonical no backend.
const canonical = (data) =>
  Buffer.from(JSON.stringify(data, Object.keys(data).sort()));
const sig = sign(null, canonical(payload), privateKey).toString("base64url");
const encode = (data) =>
  "TCK1." + canonical(data).toString("base64url") + "." + sig;
const token = encode(payload);
const values = [
  name,
  payload.ref,
  "125.500,00",
  payload.cur,
  "30/11/2026 14:22",
  "AO70 9999 0002 0000 0067 8900 0",
];
const key = {
  name,
  bank_code: payload.bank,
  kid: payload.kid,
  algorithm: "Ed25519",
  public_key_pem: publicKey.export({ format: "pem", type: "spki" }),
  valid_from: "2026-01-01T00:00:00Z",
  valid_to: null,
  revoked_at: null,
};
await writeFile(
  new URL("issuer.json", dir),
  JSON.stringify(key, null, 2) + "\n",
);
await writeFile(new URL("exemplo-qr.txt", dir), token + "\n");
for (const [file, fields, qr] of [
  ["original", values, token],
  ["divergente", values.with(2, "150.000,00"), token],
  ["assinatura-invalida", values, encode({ ...payload, amt: 15000000 })],
  ["sem-qr", values, null],
  ["campo-ausente", values.with(1, ""), token],
  ["divergente-incompleto", values.with(1, "").with(2, "150.000,00"), token],
  ["chave-desconhecida", values, encode({ ...payload, kid: "outra" })],
])
  await writeFile(new URL(file + ".pdf", dir), await receiptPdf(fields, qr));
