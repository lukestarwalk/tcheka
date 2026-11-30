# Contrato provisório da análise

Não foi encontrado um contrato HTTP implementado no repositório. `frontend/src/domain.ts` descreve dados de demonstração/armazenamento, não endpoints. O mobile reutiliza nomes e unidades desse modelo sem alterar a web. Este documento é uma proposta para revisão, não uma especificação de backend já acordada.

## Fronteira de serviço

`AnalysisService.analyse(ReceiptFile file) → Future<AnalysisResult>`

`ReceiptFile` mantém `name`, `size` (bytes), `mimeType` opcional e uma função `openRead` que fornece um stream do ficheiro escolhido. A função não é serializável nem faz parte da resposta. O mock usa só metadados e nunca chama `openRead`. O adaptador real poderá consumir o stream sem acoplar widgets a HTTP.

O selector Android usa `file_selector`: pode ler o documento e criar uma cópia temporária na cache da aplicação ao resolver a selecção. Não se promete ausência de leitura/cache pelo plugin. A aplicação não cria histórico persistente, não faz upload e não inclui servidor, OCR, autenticação ou consultas bancárias. Não usar comprovativos reais nos testes. Ficheiros muito grandes e fornecedores remotos devem ser validados em Android antes de alargar a demonstração; o selector pode materializar os bytes em memória.

## Resposta de sucesso (versão provisória 1)

```json
{
  "id": "demo-1796032800000000-1",
  "analysedAt": "2026-11-30T10:00:00.000Z",
  "fileName": "comprovativo-ficticio.txt",
  "size": 128,
  "format": "TXT",
  "simulated": true,
  "result": "unverified",
  "issuer": null,
  "amount": null,
  "date": null,
  "beneficiary": null,
  "reference": null,
  "reasons": []
}
```

- `id`: identificador opaco; o prefixo `demo-` identifica esta implementação local. Não é um identificador bancário.
- `analysedAt`: instante UTC em ISO 8601. A interface apresenta a data em Angola (UTC+1).
- `fileName`, `size`, `format`: metadados da selecção, não dados extraídos. `format` é a extensão em maiúsculas ou `Ficheiro` se não houver extensão.
- `simulated`: sempre `true` neste serviço. A interface indica «Resultado simulado» em todos os resultados desta primeira versão.
- `result`: esta implementação só emite `unverified`, apresentado como «Comprovativo recebido» / «não verificado». Não significa autenticação, análise de autenticidade ou confirmação de dinheiro recebido.
- `issuer`, `amount`, `date`, `beneficiary`, `reference`: sempre `null` no mock, porque não há extracção. Quando houver API: montantes em cêntimos inteiros; datas de operação no formato `YYYY-MM-DD`; moeda a acordar (a web usa AOA).
- `reasons`: lista vazia no mock. Os estados `clear`, `irregular` e `inconclusive` existentes no modelo web exigirão tratamento explícito no modelo e na interface mobile antes de usar uma API que os emita.

## Falha e cancelamento

- Cancelar o selector resolve `ReceiptPicker.pick()` com `null`; mantém a selecção anterior e mostra uma mensagem. Não inicia análise.
- Erro do selector apresenta uma mensagem e «Tentar novamente», que volta a abrir o selector.
- Falha da análise lança `AnalysisException` com mensagem de apresentação. Erros inesperados recebem uma mensagem genérica na interface; detalhes técnicos não são expostos.
- «Tentar novamente» após falha da análise conserva o ficheiro e repete o serviço. Não há repetição automática nem consumo de créditos.
- `TCHEKA_FAIL_FIRST=true` faz o mock falhar uma vez por arranque completo da aplicação; a tentativa seguinte tem sucesso. Não depende do nome ou conteúdo do ficheiro.
- Acções simultâneas são bloqueadas durante selecção/análise. Respostas tardias após descarte do controller são ignoradas.

## Integração futura

Implementar outro `AnalysisService` e injectá-lo em `lib/main.dart`. Acordar endpoints, upload multipart, autenticação, limites, timeouts, erros, idempotência, retenção e versão do contrato com o backend. Acrescentar parsing/validação da resposta e testes desse adaptador. Os actuais `toJson()` e exemplos documentam a forma do mock; não fingem a existência de um cliente HTTP.
