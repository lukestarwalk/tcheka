import 'dart:async';

import 'package:tcheka_mobile/domain/receipt.dart';
import 'package:tcheka_mobile/services/analysis_service.dart';
import 'package:tcheka_mobile/services/receipt_picker.dart';

ReceiptFile fictionalFile([String name = 'comprovativo-ficticio.txt']) =>
    ReceiptFile(
      name: name,
      size: 128,
      mimeType: 'text/plain',
      openRead: () => throw StateError('The mock must not read the document'),
    );

class FakePicker implements ReceiptPicker {
  FakePicker(this.callback);
  final Future<ReceiptFile?> Function() callback;
  @override
  Future<ReceiptFile?> pick() => callback();
}

class PendingAnalysis implements AnalysisService {
  final completion = Completer<AnalysisResult>();
  int calls = 0;
  @override
  Future<AnalysisResult> analyse(ReceiptFile file) {
    calls++;
    return completion.future;
  }
}
