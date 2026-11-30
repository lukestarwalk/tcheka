import '../domain/receipt.dart';

abstract interface class AnalysisService {
  Future<AnalysisResult> analyse(ReceiptFile file);
}

class AnalysisException implements Exception {
  const AnalysisException(this.message);
  final String message;
}
