export const labels: string[];
export const baselines: number[];
export function receiptPdf(
  values: string[],
  token: string | null,
): Promise<Uint8Array>;
