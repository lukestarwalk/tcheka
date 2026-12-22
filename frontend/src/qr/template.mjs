import { PDFDocument, StandardFonts } from "pdf-lib";
import QRCode from "qrcode";

export const labels = [
  "Emissor",
  "Referência",
  "Valor",
  "Moeda",
  "Data",
  "IBAN beneficiário",
];
export const baselines = [680, 648, 616, 584, 552, 488];
export async function receiptPdf(values, token) {
  const doc = await PDFDocument.create();
  const page = doc.addPage([540, 800]);
  const font = await doc.embedFont(StandardFonts.Helvetica);
  function line(text, y, size) {
    page.drawText(text, { x: 36, y, size, font });
  }
  line("TCHEKA  /  BANCO FICTICIO DE TESTES", 748, 19);
  line("COMPROVATIVO DE TRANSFERENCIA (fictício)", 719, 13);
  values.forEach((value, i) =>
    line(labels[i] + ": " + value, baselines[i], 15),
  );
  line("Beneficiário: Loja Fictícia", 520, 15);
  line("Total: " + values[2], 456, 15);
  if (token) {
    const qr = QRCode.create(token, { errorCorrectionLevel: "M" }).modules;
    for (let y = 0; y < qr.size; y++)
      for (let x = 0; x < qr.size; x++) {
        if (qr.get(y, x))
          page.drawRectangle({
            x: 48 + 3 * x,
            y: 48 + 3 * (qr.size - 1 - y),
            width: 3,
            height: 3,
          });
      }
  }
  return doc.save();
}
