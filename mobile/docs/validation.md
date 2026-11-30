# Validação da entrega 2

Executada em 30/11/2026. SDK oficial Flutter **3.50.1**, tag `3.50.1`, revisão `ae9b586f34a8443573f82ef57c3bf914a908cbf7`; Dart **3.14.0**. O SDK foi preparado temporariamente em `/tmp/tcheka-flutter-sdk`, com cache Pub em `/tmp/tcheka-pub-cache`. Não foi instalado globalmente nem adicionado ao PATH do utilizador.

## Verificado

- `flutter pub get`: dependências resolvidas; `pubspec.lock` incluído para reprodução.
- `dart format lib test`: código formatado.
- `flutter analyze`: **No issues found**.
- `flutter test`: **8 testes passam**, incluindo 6 de controller/serviço e 2 de widgets.
- Cobertura comportamental: cancelar a primeira selecção; cancelar substituição sem perder o anterior; falha do selector e repetição; falha simulada seguida de sucesso; erro inesperado; impossibilidade de analisar sem ficheiro; bloqueio de cliques concorrentes; ignorar respostas após `dispose`; resultado explicitamente simulado; reiniciar o fluxo.
- Layouts de widgets em 390 × 844 e 320 × 640, o segundo com texto a 200% e nome de ficheiro comprido. Foi detectado e corrigido um overflow da marca antes da passagem final.
- Inspecção de renders dos widgets Flutter dos estados inicial, falha e resultado, a 390 × 844, com Roboto e Material Icons do SDK. São renders do runner de testes em Linux, não capturas de Android; não validam o selector nativo.
- O mock não lê `ReceiptFile.openRead`; os testes usam um stream que falharia se fosse aberto.
- Ficheiros Android gerados por `flutter create --platforms=android --org=com.tcheka --project-name=tcheka_mobile --empty --no-pub`. Nome da aplicação e ícone vectorial adaptados ao Tcheka; XML validado sintacticamente.
- Apenas o ficheiro inteiramente fictício em `test/fixtures/` e metadados fictícios foram usados nos ensaios.

O Flutter 3.50 usa o pacote oficial `material_ui` para os componentes Material e respectivas localizações. O código acompanha essa API, conforme o template desta versão e a [documentação de migração](https://docs.flutter.dev/release/breaking-changes/material-ui-and-cupertino-ui).

## Por validar em Android

`adb devices -l` não listou qualquer dispositivo. `flutter doctor -v` encontrou apenas Linux desktop; o caminho `/usr/lib/android-sdk` contém ADB, mas faltam `cmdline-tools`, plataformas/build tools, emulador e um JDK utilizável. Não foi instalado o toolchain Android completo nesta tarefa.

Assim, **não foi executado um APK nem validado o fluxo num emulador/dispositivo Android**. O build Gradle/APK, o selector de documentos nativo, o botão Voltar do sistema, interrupções da actividade, TalkBack, a cache do plugin e o comportamento com ficheiros grandes/fornecedores remotos ficam por validar. A análise estática e os testes de widgets não substituem estes ensaios.

Usar o roteiro e os comandos de [`../README.md`](../README.md) num Android configurado, incluindo o ensaio `TCHEKA_FAIL_FIRST=true`. Não usar dados bancários reais.

## Repetir neste computador

Enquanto os directórios temporários existirem, numa sessão de terminal:

```sh
export PATH="/tmp/tcheka-flutter-sdk/bin:$PATH"
export PUB_CACHE="/tmp/tcheka-pub-cache"
cd mobile  # a partir da raiz do repositório
flutter analyze
flutter test
```

`flutter doctor` pode avisar que este SDK está num canal desconhecido porque foi obtido directamente pela tag de release. A revisão e a versão indicadas acima identificam o SDK exacto usado. Para trabalho continuado, instalar o Flutter stable e o toolchain Android num local permanente. Nenhum SDK, cache ou segredo é versionado.
