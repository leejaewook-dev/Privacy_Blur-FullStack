import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';
import 'stage_art.dart';

/// 처리 진행 화면. 서버 진행률을 주기적으로 조회한다.
class JobProgressPage extends ConsumerWidget {
  const JobProgressPage({super.key, required this.jobId});
  final String jobId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final job = ref.watch(jobProvider(jobId));

    ref.listen(jobProvider(jobId), (prev, next) {
      final j = next.value;
      if (j != null && j.isDone && prev?.value?.isDone != true) {
        ref.read(jobsProvider.notifier).refresh();
        context.pushReplacement(Routes.result(jobId));
      }
    });

    return Scaffold(
      appBar: AppBar(title: const Text('처리 중')),
      body: job.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(child: Text('진행 상황을 불러오지 못했어요\n$e', textAlign: TextAlign.center)),
        data: (j) => _Body(job: j),
      ),
    );
  }
}

class _Body extends StatelessWidget {
  const _Body({required this.job});
  final Job job;

  @override
  Widget build(BuildContext context) {
    final failed = job.status == JobStatus.failed;
    final current = job.stage.index;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
      children: [
        Container(
          padding: const EdgeInsets.fromLTRB(20, 28, 20, 24),
          decoration: BoxDecoration(
            gradient: AppColors.hero,
            borderRadius: BorderRadius.circular(28),
            boxShadow: [
              BoxShadow(color: AppColors.primary.withValues(alpha: 0.25), blurRadius: 24, offset: const Offset(0, 10)),
            ],
          ),
          child: Column(children: [
            TweenAnimationBuilder<double>(
              tween: Tween(end: job.progress),
              duration: const Duration(milliseconds: 700),
              curve: Curves.easeOutCubic,
              builder: (_, v, _) => Column(children: [
                // 진행 링 가운데: 지금 단계를 보여 주는 움직이는 그림
                SizedBox.square(
                  dimension: 190,
                  child: CustomPaint(
                    painter: _RingPainter(v, failed),
                    child: Center(child: StageArt(stage: job.stage, done: job.isDone, failed: failed)),
                  ),
                ),
                const SizedBox(height: 14),
                Text.rich(TextSpan(children: [
                  TextSpan(
                      text: '${(v * 100).round()}',
                      style: const TextStyle(fontSize: 40, fontWeight: FontWeight.w800, height: 1)),
                  const TextSpan(text: '%', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                ]), style: const TextStyle(color: Colors.white)),
                const SizedBox(height: 6),
                AnimatedSwitcher(
                  duration: const Duration(milliseconds: 350),
                  child: Text(
                    failed ? '처리 실패' : job.isDone ? '완료' : job.stage.label,
                    key: ValueKey('${job.stage}${job.isDone}$failed'),
                    style: TextStyle(color: Colors.white.withValues(alpha: 0.85), fontSize: 15, fontWeight: FontWeight.w700),
                  ),
                ),
              ]),
            ),
            const SizedBox(height: 16),
            Text(job.fileName,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: Colors.white.withValues(alpha: 0.7), fontSize: 13)),
          ]),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Column(children: [
              for (final s in JobStage.values)
                _StageRow(
                  stage: s,
                  skipped: job.skippedStages.contains(s),
                  state: job.isDone || s.index < current
                      ? _StageState.done
                      : s.index == current
                          ? (failed ? _StageState.failed : _StageState.running)
                          : _StageState.waiting,
                ),
            ]),
          ),
        ),
        const SizedBox(height: 12),
        if (failed)
          InfoBanner(
            text: job.errorMessage ?? '처리 중 문제가 생겼어요. 다시 시도해 주세요.',
            icon: Icons.error_outline,
            color: AppColors.warn,
          )
        else
          const InfoBanner(
            text: '화면을 나가도 처리는 계속돼요. 홈의 "최근 작업"에서 다시 볼 수 있어요.',
            icon: Icons.schedule,
          ),
      ],
    );
  }
}

enum _StageState { waiting, running, done, failed }

class _StageRow extends StatelessWidget {
  const _StageRow({required this.stage, required this.state, required this.skipped});
  final JobStage stage;
  final _StageState state;
  final bool skipped;

  @override
  Widget build(BuildContext context) {
    final Widget icon = skipped
        ? Icon(Icons.remove_circle_outline, color: Colors.grey.shade400)
        : switch (state) {
            _StageState.done => const Icon(Icons.check_circle, color: AppColors.ok),
            _StageState.running => const SizedBox(
                width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5)),
            _StageState.failed => const Icon(Icons.cancel, color: AppColors.warn),
            _StageState.waiting => Icon(Icons.circle_outlined, color: Colors.grey.shade300),
          };
    return ListTile(
      dense: true,
      leading: SizedBox(width: 24, child: Center(child: icon)),
      title: Text(
        stage.label,
        style: TextStyle(
          fontSize: 15,
          fontWeight: state == _StageState.running ? FontWeight.w700 : FontWeight.w500,
          color: skipped || state == _StageState.waiting ? Colors.grey.shade500 : Colors.black87,
        ),
      ),
      trailing: skipped
          ? Text('건너뜀', style: TextStyle(fontSize: 12, color: Colors.grey.shade500))
          : null,
    );
  }
}

/// 그라데이션 진행 링.
class _RingPainter extends CustomPainter {
  _RingPainter(this.v, this.failed);
  final double v;
  final bool failed;

  @override
  void paint(Canvas canvas, Size s) {
    const stroke = 12.0;
    final rect = Rect.fromLTWH(stroke / 2, stroke / 2, s.width - stroke, s.height - stroke);
    canvas.drawArc(rect, 0, 6.2832, false,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = stroke
          ..color = Colors.white.withValues(alpha: 0.12));
    if (v <= 0) return;
    final sweep = 6.2832 * v.clamp(0.0, 1.0);
    final paint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round
      ..shader = (failed
              ? const SweepGradient(colors: [AppColors.warn, AppColors.warn])
              : const SweepGradient(
                  startAngle: -1.5708,
                  endAngle: 4.7124,
                  colors: [Color(0xFF67E8F9), Colors.white, Color(0xFFC4B5FD)],
                ))
          .createShader(rect);
    canvas.drawArc(rect, -1.5708, sweep, false, paint);
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.v != v || old.failed != failed;
}
