// Contrato de backend/app/pipeline/checks/qr_signature.py.
type BankKey = {
  bank_code: string;
  name: string;
  kid: string;
  algorithm: "Ed25519" | "ES256";
  public_key_pem: string;
  valid_from: string;
  valid_to: string | null;
  revoked_at: string | null;
};

type Payload = {
  v: 1;
  bank: string;
  kid: string;
  ref: string;
  amt: number;
  cur: string;
  ts: string;
  dst: string;
};

type Authentication =
  | { signature: "valid"; payload: Payload; issuer: string }
  | { signature: "unknown"; reason: string }
  | { signature: "invalid"; reason: string };

const unknown = (reason: string): Authentication => ({
  signature: "unknown",
  reason,
});
const invalid = (reason: string): Authentication => ({
  signature: "invalid",
  reason,
});

function bytes(value: string) {
  if (!/^[A-Za-z0-9_-]+$/.test(value)) throw Error();
  const data = atob(value.replace(/-/g, "+").replace(/_/g, "/"));
  if (
    btoa(data).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_") !==
    value
  )
    throw Error();
  return Uint8Array.from(data, (c) => c.charCodeAt(0));
}

// Python usa DER para ECDSA. Web Crypto recebe os dois inteiros de 32 bytes.
function es256Signature(der: Uint8Array) {
  if (der.length > 72 || der[0] !== 0x30 || der[1] !== der.length - 2)
    return null;
  const raw = new Uint8Array(64);
  let pos = 2;
  for (const end of [32, 64]) {
    if (der[pos++] !== 2) return null;
    const length = der[pos++];
    if (!length || length > 33 || pos + length > der.length || der[pos] >= 128)
      return null;
    if (length > 1 && der[pos] === 0 && der[pos + 1] < 128) return null;
    const start = pos + (der[pos] === 0 ? 1 : 0);
    pos += length;
    if (pos - start > 32) return null;
    raw.set(der.subarray(start, pos), end - (pos - start));
  }
  return pos === der.length ? raw : null;
}

// Instantes ISO 8601 com fuso explícito, à precisão de microssegundos do backend.
function instant(value: string) {
  if (typeof value !== "string") return NaN;
  const match =
    /^(\d{4}-\d{2}-\d{2})T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/.exec(
      value,
    );
  if (!match) return NaN;
  const [, date, h, m, s, fraction = "", zone] = match;
  const midnight = Date.parse(date);
  if (
    !Number.isFinite(midnight) ||
    new Date(midnight).toISOString().slice(0, 10) !== date
  )
    return NaN;
  const time = Date.parse(`${date}T${h}:${m}:${s}${zone}`);
  return time * 1000 + Number(fraction.padEnd(6, "0"));
}

export async function authenticate(
  token: string,
  loadKey: () => Promise<BankKey>,
): Promise<Authentication> {
  const parts = token.split(".");
  if (parts.length !== 3 || parts[0] !== "TCK1" || token.length > 1800)
    return unknown("Formato do QR incompatível.");
  let body, signature, payload;
  try {
    body = bytes(parts[1]);
    signature = bytes(parts[2]);
    payload = JSON.parse(
      new TextDecoder("utf-8", { fatal: true }).decode(body),
    );
  } catch {
    return unknown("QR TCK1 ilegível.");
  }
  if (
    payload?.v !== 1 ||
    typeof payload.bank !== "string" ||
    typeof payload.kid !== "string"
  )
    return unknown("Versão ou emissor do QR incompatível.");

  let key: BankKey;
  try {
    key = await loadKey();
    if (key.kid !== payload.kid || key.bank_code !== payload.bank)
      return unknown("Emissor ou chave desconhecidos.");
    const ed = key.algorithm === "Ed25519";
    if ((!ed && key.algorithm !== "ES256") || !key.name?.trim())
      return unknown("Registo do emissor incompatível.");
    const pem = key.public_key_pem
      .trim()
      .match(
        /^-----BEGIN PUBLIC KEY-----\s+([A-Za-z0-9+/=\s]+)\s+-----END PUBLIC KEY-----$/,
      );
    if (!pem) return unknown("Chave pública indisponível.");
    const publicKey = await crypto.subtle.importKey(
      "spki",
      Uint8Array.from(atob(pem[1]), (c) => c.charCodeAt(0)),
      ed ? { name: "Ed25519" } : { name: "ECDSA", namedCurve: "P-256" },
      false,
      ["verify"],
    );
    const from = instant(key.valid_from);
    const to = key.valid_to === null ? Infinity : instant(key.valid_to);
    const revoked =
      key.revoked_at === null ? Infinity : instant(key.revoked_at);
    if (!(from <= to) || Number.isNaN(revoked))
      return unknown("Período de validade da chave indisponível.");
    const signedAt = instant(payload.ts);
    if (!(from <= signedAt && signedAt <= to && signedAt < revoked))
      return invalid(
        "A data do QR é inválida ou a chave não era válida nessa data.",
      );

    const sig = ed ? signature : es256Signature(signature);
    if (
      !sig ||
      sig.length !== 64 ||
      !(await crypto.subtle.verify(
        ed ? "Ed25519" : { name: "ECDSA", hash: "SHA-256" },
        publicKey,
        sig,
        body,
      ))
    )
      return invalid(
        "A assinatura do QR falhou na verificação com a chave do emissor.",
      );
  } catch {
    return unknown(
      "Não foi possível consultar ou utilizar a chave pública do emissor.",
    );
  }

  if (
    !/^\d{4}$/.test(payload.bank) ||
    !payload.kid ||
    typeof payload.ref !== "string" ||
    !payload.ref.trim() ||
    !Number.isSafeInteger(payload.amt) ||
    payload.amt < 0 ||
    payload.cur !== "AOA" ||
    typeof payload.dst !== "string" ||
    !/^\d{4}$/.test(payload.dst)
  )
    return unknown(
      "Campos assinados incompatíveis com o modelo de demonstração.",
    );
  return { signature: "valid", payload, issuer: key.name };
}

export function compareFields(
  visible: (string | null)[],
  { issuer, payload: p }: Extract<Authentication, { signature: "valid" }>,
) {
  const [name, ref, amount, currency, date, destination] = visible;
  const normalize = (s: string) => s.replace(/\s+/g, "").toUpperCase();
  const money = amount?.match(
    /^(\d{1,3}(?:[.\s]\d{3})*|\d+),(\d{2})(?:\s*(?:Kz|kwanzas?|AOA))?$/i,
  );
  const time = date?.match(
    /^(\d{2})\/(\d{2})\/(\d{4}) (\d{2}:\d{2})(?::(\d{2}))?$/,
  );
  // A hora civil no modelo angolano corresponde a UTC+1.
  const local = time
    ? instant(
        `${time[3]}-${time[2]}-${time[1]}T${time[4]}:${time[5] ?? "00"}+01:00`,
      )
    : NaN;
  const iban = destination?.replace(/\s/g, "");
  const suffix = iban && /^AO\d{23}$/.test(iban) ? iban.slice(-4) : null;
  const cents = String(p.amt).padStart(3, "0");
  return [
    { signed: issuer, matches: name ? name === issuer : null },
    {
      signed: p.ref,
      matches: ref ? normalize(ref) === normalize(p.ref) : null,
    },
    {
      signed: cents.slice(0, -2) + "," + cents.slice(-2),
      matches: money
        ? BigInt(money[1].replace(/[.\s]/g, "") + money[2]) === BigInt(p.amt)
        : null,
    },
    { signed: p.cur, matches: currency ? currency === p.cur : null },
    {
      signed: p.ts,
      matches: Number.isFinite(local)
        ? Math.abs(local - instant(p.ts)) <= 60_000_000
        : null,
    },
    { signed: p.dst, matches: suffix ? suffix === p.dst : null },
  ];
}
