import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/env.dart';
import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';
import 'server_settings_dialog.dart';

class HomePage extends ConsumerWidget {
  const HomePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final people = ref.watch(peopleProvider);
    final jobs = ref.watch(jobsProvider);
    final hasPeople = people.value?.isNotEmpty ?? false;

    return Scaffold(
      appBar: AppBar(
        title: const Row(children: [
          Icon(Icons.shield_moon_outlined, color: AppColors.primary),
          SizedBox(width: 8),
          Text('PrivacyBlur'),
        ]),
        actions: [
          if (!Env.useMock)
            IconButton(
              tooltip: '서버 주소',
              icon: const Icon(Icons.dns_outlined),
              onPressed: () => showServerSettings(context),
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(peopleProvider);
          await ref.read(jobsProvider.notifier).refresh();
        },
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 32),
          children: [
            if (Env.useMock) ...[
              const InfoBanner(text: '서버 연결 전 미리보기 모드예요. 처리 결과는 예시 데이터로 보여줘요.'),
              const SizedBox(height: 12),
            ],
            _PeopleCard(people: people),
            const SizedBox(height: 12),
            _ActionCard(
              icon: Icons.video_library_outlined,
              title: '영상 골라서 가리기',
              subtitle: '등록자는 두고, 다른 사람 얼굴과 개인정보만 가려요',
              primary: true,
              onTap: () {
                if (!hasPeople) {
                  _askRegister(context);
                  return;
                }
                context.push(Routes.jobNew);
              },
            ),
            const SizedBox(height: 12),
            _ActionCard(
              icon: Icons.videocam_outlined,
              title: '촬영하며 미리보기',
              subtitle: '가려질 얼굴을 카메라 화면에서 바로 확인해요',
              onTap: () => context.push(Routes.camera),
            ),
            SectionTitle('최근 작업',
                trailing: jobs.isLoading && jobs.hasValue
                    ? const SizedBox(
                        width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2))
                    : null),
            jobs.when(
              data: (list) => list.isEmpty
                  ? const _EmptyJobs()
                  : Column(
                      children: [
                        for (final j in list) ...[
                          _JobTile(job: j),
                          const SizedBox(height: 8),
                        ],
                      ],
                    ),
              loading: () => const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: CircularProgressIndicator()),
              ),
              error: (e, _) => GestureDetector(
                onTap: () => showServerSettings(context),
                child: const InfoBanner(
                    text: '서버에 연결할 수 없어요. 눌러서 서버 주소를 확인해 주세요.',
                    icon: Icons.wifi_off,
                    color: AppColors.warn),
              ),
            ),
          ],
        ),
      ),
    );
  }

  void _askRegister(BuildContext context) {
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('먼저 얼굴을 등록해 주세요'),
        content: const Text('등록한 사람은 가리지 않고 그대로 둬요.\n본인 얼굴 3~5장이면 충분해요.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('나중에')),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 40)),
            onPressed: () {
              Navigator.pop(c);
              context.push(Routes.personNew);
            },
            child: const Text('등록하기'),
          ),
        ],
      ),
    );
  }
}

class _PeopleCard extends StatelessWidget {
  const _PeopleCard({required this.people});
  final AsyncValue<List<Person>> people;

  @override
  Widget build(BuildContext context) {
    final list = people.value ?? const <Person>[];
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: () => context.push(list.isEmpty ? Routes.personNew : Routes.people),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Row(children: [
            if (list.isEmpty)
              CircleAvatar(
                radius: 22,
                backgroundColor: AppColors.primary.withValues(alpha: 0.12),
                child: const Icon(Icons.person_add_alt_1, color: AppColors.primary),
              )
            else
              SizedBox(
                width: 22.0 * 2 + (list.length.clamp(1, 3) - 1) * 26,
                height: 44,
                child: Stack(children: [
                  for (var i = 0; i < list.length.clamp(0, 3); i++)
                    Positioned(
                      left: i * 26.0,
                      child: CircleAvatar(
                        radius: 22,
                        backgroundColor: Colors.white,
                        child: PersonAvatar(list[i], radius: 20),
                      ),
                    ),
                ]),
              ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(list.isEmpty ? '얼굴 등록하기' : '등록된 사람 ${list.length}명',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                const SizedBox(height: 2),
                Text(
                  list.isEmpty
                      ? '본인 얼굴을 등록하면 영상에서 그대로 남아요'
                      : list.map((e) => e.name).join(', '),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 13, color: Colors.grey.shade600),
                ),
              ]),
            ),
            const Icon(Icons.chevron_right),
          ]),
        ),
      ),
    );
  }
}

class _ActionCard extends StatelessWidget {
  const _ActionCard({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
    this.primary = false,
  });
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;
  final bool primary;

  @override
  Widget build(BuildContext context) {
    final fg = primary ? Colors.white : Colors.black87;
    return Material(
      color: primary ? AppColors.primary : Colors.white,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Row(children: [
            Container(
              width: 48,
              height: 48,
              decoration: BoxDecoration(
                color: primary
                    ? Colors.white.withValues(alpha: 0.18)
                    : AppColors.primary.withValues(alpha: 0.1),
                borderRadius: BorderRadius.circular(14),
              ),
              child: Icon(icon, color: primary ? Colors.white : AppColors.primary),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(title,
                    style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: fg)),
                const SizedBox(height: 3),
                Text(subtitle,
                    style: TextStyle(fontSize: 13, color: fg.withValues(alpha: 0.75))),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

class _JobTile extends ConsumerWidget {
  const _JobTile({required this.job});
  final Job job;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Card(
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        leading: Container(
          width: 44,
          height: 44,
          decoration: BoxDecoration(
            color: Colors.black87,
            borderRadius: BorderRadius.circular(10),
          ),
          child: Icon(job.options.faceMode.icon, color: Colors.white70),
        ),
        title: Text(job.fileName, maxLines: 1, overflow: TextOverflow.ellipsis),
        subtitle: Text(
          '${formatDate(job.createdAt)} · ${formatMs(job.durationMs)} · ${job.options.faceMode.label}',
          style: const TextStyle(fontSize: 12),
        ),
        trailing: StatusChip(job),
        onTap: () => context.push(job.isDone ? Routes.result(job.id) : Routes.job(job.id)),
        onLongPress: () async {
          final ok = await showDialog<bool>(
            context: context,
            builder: (c) => AlertDialog(
              title: const Text('작업을 삭제할까요?'),
              content: const Text('결과 영상과 리포트가 함께 지워져요.'),
              actions: [
                TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('취소')),
                TextButton(
                  onPressed: () => Navigator.pop(c, true),
                  child: const Text('삭제', style: TextStyle(color: AppColors.warn)),
                ),
              ],
            ),
          );
          if (ok == true) await ref.read(jobsProvider.notifier).remove(job.id);
        },
      ),
    );
  }
}

class _EmptyJobs extends StatelessWidget {
  const _EmptyJobs();

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 32, horizontal: 16),
          child: Column(children: [
            Icon(Icons.movie_filter_outlined, size: 40, color: Colors.grey.shade400),
            const SizedBox(height: 8),
            Text('아직 처리한 영상이 없어요', style: TextStyle(color: Colors.grey.shade600)),
          ]),
        ),
      );
}
