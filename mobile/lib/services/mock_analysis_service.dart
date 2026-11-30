import '../domain/receipt.dart';
import 'analysis_service.dart';

/// Local-only demonstration. No OCR, bank checks, disk writes or network calls.
class MockAnalysisService implements AnalysisService {
  MockAnalysisService({
    this.delay = const Duration(seconds: 2),
    this.failFirstAttempt = false,
    DateTime Function()? now,
  }) : _now = now ?? DateTime.now;

  final Duration delay;
  final bool failFirstAttempt;
  final DateTime Function() _now;
  int _attempts = 0;

  @override
  Future<AnalysisResult> analyse(ReceiptFile file) async {
    final attempt = ++_attempts;
    await Future<void>.delayed(delay);
    if (failFirstAttempt && attempt == 1) {
      throw const AnalysisException(
        'Falha simulada. O comprovativo continua seleccionado. Tente novamente.',
      );
    }
    final at = _now().toUtc();
    final dot = file.name.lastIndexOf('.');
    return AnalysisResult(
      id: 'demo-${at.microsecondsSinceEpoch}-$attempt',
      analysedAt: at,
      fileName: file.name,
      size: file.size,
      format: dot > 0 && dot < file.name.length - 1
          ? file.name.substring(dot + 1).toUpperCase()
          : 'Ficheiro',
      simulated: true,
    );
  }
}
