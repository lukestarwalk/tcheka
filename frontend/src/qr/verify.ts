import jsQR from "jsqr";
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import type { PDFPageProxy } from "pdfjs-dist";
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { receiptPdf, labels, baselines } from "./template.mjs";

GlobalWorkerOptions.workerSrc = worker;
export type State = "authentic" | "divergent" | "invalid" | "inconclusive";
type Row = {
  field: string;
  visible: string | null;
  signed: string;
  matches: boolean | null;
};
export type Result = {
  state: State;
  signature: "valid" | "invalid" | "unknown";
  reason: string;
  fields: Row[];
};
const uncertain = (reason: string): Result => ({
  state: "inconclusive",
  signature: "unknown",
  reason,
  fields: [],
});
function bytes(s: string) {
  if (!/^[A-Za-z0-9_-]+$/.test(s)) throw Error();
  const data = atob(s.replace(/-/g, "+").replace(/_/g, "/"));
  if (
    btoa(data).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_") !== s
  )
    throw Error();
  return Uint8Array.from(data, (c) => c.charCodeAt(0));
}
async function authenticate(token: string): Promise<Result | string[]> {
  const parts = token.split(".");
  if (parts.length !== 3 || token.length > 1800)
    return uncertain("Formato do QR incompatível.");
  let h, p, sig;
  try {
    const decode = (s: string) =>
      JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes(s)));
    h = decode(parts[0]);
    p = decode(parts[1]);
    sig = bytes(parts[2]);
  } catch {
    return uncertain("Formato do QR incompatível.");
  }
  if (
    h?.alg !== "ES256" ||
    Object.keys(h).some((k) => !["alg", "kid"].includes(k)) ||
    p?.v !== 1
  )
    return uncertain("Versão ou formato do QR incompatível.");
  const response = await fetch("/padrao/issuer.json");
  if (!response.ok) throw Error("Falha ao carregar a chave pública.");
  const bank = await response.json();
  if (bank.kid !== h.kid || bank.id !== p.issuer)
    return uncertain("Emissor ou chave desconhecidos.");
  const key = await crypto.subtle.importKey(
    "jwk",
    bank.jwk,
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["verify"],
  );
  const valid =
    sig.length === 64 &&
    (await crypto.subtle.verify(
      { name: "ECDSA", hash: "SHA-256" },
      key,
      sig,
      new TextEncoder().encode(parts.slice(0, 2).join(".")),
    ));
  if (!valid)
    return {
      state: "invalid",
      signature: "invalid",
      reason:
        "A assinatura do QR falhou na verificação com a chave do emissor.",
      fields: [],
    };
  if (
    typeof p.reference !== "string" ||
    !/^[A-Za-z0-9-]{1,40}$/.test(p.reference) ||
    !Number.isSafeInteger(p.amountMinor) ||
    p.amountMinor < 0 ||
    p.amountMinor > 999999999999 ||
    p.currency !== "AOA" ||
    typeof p.date !== "string" ||
    !/^\d{4}-\d{2}-\d{2}$/.test(p.date) ||
    !Number.isFinite(Date.parse(p.date)) ||
    new Date(p.date).toISOString().slice(0, 10) !== p.date
  )
    return {
      ...uncertain(
        "Campos assinados incompatíveis com a versão de demonstração.",
      ),
      signature: "valid",
    };
  return [
    bank.name,
    p.reference,
    (p.amountMinor / 100).toFixed(2).replace(".", ","),
    p.currency,
    p.date,
  ];
}
async function pixels(page: PDFPageProxy) {
  const viewport = page.getViewport({ scale: 2 });
  const canvas = document.createElement("canvas");
  canvas.width = viewport.width;
  canvas.height = viewport.height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  await page.render({ canvasContext: ctx, canvas, viewport }).promise;
  return ctx.getImageData(0, 0, canvas.width, canvas.height);
}
function normalized(i: number, s: string) {
  const v = s.trim();
  if (i === 2 && /^(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{2})?$/.test(v))
    return Number(v.replace(/\./g, "").replace(",", ".")).toFixed(2);
  if (i === 4 && /^\d{2}\/\d{2}\/\d{4}$/.test(v))
    return v.split("/").reverse().join("-");
  return v;
}
const open = (data: Uint8Array) =>
  getDocument({ data, useSystemFonts: true, enableXfa: false });

export async function verify(
  file: File,
  stage: (text: string) => void,
): Promise<Result> {
  if (file.size > 5 * 1024 * 1024)
    return uncertain("O limite da demonstração é 5 MB.");
  stage("A ler o comprovativo");
  const task = open(new Uint8Array(await file.arrayBuffer()));
  try {
    const doc = await task.promise;
    if (doc.numPages !== 1)
      return uncertain(
        "Escolha um PDF de uma página do modelo de demonstração.",
      );
    const page = await doc.getPage(1);
    const view = page.getViewport({ scale: 1 });
    if (view.width !== 540 || view.height !== 800)
      return uncertain("Modelo de PDF incompatível.");
    if (
      (await page.getAnnotations()).length ||
      (await doc.getJSActions())?.size ||
      (await page.getJSActions())?.size ||
      (await doc.getOptionalContentConfig()).getOrder()?.length
    )
      return uncertain(
        "Modelo incompatível: o PDF contém anotações, acções ou camadas opcionais.",
      );
    const actual = await pixels(page);
    const qr = jsQR(actual.data, actual.width, actual.height);
    if (!qr) return uncertain("QR ausente ou ilegível.");
    stage("A verificar a assinatura");
    const signed = await authenticate(qr.data);
    if (!Array.isArray(signed)) return signed;
    stage("A comparar os dados");
    const strings = (await page.getTextContent()).items.flatMap((i) =>
      "str" in i ? [i.str] : [],
    );
    const visible = labels.map((label) => {
      const hits = strings.filter((s) => s.startsWith(label + ":"));
      const value =
        hits.length === 1 ? hits[0].slice(label.length + 1).trim() : "";
      return /^[\x20-\x7e\u00a0-\u00ff]{1,55}$/.test(value) ? value : "";
    });
    // Compare rendered pixels with the known template. Hidden text, overlays and
    // ambiguous rows cannot supply evidence for a successful comparison.
    const model = open(await receiptPdf(visible, qr.data));
    let reference: ImageData;
    try {
      reference = await pixels(await (await model.promise).getPage(1));
    } finally {
      await model.destroy();
    }
    const readable = labels.map(() => true);
    let otherChanges = false;
    for (let y = 0; y < actual.height; y++) {
      const row = baselines.findIndex(
        (b) => y >= (800 - b - 18) * 2 && y < (800 - b + 8) * 2,
      );
      const start = y * actual.width * 4,
        end = start + actual.width * 4;
      for (let j = start; j < end; j++)
        if (actual.data[j] !== reference.data[j]) {
          if (row >= 0) readable[row] = false;
          else otherChanges = true;
          break;
        }
    }
    const fields = labels.map((field, i) => {
      const value = (readable[i] && visible[i]) || null;
      return {
        field,
        visible: value,
        signed: signed[i],
        matches:
          value === null
            ? null
            : normalized(i, value) === normalized(i, signed[i]),
      };
    });
    const divergent = fields.some((f) => f.matches === false);
    const complete = !otherChanges && fields.every((f) => f.matches === true);
    return {
      signature: "valid",
      fields,
      state: divergent ? "divergent" : complete ? "authentic" : "inconclusive",
      reason: divergent
        ? "Há diferenças entre o PDF e os dados assinados."
        : complete
          ? "O Banco de Demonstração assinou os dados deste QR. O emissor, a referência, o montante, a moeda e a data apresentados no comprovativo coincidem com os dados assinados."
          : "A assinatura é válida. Não foi possível confirmar todos os campos visíveis no modelo de demonstração.",
    };
  } finally {
    await task.destroy();
  }
}
