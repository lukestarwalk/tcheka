import 'package:file_selector/file_selector.dart';

import '../domain/receipt.dart';

abstract interface class ReceiptPicker {
  /// Null means the user cancelled; it is not a failure.
  Future<ReceiptFile?> pick();
}

class NativeReceiptPicker implements ReceiptPicker {
  @override
  Future<ReceiptFile?> pick() async {
    // As on the web, accept one file without inferring authenticity from its
    // extension. Native selection grants access only to the chosen file.
    final file = await openFile();
    if (file == null) return null;
    return ReceiptFile(
      name: file.name,
      size: await file.length(),
      mimeType: file.mimeType,
      openRead: () => file.openRead(),
    );
  }
}
