import { CheckCircle2, TriangleAlert, CircleDashed, ArrowRight } from "lucide-react";
import type { Result } from "./verify";

const states = {
  authentic: { title: "Comprovativo autêntico", style: "clear", Icon: CheckCircle2 },
  divergent: { title: "Dados divergentes", style: "irregular", Icon: TriangleAlert },
  invalid: { title: "Assinatura inválida", style: "irregular", Icon: TriangleAlert },
  inconclusive: { title: "Verificação inconclusiva", style: "inconclusive", Icon: CircleDashed },
};

export function QrResultPanel({ result, onNext }: { result: Result; onNext: () => void }) {
  const { title, style, Icon } = states[result.state];
  return <div className="result-layout">
    <div className="result-main">
      <section className={`result-banner result-${style}`} aria-live="polite">
        <span className="result-icon"><Icon size={28} /></span>
        <div><h2>{title}</h2><p>{result.reason}</p></div>
      </section>
      {result.fields.length > 0 && <section className="panel">
        <div className="panel-header"><h2>Campos comparados</h2></div>
        <dl className="document-data">
          {result.fields.map(field => <div key={field.field} className="data-item">
            <dt>{field.field}</dt>
            <dd>PDF · {field.visible ?? "Ilegível ou ausente"}</dd>
            <dd>Assinado · {field.signed}</dd>
            <dd>{field.matches === null ? "Comparação incompleta" : field.matches ? "Coincide" : "Divergência"}</dd>
          </div>)}
        </dl>
      </section>}
      <button className="primary" onClick={onNext}>Analisar outro comprovativo <ArrowRight size={16} /></button>
    </div>
    <aside className="analysis-guide"><section className="panel"><h2>Sobre este resultado</h2>
      <p>A confirmação de entrada do dinheiro na conta depende do banco.</p>
    </section></aside>
  </div>;
}

export function QrExamples() {
  return <details>
    <summary>Experimentar a verificação por QR</summary>
    <p>Seleccione um PDF do Banco de Demonstração, de uma página e até 5 MB.</p>
    <ul>{Object.entries({original:"Original assinado", divergente:"Montante alterado no PDF", "assinatura-invalida":"Dados alterados no QR", "sem-qr":"Documento sem QR"}).map(([id,label]) =>
      <li key={id}><a className="inline-link" href={`/padrao/${id}.pdf`} download>{label}</a></li>)}</ul>
    <a className="inline-link" href="/padrao/protocolo.txt">Padrão e chave pública</a>
  </details>;
}
