// Run from frontend/. A new demonstration key replaces the entire public fixture set.
import { generateKeyPairSync, sign } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { receiptPdf } from "../src/qr/template.mjs";
const dir = new URL("../public/padrao/", import.meta.url);
const { publicKey, privateKey } = generateKeyPairSync("ec", {
  namedCurve: "P-256",
});
const jwk = publicKey.export({ format: "jwk" });
const issuer = "Banco de Demonstração";
const payload = {
  v: 1,
  issuer: "demo",
  reference: "000073",
  amountMinor: 2000000,
  currency: "AOA",
  date: "2026-12-07",
};
const enc = (obj) => Buffer.from(JSON.stringify(obj)).toString("base64url");
const header = enc({ alg: "ES256", kid: "demo-1" });
const input = header + "." + enc(payload);
const sig = sign("sha256", Buffer.from(input), {
  key: privateKey,
  dsaEncoding: "ieee-p1363",
}).toString("base64url");
const token = input + "." + sig;
const values = [
  issuer,
  payload.reference,
  "20.000,00",
  payload.currency,
  "07/12/2026",
];
await writeFile(
  new URL("issuer.json", dir),
  JSON.stringify({ id: "demo", name: issuer, kid: "demo-1", jwk }, null, 2) +
    "\n",
);
await writeFile(new URL("example.jws", dir), token + "\n");
for (const [name, fields, qr] of [
  ["original", values, token],
  ["divergente", values.map((v, i) => (i === 2 ? "25.000,00" : v)), token],
  [
    "assinatura-invalida",
    values,
    header + "." + enc({ ...payload, amountMinor: 2500000 }) + "." + sig,
  ],
  ["sem-qr", values, null],
  ["campo-ausente", values.map((v, i) => (i === 1 ? "" : v)), token],
  [
    "divergente-incompleto",
    values.map((v, i) => (i === 1 ? "" : i === 2 ? "25.000,00" : v)),
    token,
  ],
  [
    "chave-desconhecida",
    values,
    enc({ alg: "ES256", kid: "outra" }) + "." + enc(payload) + "." + sig,
  ],
])
  await writeFile(new URL(name + ".pdf", dir), await receiptPdf(fields, qr));
