import 'package:material_ui/material_ui.dart';

import '../domain/receipt.dart';
import 'analysis_controller.dart';

const _solar = Color(0xFFFFD43B);

class AnalysisPage extends StatefulWidget {
  const AnalysisPage({super.key, required this.controller});
  final AnalysisController controller;

  @override
  State<AnalysisPage> createState() => _AnalysisPageState();
}

class _AnalysisPageState extends State<AnalysisPage> {
  final _scroll = ScrollController();
  final _statusKey = GlobalKey();
  AnalysisController get flow => widget.controller;

  @override
  void initState() {
    super.initState();
    flow.addListener(_onChange);
  }

  void _onChange() {
    if (flow.phase == AnalysisPhase.completed) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _scroll.hasClients) _scroll.jumpTo(0);
      });
    } else if (flow.phase == AnalysisPhase.analysing ||
        flow.phase == AnalysisPhase.failed ||
        flow.message != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        final statusContext = _statusKey.currentContext;
        if (mounted && statusContext != null) {
          Scrollable.ensureVisible(statusContext);
        }
      });
    }
  }

  @override
  void dispose() {
    flow.removeListener(_onChange);
    flow.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: DecoratedBox(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topRight,
          end: Alignment.bottomLeft,
          colors: [Color(0xFFFFEBCD), Color(0xFFF5F5F7), Color(0xFFFFF9DF)],
        ),
      ),
      child: SafeArea(
        child: ListenableBuilder(
          listenable: flow,
          builder: (context, _) => SingleChildScrollView(
            controller: _scroll,
            padding: const EdgeInsets.all(20),
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 560),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const _Brand(),
                    const SizedBox(height: 24),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 12,
                          vertical: 7,
                        ),
                        decoration: BoxDecoration(
                          color: const Color(0xFFFFF3C4),
                          borderRadius: BorderRadius.circular(30),
                        ),
                        child: const Text(
                          'Demonstração local',
                          style: TextStyle(
                            color: Color(0xFF71541B),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text(
                      flow.result == null
                          ? 'Analisar comprovativo'
                          : 'Resultado simulado',
                      style: Theme.of(context).textTheme.headlineMedium,
                    ),
                    const SizedBox(height: 8),
                    Text(
                      flow.result == null
                          ? 'Escolha um comprovativo no seu dispositivo para experimentar o Tcheka.'
                          : 'O ficheiro foi recebido nesta demonstração. O seu conteúdo não foi analisado.',
                    ),
                    const SizedBox(height: 24),
                    _Steps(phase: flow.phase),
                    const SizedBox(height: 24),
                    if (flow.result case final result?)
                      _ResultCard(result: result, onReset: flow.reset)
                    else ...[
                      _selectionCard(context),
                      if (flow.phase == AnalysisPhase.analysing) ...[
                        const SizedBox(height: 16),
                        _Surface(
                          key: _statusKey,
                          child: Semantics(
                            liveRegion: true,
                            child: Column(
                              children: [
                                CircularProgressIndicator(
                                  semanticsLabel: 'Análise simulada em curso',
                                ),
                                SizedBox(height: 16),
                                Text(
                                  'A preparar o resultado simulado…',
                                  textAlign: TextAlign.center,
                                ),
                                SizedBox(height: 8),
                                Text(
                                  'O ficheiro permanece no dispositivo.',
                                  textAlign: TextAlign.center,
                                ),
                              ],
                            ),
                          ),
                        ),
                      ],
                      if (flow.message case final message?) ...[
                        const SizedBox(height: 16),
                        _Surface(
                          key: _statusKey,
                          child: Semantics(
                            liveRegion: true,
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.stretch,
                              children: [
                                if (flow.phase == AnalysisPhase.failed) ...[
                                  const Icon(
                                    Icons.error_outline,
                                    color: Color(0xFF9B3100),
                                    size: 30,
                                  ),
                                  const SizedBox(height: 12),
                                  Text(
                                    'Não foi possível continuar',
                                    style: Theme.of(context)
                                        .textTheme
                                        .titleLarge,
                                  ),
                                  const SizedBox(height: 8),
                                ],
                                Text(message),
                                if (flow.phase == AnalysisPhase.failed) ...[
                                  const SizedBox(height: 16),
                                  FilledButton.icon(
                                    onPressed: flow.retry,
                                    icon: const Icon(Icons.refresh),
                                    label: const Text('Tentar novamente'),
                                  ),
                                ],
                              ],
                            ),
                          ),
                        ),
                      ],
                    ],
                    const SizedBox(height: 24),
                    const _Notice(),
                    const SizedBox(height: 12),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );

  Widget _selectionCard(BuildContext context) => _Surface(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Adicionar comprovativo',
          style: Theme.of(context).textTheme.titleLarge,
        ),
        const SizedBox(height: 4),
        const Text('Qualquer formato · um ficheiro de cada vez'),
        const SizedBox(height: 20),
        if (flow.file case final file?) ...[
          Container(
            padding: const EdgeInsets.all(18),
            decoration: BoxDecoration(
              color: const Color(0xFFFFF7D9),
              borderRadius: BorderRadius.circular(18),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Icon(Icons.description_outlined, size: 36),
                ),
                const SizedBox(height: 12),
                Text(file.name, style: Theme.of(context).textTheme.bodyLarge),
                Text(_fileSize(file.size)),
              ],
            ),
          ),
          const SizedBox(height: 12),
          OutlinedButton(
            onPressed: flow.busy ? null : flow.select,
            child: const Text('Substituir comprovativo'),
          ),
          TextButton(
            onPressed: flow.busy ? null : flow.reset,
            child: const Text('Remover selecção'),
          ),
        ] else ...[
          Container(
            padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(20),
              gradient: const RadialGradient(
                colors: [Color(0xFFFFE498), Color(0xFFFFFCF2)],
                radius: 0.8,
              ),
            ),
            child: Column(
              children: [
                Container(
                  padding: const EdgeInsets.all(20),
                  decoration: BoxDecoration(
                    color: Colors.white.withValues(alpha: 0.8),
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: const Icon(
                    Icons.document_scanner_outlined,
                    size: 56,
                    color: Color(0xFF8A5000),
                  ),
                ),
                const SizedBox(height: 20),
                const Text(
                  'O primeiro passo é escolher.',
                  style: TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 6),
                const Text(
                  'Use um comprovativo fictício para testar.',
                  textAlign: TextAlign.center,
                ),
              ],
            ),
          ),
          const SizedBox(height: 16),
          OutlinedButton.icon(
            onPressed: flow.busy ? null : flow.select,
            icon: const Icon(Icons.upload_file_outlined),
            label: Text(
              flow.phase == AnalysisPhase.selecting
                  ? 'A abrir o selector…'
                  : 'Escolher comprovativo',
            ),
          ),
        ],
        const SizedBox(height: 16),
        if (flow.phase != AnalysisPhase.failed)
          FilledButton.icon(
            onPressed: flow.file != null && !flow.busy ? flow.analyse : null,
            icon: const Icon(Icons.manage_search),
            label: Text(
              flow.phase == AnalysisPhase.analysing
                  ? 'A analisar…'
                  : 'Analisar comprovativo',
            ),
          ),
      ],
    ),
  );
}

class _Brand extends StatelessWidget {
  const _Brand();

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Container(
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          color: _solar,
          borderRadius: BorderRadius.circular(13),
        ),
        child: const Icon(Icons.done_all, size: 26),
      ),
      const SizedBox(width: 9),
      const Expanded(
        child: Text.rich(
          TextSpan(
            text: 'tcheka',
            children: [
              TextSpan(
                text: '.',
                style: TextStyle(color: Color(0xFFBF5000)),
              ),
            ],
          ),
          style: TextStyle(
            fontSize: 30,
            fontWeight: FontWeight.w700,
            letterSpacing: -1.5,
            color: Color(0xFF232323),
          ),
        ),
      ),
    ],
  );
}

class _Steps extends StatelessWidget {
  const _Steps({required this.phase});
  final AnalysisPhase phase;

  @override
  Widget build(BuildContext context) {
    final current = phase == AnalysisPhase.completed
        ? 2
        : phase == AnalysisPhase.analysing
        ? 1
        : 0;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (final (index, label) in [
          'Escolher',
          'Analisar',
          'Resultado',
        ].indexed)
          Expanded(
            child: Semantics(
              label:
                  'Passo ${index + 1}: $label${index == current ? ', actual' : ''}',
              excludeSemantics: true,
              child: Column(
                children: [
                  Container(
                    padding: const EdgeInsets.all(9),
                    decoration: BoxDecoration(
                      color: index == current
                          ? _solar
                          : const Color(0xFFE8E8EB),
                      shape: BoxShape.circle,
                    ),
                    child: Text(
                      '${index + 1}',
                      style: const TextStyle(color: Color(0xFF232323)),
                    ),
                  ),
                  const SizedBox(height: 7),
                  Text(
                    label,
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontWeight: index == current
                          ? FontWeight.w600
                          : FontWeight.normal,
                    ),
                  ),
                ],
              ),
            ),
          ),
      ],
    );
  }
}

class _ResultCard extends StatelessWidget {
  const _ResultCard({required this.result, required this.onReset});
  final AnalysisResult result;
  final VoidCallback onReset;

  @override
  Widget build(BuildContext context) => _Surface(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const Align(
          alignment: Alignment.centerLeft,
          child: Icon(
            Icons.inventory_2_outlined,
            size: 42,
            color: Color(0xFF8A5000),
          ),
        ),
        const SizedBox(height: 16),
        Semantics(
          liveRegion: true,
          child: Text(
            'Comprovativo recebido',
            style: Theme.of(context).textTheme.titleLarge,
          ),
        ),
        const SizedBox(height: 8),
        const Text(
          'Estado: não verificado. Esta simulação não confirma a autenticidade do comprovativo.',
        ),
        const Divider(height: 32),
        _Detail(label: 'Ficheiro', value: result.fileName),
        _Detail(
          label: 'Formato e tamanho',
          value: '${result.format} · ${_fileSize(result.size)}',
        ),
        _Detail(
          label: 'Data do registo (Angola)',
          value: _angolaDate(result.analysedAt),
        ),
        const _Detail(
          label: 'Banco, montante e referência',
          value: 'Não identificados — sem leitura do documento',
        ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: onReset,
          child: const Text('Analisar outro comprovativo'),
        ),
      ],
    ),
  );
}

class _Detail extends StatelessWidget {
  const _Detail({required this.label, required this.value});
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 16),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(label),
        const SizedBox(height: 3),
        Text(value, style: Theme.of(context).textTheme.bodyLarge),
      ],
    ),
  );
}

class _Surface extends StatelessWidget {
  const _Surface({super.key, required this.child});
  final Widget child;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(22),
    decoration: BoxDecoration(
      color: Colors.white.withValues(alpha: 0.9),
      borderRadius: BorderRadius.circular(24),
      border: Border.all(color: Colors.white),
    ),
    child: child,
  );
}

class _Notice extends StatelessWidget {
  const _Notice();

  @override
  Widget build(BuildContext context) => const Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        'O que esta demonstração faz',
        style: TextStyle(
          fontWeight: FontWeight.w600,
          fontSize: 16,
          color: Color(0xFF232323),
        ),
      ),
      SizedBox(height: 8),
      Text(
        'Regista a selecção em memória e apresenta um resultado simulado. Não envia o comprovativo para um servidor nem mantém histórico de análises.',
      ),
      SizedBox(height: 12),
      Text(
        'A análise do comprovativo não confirma que o dinheiro entrou na conta do beneficiário.',
      ),
    ],
  );
}

String _fileSize(int size) => size < 1024
    ? '$size B'
    : size < 1024 * 1024
    ? '${(size / 1024).round()} KB'
    : '${(size / 1024 / 1024).toStringAsFixed(1).replaceAll('.', ',')} MB';

String _angolaDate(DateTime value) {
  final date = value.toUtc().add(const Duration(hours: 1));
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(date.day)}/${two(date.month)}/${date.year} às ${two(date.hour)}:${two(date.minute)}';
}
