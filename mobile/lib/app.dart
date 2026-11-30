import 'package:material_ui/material_ui.dart';

import 'analysis/analysis_controller.dart';
import 'analysis/analysis_page.dart';

class TchekaApp extends StatelessWidget {
  const TchekaApp({super.key, required this.controller});

  /// Ownership is transferred to AnalysisPage, which disposes the controller.
  final AnalysisController controller;

  @override
  Widget build(BuildContext context) {
    const ink = Color(0xFF232323);
    return MaterialApp(
      title: 'Tcheka',
      debugShowCheckedModeBanner: false,
      locale: const Locale('pt', 'AO'),
      supportedLocales: const [Locale('pt', 'AO')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: const Color(0xFFF5F5F7),
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFFFFD43B),
          primary: ink,
          onPrimary: Colors.white,
          surface: Colors.white,
        ),
        textTheme: const TextTheme(
          headlineMedium: TextStyle(
            fontSize: 30,
            fontWeight: FontWeight.w700,
            color: ink,
            letterSpacing: -1,
          ),
          titleLarge: TextStyle(
            fontSize: 21,
            fontWeight: FontWeight.w600,
            color: ink,
          ),
          bodyLarge: TextStyle(fontSize: 16, height: 1.5, color: ink),
          bodyMedium: TextStyle(
            fontSize: 14,
            height: 1.5,
            color: Color(0xFF626262),
          ),
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            minimumSize: const Size.fromHeight(52),
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(
          style: OutlinedButton.styleFrom(
            minimumSize: const Size.fromHeight(52),
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(16),
            ),
          ),
        ),
      ),
      home: AnalysisPage(controller: controller),
    );
  }
}
