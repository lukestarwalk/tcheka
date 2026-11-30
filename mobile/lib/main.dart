import 'package:material_ui/material_ui.dart';

import 'analysis/analysis_controller.dart';
import 'app.dart';
import 'services/mock_analysis_service.dart';
import 'services/receipt_picker.dart';

void main() {
  runApp(
    TchekaApp(
      controller: AnalysisController(
        picker: NativeReceiptPicker(),
        service: MockAnalysisService(
          failFirstAttempt: const bool.fromEnvironment('TCHEKA_FAIL_FIRST'),
        ),
      ),
    ),
  );
}
