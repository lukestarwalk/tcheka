# Estado do backend

Situação a 10/12/2026, com base na auditoria do backend.

## Provas

| Verificação | Resultado |
|---|---|
| `ruff check` / `ruff format --check` | Passam |
| `pytest` com Postgres | 219 passam, 3 saltados (OCR, sem Tesseract local), 0 falhas |
| `alembic upgrade head` numa BD limpa + `alembic check` | Sem diferenças entre modelos e migrações |
| `scripts/eval_samples.py` (45 sintéticos) | PDF: 25/25 adulterados apanhados, 0/5 falsos positivos; 15 JPEG saltados (sem OCR) |
| Teste à mão com API e worker | Registo, login, upload `202`, worker, resultado, registo em PDF, histórico e `DELETE` a funcionar |
| `docker compose build` | Não verificado (Docker não instalado na máquina de desenvolvimento) |

## Feito

- Autenticação: registo de comerciante, login com JWT de 15 min, refresh token rotativo em cookie httpOnly, logout, `GET /v1/me`, perfis `owner`/`operator`/`admin`, rate limit, `audit_log`, CORS.
- Operadores e contas de recebimento (IBAN validado, guardado em HMAC e mascarado).
- Admin criado por `python -m app.cli create-admin`.
- Upload (`POST /v1/verifications`): magic bytes, tamanho, páginas, píxeis; PDF cifrado ou com JavaScript/ficheiros embutidos rejeitado com `422`.
- Fila na tabela `jobs` com `SKIP LOCKED`, tentativas com backoff, recuperação de jobs presos e retenção de ficheiros (`python -m app.worker`).
- Histórico paginado com filtros, detalhe com razões, `DELETE`, registo em PDF, mapa ELA, alertas.
- Extracção: texto do PDF com posições (ignorando texto escondido), renderização, OCR com Tesseract `por`, QR.
- Templates YAML por banco: formato, validação, detecção e parsing (só um banco fictício de testes).
- Validações: IBAN (mod-97), banco do IBAN vs comprovativo, beneficiário e valor esperado, referência, valor + comissão = total, datas.
- Forense: metadados de PDF e imagem, estrutura do PDF (actualizações incrementais, texto tapado ou sobreposto), fontes em PDF, assinatura digital com pyHanko, ELA (qualidade estimada, mapas multi-qualidade, z-score por campo, regiões rectangulares, mapa de calor), QR TCK1 assinado.
- Motor de risco: `config/rules.yaml` versão 0.1, regras duras, noisy-OR, níveis e razões em português.
- Anti-reutilização: `file_sha256`, `phash`, `ref_hmac`, `tx_hmac`; reutilização noutro comerciante sem o identificar; reenvio no mesmo comerciante; pHash próximo com dados diferentes; alertas.
- Denúncias, reputação de IBAN (decaimento, comerciantes distintos, fiabilidade), contestações do comerciante e públicas, decisão do admin com recálculo e auditoria.
- Dados pessoais: campos minimizados (IBAN em HMAC e mascarado, referência só com os últimos 4, nomes só com iniciais), logs com máscara.
- Scripts: `make_samples`, `eval_samples`, `eval_ocr`, `make_qr_keys`.
- Dockerfile e compose com o worker; CI com ruff, `alembic check` e pytest.

## Cartões da auditoria

| Bloco | Cartão | Estado | Nota |
|---|---|---|---|
| Fundação | Definir stack | PARCIAL | Docker por provar; Caddy e produção por fazer |
| Fundação | Repositório Git e convenções | FEITO | Convenção no README |
| Fundação | Modelo de dados | FEITO | |
| Fundação | Autenticação e contas | FEITO | |
| Upload/OCR | Endpoint de upload | FEITO | |
| Upload/OCR | Motor de OCR e precisão | PARCIAL | Não testado sem Tesseract; precisão por medir |
| Upload/OCR | Extrair campos | PARCIAL | Só com o template fictício |
| Upload/OCR | Templates por banco | PARCIAL | 0 de 5 bancos reais |
| Upload/OCR | Leitura de QR | FEITO | |
| Upload/OCR | Recolher 20+ comprovativos por banco | EM FALTA | |
| Validação | IBAN angolano | FEITO | |
| Validação | Banco do IBAN vs comprovativo | PARCIAL | Tabela `banks` sem códigos BNA |
| Validação | Assinatura digital do PDF | FEITO | Faltam os certificados reais dos bancos |
| Validação | Metadados | FEITO | |
| Validação | Fontes e elementos adicionados (ELA) | PARCIAL | Faltam fontes em imagem, copy-move e grelha 8×8 |
| Validação | Valor, comissão e total | FEITO | Regra do imposto por banco por confirmar |
| Validação | Formato da referência | PARCIAL | Formatos reais por confirmar |
| Validação | Motor de pontuação | FEITO | Pesos por calibrar |
| Validação | Resultado por níveis | FEITO | |
| Anti-reutilização | Registo de referências (hash) | FEITO | |
| Anti-reutilização | Alerta noutro comerciante | FEITO | |
| Anti-reutilização | Denúncia pelo comerciante | FEITO | |
| Anti-reutilização | Reputação de IBAN | FEITO | |
| Anti-reutilização | Revisão e contestação | FEITO | |
| Testes | Testar Upload/OCR | PARCIAL | Testes de OCR saltados localmente |
| Testes | Testar Validação | FEITO | |
| Testes | Testar Anti-reutilização | FEITO | |
| Testes | Conjunto de comprovativos falsos | FEITO | Só sintéticos |
| Testes | Taxa de falsos positivos/negativos | PARCIAL | Só PDF sintéticos |

## Falta

Depende de informação real:

- 20+ comprovativos reais por banco em `samples/` (fora do repositório).
- Templates dos bancos: Multicaixa Express, BAI, BFA, BIC e Atlântico.
- Lista oficial de códigos BNA para a tabela `banks`.
- Formato da referência e regra da comissão (e imposto) de cada banco.
- Certificados de confiança (`config/trust/<código>.pem`) e chaves públicas dos QR dos bancos.
- Calibração de `config/rules.yaml` e medição de falsos positivos/negativos com amostras reais.

Por implementar:

- Fontes inconsistentes em imagem: altura, linha de base, cor e franjas de subpixel (passo 5.5).
- Copy-move com ORB (5.13) e grelha 8×8 desalinhada da ELA (5.12).
- Créditos e planos (Fase 9).
- Produção: Caddy, `docker-compose.prod.yml`, utilizador não-root, backups, script de deploy, `/docs` protegido (Fase 8).

Por verificar:

- `docker compose build` e os testes de OCR numa máquina com Docker e Tesseract.

## Limitações conhecidas

- A ELA não detecta a edição quando a imagem original foi guardada a qualidade ~75, nem um remendo com o mesmo ruído do fundo.
- O pHash não distingue comprovativos diferentes do mesmo banco (o layout domina o hash). Por isso, a regra de captura editada só dispara quando a referência ou a transacção coincide e a outra não.
- O mascaramento dos logs cobre IBAN, email e telefone; nomes e referências não são registados pela aplicação, mas um traceback com o texto de um campo não seria mascarado.
