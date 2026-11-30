/// A local selection. Reading is deferred to a future API adapter; the mock
/// only uses metadata and never opens or uploads the document.
class ReceiptFile {
  const ReceiptFile({
    required this.name,
    required this.size,
    required this.mimeType,
    required this.openRead,
  });

  final String name;
  final int size;
  final String? mimeType;
  final Stream<List<int>> Function() openRead;
}

/// Names and units align with frontend/src/domain.ts where applicable.
/// This is a provisional response, not an agreed HTTP API contract.
class AnalysisResult {
  const AnalysisResult({
    required this.id,
    required this.analysedAt,
    required this.fileName,
    required this.size,
    required this.format,
    required this.simulated,
    this.issuer,
    this.amount,
    this.date,
    this.beneficiary,
    this.reference,
  });

  final String id;
  final DateTime analysedAt;
  final String fileName;
  final int size;
  final String format;
  final bool simulated;
  final String? issuer;

  /// Integer cêntimos, never floating-point currency.
  final int? amount;
  final String? date;
  final String? beneficiary;
  final String? reference;

  // The first mock only acknowledges selection, without authentication claims.
  String get result => 'unverified';

  Map<String, Object?> toJson() => {
    'id': id,
    'analysedAt': analysedAt.toUtc().toIso8601String(),
    'fileName': fileName,
    'size': size,
    'format': format,
    'simulated': simulated,
    'result': result,
    'issuer': issuer,
    'amount': amount,
    'date': date,
    'beneficiary': beneficiary,
    'reference': reference,
    'reasons': <String>[],
  };
}
