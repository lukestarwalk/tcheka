import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:tcheka_mobile/analysis/analysis_controller.dart';
import 'package:tcheka_mobile/domain/receipt.dart';
import 'package:tcheka_mobile/services/mock_analysis_service.dart';

import 'support.dart';

void main() {
  test('cancel first selection, then select and cancel replacement without losing the file', () async {
    ReceiptFile? next;
    final flow = AnalysisController(
      picker: FakePicker(() async => next),
      service: MockAnalysisService(delay: Duration.zero),
    );
    addTearDown(flow.dispose);
    await flow.select();
    expect(flow.phase, AnalysisPhase.idle);
    expect(flow.file, isNull);
    expect(flow.message, contains('cancelada'));
    next = fictionalFile();
    await flow.select();
    final previous = flow.file;
    next = null;
    await flow.select();
    expect(flow.phase, AnalysisPhase.ready);
    expect(flow.file, same(previous));
    expect(flow.message, contains('mantido'));
  });

  test('picker exception can be retried and a successful replacement clears errors', () async {
    var attempts = 0;
    final flow = AnalysisController(
      picker: FakePicker(() async {
        if (++attempts == 1) throw StateError('native picker failed');
        return fictionalFile();
      }),
      service: MockAnalysisService(delay: Duration.zero),
    );
    addTearDown(flow.dispose);
    await flow.select();
    expect(flow.failureSource, FailureSource.selection);
    expect(flow.phase, AnalysisPhase.failed);
    await flow.retry();
    expect(flow.phase, AnalysisPhase.ready);
    expect(flow.failureSource, isNull);
    expect(flow.message, isNull);
  });

  test('first analysis fails, retry keeps the file and returns an explicitly simulated result', () async {
    final fixedDate = DateTime.utc(2026, 11, 30, 10);
    final service = MockAnalysisService(
      delay: Duration.zero,
      failFirstAttempt: true,
      now: () => fixedDate,
    );
    final flow = AnalysisController(
      picker: FakePicker(() async => fictionalFile()),
      service: service,
    );
    addTearDown(flow.dispose);
    await flow.analyse();
    expect(flow.phase, AnalysisPhase.idle);
    await flow.select();
    final file = flow.file;
    await flow.analyse();
    expect(flow.phase, AnalysisPhase.failed);
    expect(flow.failureSource, FailureSource.analysis);
    expect(flow.result, isNull);
    await flow.retry();
    expect(flow.phase, AnalysisPhase.completed);
    expect(flow.file, same(file));
    expect(flow.result!.toJson(), {
      'id': 'demo-${fixedDate.microsecondsSinceEpoch}-2',
      'analysedAt': '2026-11-30T10:00:00.000Z',
      'fileName': 'comprovativo-ficticio.txt',
      'size': 128,
      'format': 'TXT',
      'simulated': true,
      'result': 'unverified',
      'issuer': null,
      'amount': null,
      'date': null,
      'beneficiary': null,
      'reference': null,
      'reasons': <String>[],
    });
    flow.reset();
    expect(flow.phase, AnalysisPhase.idle);
    expect(flow.file, isNull);
    expect(flow.result, isNull);
  });

  test(
    'repeated taps cannot open another picker or start concurrent analyses',
    () async {
      final selection = Completer<ReceiptFile?>();
      var picks = 0;
      final service = PendingAnalysis();
      final flow = AnalysisController(
        picker: FakePicker(() {
          picks++;
          return selection.future;
        }),
        service: service,
      );
      addTearDown(flow.dispose);
      final pendingSelection = flow.select();
      await flow.select();
      expect(picks, 1);
      expect(flow.phase, AnalysisPhase.selecting);
      selection.complete(fictionalFile());
      await pendingSelection;
      final pendingAnalysis = flow.analyse();
      await flow.analyse();
      await flow.select();
      flow.reset();
      expect(service.calls, 1);
      expect(picks, 1);
      expect(flow.phase, AnalysisPhase.analysing);
      service.completion.completeError(
        StateError('unexpected transport error'),
      );
      await pendingAnalysis;
      expect(flow.phase, AnalysisPhase.failed);
      expect(
        flow.message,
        'Não foi possível concluir a análise. Tente novamente.',
      );
    },
  );

  test('selection completion after disposal is ignored', () async {
    final pending = Completer<ReceiptFile?>();
    final flow = AnalysisController(
      picker: FakePicker(() => pending.future),
      service: MockAnalysisService(delay: Duration.zero),
    );
    final operation = flow.select();
    flow.dispose();
    pending.complete(fictionalFile());
    await operation;
    expect(flow.file, isNull);
  });

  test('analysis completion after disposal is ignored', () async {
    final service = PendingAnalysis();
    final flow = AnalysisController(
      picker: FakePicker(() async => fictionalFile()),
      service: service,
    );
    await flow.select();
    final operation = flow.analyse();
    flow.dispose();
    service.completion.complete(
      await MockAnalysisService(delay: Duration.zero).analyse(fictionalFile()),
    );
    await operation;
    expect(flow.result, isNull);
  });
}
