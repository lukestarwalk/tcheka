import { useState } from "react";
import type { Result } from "./verify";
import "./verifier.css";

const titles = {
  authentic: "Comprovativo autêntico",
  divergent: "Dados divergentes",
  invalid: "Assinatura inválida",
  inconclusive: "Verificação inconclusiva",
};
export default function Verifier() {
  const [file, setFile] = useState<File | null>(null),
    [progress, setProgress] = useState(""),
    [error, setError] = useState(""),
    [result, setResult] = useState<Result | null>(null);
  async function run() {
    if (!file || progress) return;
    setResult(null);
    setError("");
    setProgress("A ler o comprovativo");
    try {
      const { verify } = await import("./verify");
      setResult(await verify(file, setProgress));
    } catch {
      setError(
        "Não foi possível processar o PDF. Confirme que abre sem palavra-passe e tente novamente.",
      );
    } finally {
      setProgress("");
    }
  }
  return (
    <main className="qr-app">
      <header>
        <strong>
          tcheka<span>.</span>
        </strong>
        <a href="#/historico">Histórico local</a>
      </header>
      <h1>Verificar comprovativo</h1>
      <p>
        Confira a assinatura do QR e os dados visíveis de um PDF do Banco de
        Demonstração.
      </p>
      <section>
        <label htmlFor="qr-file">Escolher comprovativo</label>
        <p>PDF do modelo de demonstração · uma página · até 5 MB</p>
        <input
          id="qr-file"
          type="file"
          accept=".pdf,application/pdf"
          disabled={!!progress}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setError("");
            setResult(null);
          }}
        />
        <button onClick={run} disabled={!file || !!progress}>
          {error ? "Tentar novamente" : "Verificar PDF"}
        </button>
        <p role="status">{progress}</p>
        {error && <p role="alert">{error}</p>}
      </section>
      {result && (
        <section aria-live="polite">
          <h2>{titles[result.state]}</h2>
          <p>{result.reason}</p>
          {result.fields.map((f) => (
            <div className="qr-field" key={f.field}>
              <b>{f.field}</b>
              <div>PDF · {f.visible ?? "Ilegível ou ausente"}</div>
              <div>Assinado · {f.signed}</div>
              <small>
                {f.matches === null
                  ? "Comparação incompleta"
                  : f.matches
                    ? "Coincide"
                    : "Divergência"}
              </small>
            </div>
          ))}
          <p>A confirmação de entrada do dinheiro na conta depende do banco.</p>
        </section>
      )}
      <section>
        <h2>Experimentar com um exemplo</h2>
        <p>Descarregue um PDF e seleccione-o acima.</p>
        <ul>
          {Object.entries({
            original: "Original assinado",
            divergente: "Montante alterado no PDF",
            "assinatura-invalida": "Dados alterados no QR",
            "sem-qr": "Documento sem QR",
          }).map(([id, label]) => (
            <li key={id}>
              <a download href={"/padrao/" + id + ".pdf"}>
                {label}
              </a>
            </li>
          ))}
        </ul>
        <a href="/padrao/protocolo.txt">Consultar o padrão e a chave pública</a>
      </section>
    </main>
  );
}
