# Tcheka mobile — entrega 2

Primeiro fluxo Flutter: **escolher comprovativo → analisar → consultar resultado simulado**. Android é o único alvo gerado nesta entrega. Usa a paleta Solar Glass da web (`#FFD43B`, `#FF7900`, `#232323`, `#F5F5F7`), disposição numa coluna, controlos táctis e textos em português de Angola.

## Rever primeiro

1. [`lib/analysis/analysis_controller.dart`](lib/analysis/analysis_controller.dart): estados, cancelamento, falhas, repetição e protecção contra acções simultâneas/respostas tardias.
2. [`lib/services/mock_analysis_service.dart`](lib/services/mock_analysis_service.dart) e [`docs/analysis-contract.md`](docs/analysis-contract.md): separação do serviço, limitações e contrato provisório.
3. [`lib/analysis/analysis_page.dart`](lib/analysis/analysis_page.dart) e [`lib/app.dart`](lib/app.dart): fluxo e identidade visual.
4. [`test/`](test/): testes de comportamento e do fluxo nos widgets.

A entrega 2 acrescenta apenas `mobile/`; a reorganização da web está no commit anterior. Não há backend, contas, pacotes, pagamentos nem histórico persistente mobile nesta fase. A web não é alterada para usar este mock.

## Executar em Android

Usar Flutter **3.50.1 stable** (Dart 3.14.0), que gerou o projecto Android, e um SDK Android com as versões pedidas pelo Gradle. Instalar o JDK compatível indicado por `flutter doctor -v` (17 ou superior compatível com o Gradle gerado). O projecto usa o mínimo Android do Flutter 3.50.1, API 24. Rever `android/app/build.gradle.kts` antes de escolher uma versão diferente do Flutter. O identificador `com.tcheka.tcheka_mobile` é provisório, para desenvolvimento.

```sh
cd mobile
flutter doctor -v
flutter pub get
flutter devices
flutter run -d ID_DO_ANDROID
```

Para criar um emulador, usar o Device Manager do Android Studio, iniciar um dispositivo virtual e confirmar que aparece em `flutter devices`. Em dispositivo físico, activar depuração USB e autorizar o computador. A aplicação aceita um ficheiro de cada vez, de qualquer formato, tal como a web.

Verificações locais:

```sh
flutter analyze
flutter test
flutter build apk --debug
```

`pubspec.lock` deve ser versionado, pois esta é uma aplicação. `android/local.properties`, caches, APKs, configuração do IDE e SDKs são locais/ignorados. Não há chaves de assinatura de produção. A configuração release gerada usa a chave de debug apenas para facilitar desenvolvimento; não é uma configuração de publicação.

## Ensaio com dados fictícios

Copiar o único documento de teste incluído para o dispositivo:

```sh
adb -s ID_DO_ANDROID push test/fixtures/comprovativo-ficticio.txt /sdcard/Download/
```

1. Abrir a aplicação; «Analisar comprovativo» está desactivado sem selecção.
2. Tocar «Escolher comprovativo» e voltar atrás no selector. A mensagem indica cancelamento; a análise continua desactivada.
3. Escolher `comprovativo-ficticio.txt` em Downloads. Conferir nome/tamanho; experimentar substituir e cancelar: a selecção anterior deve manter-se. «Remover selecção» limpa-a.
4. Escolher de novo e tocar «Analisar comprovativo». Durante dois segundos, o carregamento aparece e as acções ficam desactivadas.
5. Conferir «Resultado simulado», «Comprovativo recebido», estado não verificado e campos não identificados. Não deve afirmar autenticidade nem confirmação de pagamento.
6. Tocar «Analisar outro comprovativo» para começar de novo.

Para ensaiar a falha e a recuperação, parar a aplicação e executar:

```sh
flutter run -d ID_DO_ANDROID --dart-define=TCHEKA_FAIL_FIRST=true
```

A primeira análise falha deliberadamente. «Tentar novamente» conserva o ficheiro e conclui a segunda tentativa. Um hot reload não reinicia o contador; reiniciar completamente para repetir. Sem este parâmetro, o mock conclui normalmente. Os testes também cobrem falhas do selector e erros inesperados do serviço através de doubles.

A análise simulada não lê o conteúdo nem usa rede. O plugin nativo de selecção pode ler/cachear o ficheiro localmente; ver [contrato e limites](docs/analysis-contract.md). A selecção e o resultado em memória perdem-se ao terminar o processo. O identificador do resultado não é persistido.

## Validação desta entrega

Os resultados das verificações e as limitações do ambiente ficam registados em [`docs/validation.md`](docs/validation.md). Testes de widgets com selector injectado não substituem a validação do selector nativo num Android real.
