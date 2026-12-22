import { authenticate, compareFields } from "./tck1";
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
async function loadDemoKey() {
  const response = await fetch("/padrao/issuer.json", { cache: "no-store" });
  if (!response.ok) throw Error("Falha ao carregar a chave pública.");
  return response.json();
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
    const signed = await authenticate(qr.data, loadDemoKey);
    if (signed.signature === "unknown") return uncertain(signed.reason);
    if (signed.signature === "invalid")
      return { ...signed, state: "invalid", fields: [] };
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
    const values = visible.map((value, i) => (readable[i] && value) || null);
    const fields = compareFields(values, signed).map((comparison, i) => ({
      field:
        labels[i] === "IBAN beneficiário"
          ? "IBAN beneficiário (últimos 4 dígitos)"
          : labels[i],
      visible:
        labels[i] === "IBAN beneficiário"
          ? (values[i]?.replace(/\s/g, "").slice(-4) ?? null)
          : values[i],
      ...comparison,
    }));
    const divergent = fields.some((f) => f.matches === false);
    const complete = !otherChanges && fields.every((f) => f.matches === true);
    return {
      signature: "valid",
      fields,
      state: divergent ? "divergent" : complete ? "authentic" : "inconclusive",
      reason: divergent
        ? "Há diferenças entre o PDF e os dados assinados."
        : complete
          ? "A assinatura é válida. O emissor, a referência, o valor, a moeda, a data e os últimos quatro dígitos do IBAN de destino coincidem com os dados assinados."
          : "A assinatura é válida. Não foi possível confirmar todos os campos visíveis no modelo de demonstração.",
    };
  } finally {
    await task.destroy();
  }
}
