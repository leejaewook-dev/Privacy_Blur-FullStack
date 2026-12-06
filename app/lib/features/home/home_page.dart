import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_animate/flutter_animate.dart';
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

    void startJob() {
      if (!hasPeople) {
        _askRegister(context);
        return;
      }
      context.push(Routes.jobNew);
    }

    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        body: RefreshIndicator(
          edgeOffset: 120,
          onRefresh: () async {
            ref.invalidate(peopleProvider);
            await ref.read(jobsProvider.notifier).refresh();
          },
          child: CustomScrollView(
            physics: const AlwaysScrollableScrollPhysics(),
            slivers: [
              SliverToBoxAdapter(child: _Hero(people: people, onStart: startJob)),
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(20, 20, 20, 40),
                sliver: SliverList.list(children: [
                  if (Env.useMock) ...[
                    const InfoBanner(text: '서버 연결 전 미리보기 모드예요. 처리 결과는 예시 데이터로 보여줘요.'),
                    const SizedBox(height: 16),
                  ],
                  Row(children: [
                    Expanded(
                      child: _QuickTile(
                        icon: Icons.videocam_rounded,
                        title: '촬영하며\n미리보기',
                        colors: const [Color(0xFF06B6D4), Color(0xFF3B82F6)],
                        onTap: () => context.push(Routes.camera),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: _QuickTile(
                        icon: Icons.face_retouching_natural,
                        title: hasPeople ? '등록한\n사람 관리' : '내 얼굴\n등록하기',
                        colors: const [Color(0xFFEC4899), AppColors.violet],
                        onTap: () => context.push(hasPeople ? Routes.people : Routes.personNew),
                      ),
                    ),
                  ]).animate().fadeIn(delay: 150.ms, duration: 400.ms).slideY(begin: 0.15, curve: Curves.easeOutCubic),
                  const SizedBox(height: 28),
                  Row(children: [
                    const Text('최근 작업', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
                    const SizedBox(width: 8),
                    if (jobs.value?.isNotEmpty ?? false)
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                        decoration: BoxDecoration(
                          color: AppColors.primary.withValues(alpha: 0.1),
                          borderRadius: BorderRadius.circular(10),
                        ),
                        child: Text('${jobs.value!.length}',
                            style: const TextStyle(
                                color: AppColors.primary, fontWeight: FontWeight.w700, fontSize: 12)),
                      ),
                    const Spacer(),
                    if (jobs.isLoading && jobs.hasValue)
                      const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                  ]).animate().fadeIn(delay: 250.ms, duration: 400.ms),
                  const SizedBox(height: 12),
                  jobs.when(
                    data: (list) => list.isEmpty
                        ? const _EmptyJobs()
                        : Column(children: [
                            for (var i = 0; i < list.length; i++)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 10),
                                child: _JobTile(job: list[i])
                                    .animate()
                                    .fadeIn(delay: (300 + 60 * i.clamp(0, 6)).ms, duration: 350.ms)
                                    .slideY(begin: 0.12, curve: Curves.easeOutCubic),
                              ),
                          ]),
                    loading: () => const Padding(
                      padding: EdgeInsets.all(32),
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
                ]),
              ),
            ],
          ),
        ),
      ),
    );
  }

  void _askRegister(BuildContext context) {
    showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        icon: const Icon(Icons.face_unlock_outlined, size: 36, color: AppColors.primary),
        title: const Text('먼저 얼굴을 등록해 주세요'),
        content: const Text('등록한 사람은 가리지 않고 그대로 둬요.\n얼굴 스캔 한 번이면 충분해요.',
            textAlign: TextAlign.center),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('나중에')),
          FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size(0, 42)),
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

/// 상단 그라데이션 영역: 로고·서버 버튼·핵심 문구·주요 버튼·등록자 요약.
class _Hero extends StatelessWidget {
  const _Hero({required this.people, required this.onStart});
  final AsyncValue<List<Person>> people;
  final VoidCallback onStart;

  @override
  Widget build(BuildContext context) {
    final list = people.value ?? const <Person>[];
    final top = MediaQuery.paddingOf(context).top;
    return Container(
      decoration: const BoxDecoration(
        gradient: AppColors.hero,
        borderRadius: BorderRadius.vertical(bottom: Radius.circular(32)),
      ),
      padding: EdgeInsets.fromLTRB(20, top + 10, 12, 22),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Image.asset('assets/brand/logo_mark.png', width: 30, height: 30),
          const SizedBox(width: 10),
          const Text('PrivacyBlur',
              style: TextStyle(color: Colors.white, fontSize: 19, fontWeight: FontWeight.w800)),
          const Spacer(),
          if (!Env.useMock)
            IconButton(
              tooltip: '서버 주소',
              onPressed: () => showServerSettings(context),
              icon: const Icon(Icons.dns_outlined, color: Colors.white),
            ),
        ]),
        const SizedBox(height: 22),
        Padding(
          padding: const EdgeInsets.only(right: 8),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text(
              '내 얼굴은 그대로,\n다른 사람만 가상 얼굴로',
              style: TextStyle(
                  color: Colors.white, fontSize: 26, height: 1.3, fontWeight: FontWeight.w800, letterSpacing: -0.5),
            ).animate().fadeIn(duration: 500.ms).slideX(begin: -0.04),
            const SizedBox(height: 8),
            Text(
              '영상 속 촬영에 동의하지 않은 사람의 얼굴을 AI가 찾아\n실존하지 않는 얼굴로 바꿔 드려요.',
              style: TextStyle(color: Colors.white.withValues(alpha: 0.75), fontSize: 14, height: 1.45),
            ).animate().fadeIn(delay: 100.ms, duration: 500.ms),
            const SizedBox(height: 20),
            _WhiteButton(onTap: onStart)
                .animate()
                .fadeIn(delay: 180.ms, duration: 450.ms)
                .scaleXY(begin: 0.96, curve: Curves.easeOutBack),
            const SizedBox(height: 14),
            _PeopleStrip(people: list),
          ]),
        ),
      ]),
    );
  }
}

class _WhiteButton extends StatelessWidget {
  const _WhiteButton({required this.onTap});
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: Colors.white,
        borderRadius: BorderRadius.circular(18),
        elevation: 0,
        child: InkWell(
          borderRadius: BorderRadius.circular(18),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
            child: Row(children: [
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(gradient: AppColors.brand, borderRadius: BorderRadius.circular(12)),
                child: const Icon(Icons.video_library_rounded, color: Colors.white, size: 22),
              ),
              const SizedBox(width: 14),
              const Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('영상 골라서 보호하기',
                      style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: AppColors.ink)),
                  SizedBox(height: 2),
                  Text('갤러리에서 영상을 고르면 바로 시작해요',
                      style: TextStyle(fontSize: 12.5, color: AppColors.sub)),
                ]),
              ),
              const Icon(Icons.arrow_forward_rounded, color: AppColors.primary),
            ]),
          ),
        ),
      );
}

class _PeopleStrip extends StatelessWidget {
  const _PeopleStrip({required this.people});
  final List<Person> people;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: () => context.push(people.isEmpty ? Routes.personNew : Routes.people),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: Colors.white.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.white.withValues(alpha: 0.16)),
        ),
        child: Row(children: [
          if (people.isEmpty)
            const Icon(Icons.person_add_alt_1_rounded, color: Colors.white, size: 20)
          else
            SizedBox(
              width: 24.0 + (people.length.clamp(1, 4) - 1) * 16,
              height: 26,
              child: Stack(children: [
                for (var i = 0; i < people.length.clamp(0, 4); i++)
                  Positioned(
                    left: i * 16.0,
                    child: CircleAvatar(
                      radius: 13,
                      backgroundColor: Colors.white,
                      child: PersonAvatar(people[i], radius: 11.5),
                    ),
                  ),
              ]),
            ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              people.isEmpty ? '아직 등록한 사람이 없어요 · 얼굴 등록하기' : '그대로 둘 사람 ${people.length}명 · ${people.map((e) => e.name).join(', ')}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Colors.white, fontSize: 13, fontWeight: FontWeight.w600),
            ),
          ),
          const Icon(Icons.chevron_right_rounded, color: Colors.white70),
        ]),
      ),
    );
  }
}

class _QuickTile extends StatelessWidget {
  const _QuickTile({required this.icon, required this.title, required this.colors, required this.onTap});
  final IconData icon;
  final String title;
  final List<Color> colors;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Container(
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(22),
          boxShadow: AppColors.soft(),
        ),
        child: Material(
          type: MaterialType.transparency,
          child: InkWell(
            borderRadius: BorderRadius.circular(22),
            onTap: onTap,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(
                    gradient: LinearGradient(colors: colors, begin: Alignment.topLeft, end: Alignment.bottomRight),
                    borderRadius: BorderRadius.circular(14),
                    boxShadow: [
                      BoxShadow(color: colors.last.withValues(alpha: 0.35), blurRadius: 12, offset: const Offset(0, 6)),
                    ],
                  ),
                  child: Icon(icon, color: Colors.white),
                ),
                const SizedBox(height: 14),
                Text(title, style: const TextStyle(fontSize: 15, height: 1.3, fontWeight: FontWeight.w700)),
              ]),
            ),
          ),
        ),
      );
}

class _JobTile extends ConsumerWidget {
  const _JobTile({required this.job});
  final Job job;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Container(
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(20),
        boxShadow: AppColors.soft(0.8),
      ),
      child: Material(
        type: MaterialType.transparency,
        child: InkWell(
          borderRadius: BorderRadius.circular(20),
          onTap: () => context.push(job.isDone ? Routes.result(job.id) : Routes.job(job.id)),
          onLongPress: () => _confirmDelete(context, ref),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(children: [
              Container(
                width: 52,
                height: 52,
                decoration: BoxDecoration(
                  color: AppColors.navy,
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Stack(alignment: Alignment.center, children: [
                  Icon(job.options.faceMode.icon, color: Colors.white.withValues(alpha: 0.9)),
                  if (job.status == JobStatus.processing)
                    SizedBox(
                      width: 52,
                      height: 52,
                      child: CircularProgressIndicator(
                        value: job.progress,
                        strokeWidth: 3,
                        color: AppColors.violet,
                        backgroundColor: Colors.white12,
                      ),
                    ),
                ]),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(job.fileName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 4),
                  Text(
                    '${formatDate(job.createdAt)} · ${formatMs(job.durationMs)} · ${job.options.faceMode.label}',
                    style: const TextStyle(fontSize: 12.5, color: AppColors.sub),
                  ),
                ]),
              ),
              const SizedBox(width: 8),
              StatusChip(job),
            ]),
          ),
        ),
      ),
    );
  }

  Future<void> _confirmDelete(BuildContext context, WidgetRef ref) async {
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
  }
}

class _EmptyJobs extends StatelessWidget {
  const _EmptyJobs();

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(vertical: 36, horizontal: 16),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(22),
          border: Border.all(color: AppColors.line),
        ),
        child: Column(children: [
          Opacity(opacity: 0.85, child: Image.asset('assets/brand/logo_mark.png', width: 56, height: 56)),
          const SizedBox(height: 14),
          const Text('아직 처리한 영상이 없어요', style: TextStyle(fontWeight: FontWeight.w700)),
          const SizedBox(height: 4),
          const Text('위의 "영상 골라서 보호하기"로 시작해 보세요',
              style: TextStyle(fontSize: 13, color: AppColors.sub)),
        ]),
      ).animate().fadeIn(delay: 300.ms, duration: 400.ms);
}
