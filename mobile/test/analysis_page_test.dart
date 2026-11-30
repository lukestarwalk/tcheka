import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:tcheka_mobile/analysis/analysis_controller.dart';
import 'package:tcheka_mobile/app.dart';
import 'package:tcheka_mobile/domain/receipt.dart';
import 'package:tcheka_mobile/services/mock_analysis_service.dart';

import 'support.dart';

Finder buttonNamed(String label) => find.ancestor(
  of: find.text(label),
  matching: find.byWidgetPredicate((widget) => widget is ButtonStyleButton),
);

Future<void> tapLabel(WidgetTester tester, String label) async {
  final finder = buttonNamed(label);
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pump();
}

void main() {
  testWidgets(
    'complete mobile flow: cancel, select, loading, failure, retry, result and start again',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      ReceiptFile? next;
      final flow = AnalysisController(
        picker: FakePicker(() async => next),
        service: MockAnalysisService(
          delay: const Duration(seconds: 2),
          failFirstAttempt: true,
        ),
      );
      await tester.pumpWidget(TchekaApp(controller: flow));
      expect(
        tester
            .widget<FilledButton>(buttonNamed('Analisar comprovativo'))
            .onPressed,
        isNull,
      );
      await tapLabel(tester, 'Escolher comprovativo');
      expect(find.textContaining('Selecção cancelada'), findsOneWidget);
      next = fictionalFile();
      await tapLabel(tester, 'Escolher comprovativo');
      expect(find.text('comprovativo-ficticio.txt'), findsOneWidget);
      await tapLabel(tester, 'Analisar comprovativo');
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      expect(
        tester
            .widget<OutlinedButton>(buttonNamed('Substituir comprovativo'))
            .onPressed,
        isNull,
      );
      await tester.pump(const Duration(seconds: 2));
      expect(find.textContaining('Falha simulada'), findsOneWidget);
      await tapLabel(tester, 'Tentar novamente');
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
      await tester.pump(const Duration(seconds: 2));
      await tester.pumpAndSettle();
      expect(find.text('Resultado simulado'), findsOneWidget);
      expect(find.text('Comprovativo recebido'), findsOneWidget);
      expect(find.textContaining('Estado: não verificado'), findsOneWidget);
      expect(find.text('comprovativo-ficticio.txt'), findsOneWidget);
      await tapLabel(tester, 'Analisar outro comprovativo');
      expect(find.text('Resultado simulado'), findsNothing);
      expect(flow.file, isNull);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'narrow screen and large text keep selection, cancellation and result usable',
    (tester) async {
      tester.view.physicalSize = const Size(320, 640);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final longName =
          'comprovativo-ficticio-com-nome-muito-longo-para-revisao-mobile.txt';
      ReceiptFile? next = fictionalFile(longName);
      final flow = AnalysisController(
        picker: FakePicker(() async => next),
        service: MockAnalysisService(delay: const Duration(milliseconds: 10)),
      );
      await tester.pumpWidget(TchekaApp(controller: flow));
      await tapLabel(tester, 'Escolher comprovativo');
      next = null;
      await tapLabel(tester, 'Substituir comprovativo');
      expect(find.textContaining('anterior foi mantido'), findsOneWidget);
      expect(find.text(longName), findsOneWidget);
      await tapLabel(tester, 'Analisar comprovativo');
      await tester.pumpAndSettle();
      expect(find.text('Resultado simulado'), findsOneWidget);
      await tapLabel(tester, 'Analisar outro comprovativo');
      expect(tester.takeException(), isNull);
    },
  );
}
