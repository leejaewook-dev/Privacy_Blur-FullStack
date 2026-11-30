import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';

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
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(job.fileName,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: Colors.grey.shade600, fontSize: 13)),
              const SizedBox(height: 6),
              Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Text('${(job.progress * 100).round()}',
                    style: const TextStyle(fontSize: 44, fontWeight: FontWeight.w800, height: 1)),
                const Padding(
                  padding: EdgeInsets.only(bottom: 6, left: 2),
                  child: Text('%', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                ),
                const Spacer(),
                if (!failed && !job.isDone)
                  Text(job.stage.label,
                      style: const TextStyle(color: AppColors.primary, fontWeight: FontWeight.w600)),
              ]),
              const SizedBox(height: 14),
              ClipRRect(
                borderRadius: BorderRadius.circular(8),
                child: LinearProgressIndicator(
                  value: job.progress,
                  minHeight: 10,
                  color: failed ? AppColors.warn : AppColors.primary,
                  backgroundColor: AppColors.primary.withValues(alpha: 0.1),
                ),
              ),
            ]),
          ),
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
