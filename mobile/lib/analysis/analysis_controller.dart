import 'package:flutter/foundation.dart';

import '../domain/receipt.dart';
import '../services/analysis_service.dart';
import '../services/receipt_picker.dart';

enum AnalysisPhase { idle, selecting, ready, analysing, completed, failed }

enum FailureSource { selection, analysis }

class AnalysisController extends ChangeNotifier {
  AnalysisController({required this._picker, required this._service});

  final ReceiptPicker _picker;
  final AnalysisService _service;
  AnalysisPhase _phase = AnalysisPhase.idle;
  ReceiptFile? _file;
  AnalysisResult? _result;
  String? _message;
  FailureSource? _failureSource;
  AnalysisPhase get phase => _phase;
  ReceiptFile? get file => _file;
  AnalysisResult? get result => _result;
  String? get message => _message;
  FailureSource? get failureSource => _failureSource;
  bool _disposed = false;
  bool get busy =>
      _phase == AnalysisPhase.selecting || _phase == AnalysisPhase.analysing;

  Future<void> select() async {
    if (busy || _disposed) return;
    final previousPhase = _phase;
    final previousFailure = _failureSource;
    _phase = AnalysisPhase.selecting;
    _message = null;
    notifyListeners();
    try {
      final selected = await _picker.pick();
      if (_disposed) return;
      if (selected == null) {
        _phase = previousPhase;
        _failureSource = previousFailure;
        _message = _file == null
            ? 'Selecção cancelada. Pode escolher um comprovativo quando quiser.'
            : 'Selecção cancelada. O comprovativo anterior foi mantido.';
      } else {
        _file = selected;
        _result = null;
        _failureSource = null;
        _phase = AnalysisPhase.ready;
      }
    } catch (_) {
      if (_disposed) return;
      _phase = AnalysisPhase.failed;
      _failureSource = FailureSource.selection;
      _message =
          'Não foi possível abrir o ficheiro. Tente seleccioná-lo novamente.';
    }
    notifyListeners();
  }

  Future<void> analyse() async {
    if (busy ||
        _disposed ||
        _file == null ||
        _phase == AnalysisPhase.completed) {
      return;
    }
    final selected = _file!;
    _phase = AnalysisPhase.analysing;
    _result = null;
    _message = null;
    _failureSource = null;
    notifyListeners();
    try {
      final response = await _service.analyse(selected);
      if (_disposed) return;
      _result = response;
      _phase = AnalysisPhase.completed;
    } catch (error) {
      if (_disposed) return;
      _phase = AnalysisPhase.failed;
      _failureSource = FailureSource.analysis;
      _message = error is AnalysisException
          ? error.message
          : 'Não foi possível concluir a análise. Tente novamente.';
    }
    notifyListeners();
  }

  Future<void> retry() =>
      _failureSource == FailureSource.selection ? select() : analyse();

  void reset() {
    if (busy || _disposed) return;
    _file = null;
    _result = null;
    _message = null;
    _failureSource = null;
    _phase = AnalysisPhase.idle;
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
