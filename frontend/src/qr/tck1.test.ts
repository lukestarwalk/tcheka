import { test } from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync, sign } from "node:crypto";
import { readFileSync } from "node:fs";
import { authenticate, compareFields } from "./tck1";

const dir = new URL("../../public/padrao/", import.meta.url);
const token = readFileSync(new URL("exemplo-qr.txt", dir), "utf8").trim();
const key = JSON.parse(readFileSync(new URL("issuer.json", dir), "utf8"));
const body = Buffer.from(token.split(".")[1], "base64url");
const data = JSON.parse(body.toString());
const readKey = async () => key;

test("o exemplo TCK1 publicado tem assinatura válida e os seis campos coincidem", async () => {
  const signed = await authenticate(token, readKey);
  assert.equal(signed.signature, "valid");
  const values = [
    "Banco Fictício de Testes",
    "tst 0000012345",
    "125.500,00",
    "AOA",
    "30/11/2026 14:22",
    "AO70 9999 0002 0000 0067 8900 0",
  ];
  const matches = (fields: (string | null)[]) =>
    compareFields(fields, signed).map((r) => r.matches);
  assert.deepEqual(matches(values), [true, true, true, true, true, true]);
  assert.deepEqual(
    matches([
      "Outro",
      "TST12345",
      "125.500,01",
      "USD",
      "30/11/2026 14:23:01",
      "AO70999900020000006789001",
    ]),
    [false, false, false, false, false, false],
  );
  assert.deepEqual(
    matches([values[0], null, "150.000,00", "AOA", "30/11/2026 14:21", null]),
    [true, null, false, true, true, null],
  );
});

test("o emissor e o kid têm de corresponder ao registo de confiança", async () => {
  for (const update of [
    { kid: "outra" },
    { bank_code: "0001" },
    { public_key_pem: "" },
    { algorithm: "outro" },
    { valid_to: "" },
  ]) {
    assert.equal(
      (await authenticate(token, async () => ({ ...key, ...update })))
        .signature,
      "unknown",
    );
  }
  assert.equal(
    (
      await authenticate(token, async () => {
        throw Error("offline");
      })
    ).signature,
    "unknown",
  );
});

test("validade inclusiva e revogação à data da assinatura, como BankKeyData.valid_at", async () => {
  const at = "2026-11-30T13:22:00Z";
  const before = "2026-11-30T13:21:59.999999Z";
  const after = "2026-11-30T13:22:00.000001Z";
  for (const update of [
    { valid_from: at, valid_to: at },
    { revoked_at: after },
  ]) {
    assert.equal(
      (await authenticate(token, async () => ({ ...key, ...update })))
        .signature,
      "valid",
    );
  }
  for (const update of [
    { valid_from: after },
    { valid_to: before },
    { revoked_at: at },
    { revoked_at: before },
  ]) {
    assert.equal(
      (await authenticate(token, async () => ({ ...key, ...update })))
        .signature,
      "invalid",
    );
  }
});

test("só TCK1 é aceite e a assinatura cobre exactamente os bytes do JSON", async () => {
  const [, encoded, sig] = token.split(".");
  const serialize = (obj: unknown) =>
    Buffer.from(JSON.stringify(obj)).toString("base64url");
  const changed = serialize({ ...data, amt: data.amt + 1 });
  const extraSpace = Buffer.concat([body, Buffer.from(" ")]).toString(
    "base64url",
  );
  for (const value of [changed, extraSpace]) {
    assert.equal(
      (await authenticate("TCK1." + value + "." + sig, readKey)).signature,
      "invalid",
    );
  }
  const jws =
    serialize({ alg: "ES256", kid: key.kid }) + "." + encoded + "." + sig;
  for (const other of [jws, "TCK1.!.x", "TCK1.a", "", token + "."]) {
    assert.equal((await authenticate(other, readKey)).signature, "unknown");
  }
});

test("ES256 usa SPKI e a assinatura DER produzida pelo backend", async () => {
  const { privateKey, publicKey } = generateKeyPairSync("ec", {
    namedCurve: "P-256",
  });
  const load = async () => ({
    ...key,
    algorithm: "ES256",
    public_key_pem: publicKey.export({ format: "pem", type: "spki" }),
  });
  const signature = sign("sha256", body, privateKey);
  const prefix = "TCK1." + body.toString("base64url") + ".";
  assert.equal(
    (await authenticate(prefix + signature.toString("base64url"), load))
      .signature,
    "valid",
  );
  const truncated = signature.subarray(0, -1);
  assert.equal(
    (await authenticate(prefix + truncated.toString("base64url"), load))
      .signature,
    "invalid",
  );
});
