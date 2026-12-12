import { PDFDocument, StandardFonts } from "pdf-lib";
import QRCode from "qrcode";

export const labels = ["Emissor", "Referência", "Montante", "Moeda", "Data"];
export const baselines = [680, 648, 616, 584, 552];
export async function receiptPdf(values, token) {
  const doc = await PDFDocument.create();
  const page = doc.addPage([540, 800]);
  const font = await doc.embedFont(StandardFonts.Helvetica);
  function line(text, y, size) {
    page.drawText(text, { x: 36, y, size, font });
  }
  line("TCHEKA  /  BANCO DE DEMONSTRAÇÃO", 748, 19);
  line("Comprovativo fictício de transferência", 719, 13);
  values.forEach((value, i) =>
    line(labels[i] + ": " + value, baselines[i], 15),
  );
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
