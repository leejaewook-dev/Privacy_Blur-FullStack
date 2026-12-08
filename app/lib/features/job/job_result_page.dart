import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:gallery_saver_plus/gallery_saver.dart';
import 'package:go_router/go_router.dart';
import 'package:share_plus/share_plus.dart';
import 'package:video_player/video_player.dart';

import '../../core/env.dart';
import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';
import 'video_source.dart';

/// 결과 비교·리포트·저장/공유.
class JobResultPage extends ConsumerWidget {
  const JobResultPage({super.key, required this.jobId});
  final String jobId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final job = ref.watch(jobProvider(jobId));
    return Scaffold(
      appBar: AppBar(title: const Text('결과 확인')),
      body: job.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(
          child: Text('결과를 불러오지 못했어요\n$e', textAlign: TextAlign.center),
        ),
        data: (j) => j.status == JobStatus.processing
            ? _Rerendering(job: j)
            : j.status == JobStatus.failed
            ? Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Text(
                    j.errorMessage ?? '처리하지 못했어요',
                    textAlign: TextAlign.center,
                  ),
                ),
              )
            : _ResultBody(key: ValueKey(j.resultPath), job: j),
      ),
    );
  }
}

/// 확인 필요·직접 가리기 반영 후 서버가 다시 합성하는 동안.
class _Rerendering extends StatelessWidget {
  const _Rerendering({required this.job});
  final Job job;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const CircularProgressIndicator(),
          const SizedBox(height: 16),
          Text(
            '변경 내용을 영상에 반영하는 중 ${(job.progress * 100).round()}%',
            style: const TextStyle(fontWeight: FontWeight.w600),
          ),
        ],
      ),
    ),
  );
}

enum _View { result, original, both }

class _ResultBody extends StatefulWidget {
  const _ResultBody({super.key, required this.job});
  final Job job;

  @override
  State<_ResultBody> createState() => _ResultBodyState();
}

class _ResultBodyState extends State<_ResultBody> {
  late final VideoPlayerController _result;
  late final VideoPlayerController _original;
  _View _view = _View.result;
  bool _ready = false; // 결과 영상 준비됨
  bool _origReady = false;
  bool _origFailed = false; // 원본 코덱(예: HDR HEVC)을 이 기기가 못 여는 경우
  bool _busy = false;

  Job get job => widget.job;

  @override
  void initState() {
    super.initState();
    _result = videoControllerFor(job.resultPath ?? job.originalPath);
    _original = videoControllerFor(job.originalPath);
    // 결과와 원본을 따로 준비: 원본을 못 열어도 결과는 재생된다.
    _result
        .initialize()
        .then((_) {
          _result.setLooping(true);
          if (mounted) setState(() => _ready = true);
        })
        .catchError((_) {
          if (mounted) showSnack(context, '결과 영상을 재생할 수 없어요');
        });
    _original
        .initialize()
        .then((_) {
          _original.setLooping(true);
          _original.setVolume(0);
          if (mounted) setState(() => _origReady = true);
        })
        .catchError((_) {
          if (mounted) setState(() => _origFailed = true);
        });
  }

  @override
  void dispose() {
    _result.dispose();
    _original.dispose();
    super.dispose();
  }

  Future<void> _togglePlay() async {
    if (_result.value.isPlaying) {
      await _result.pause();
      if (_origReady) await _original.pause();
    } else {
      if (_origReady) await _original.seekTo(_result.value.position);
      await Future.wait([_result.play(), if (_origReady) _original.play()]);
    }
    setState(() {});
  }

  Future<void> _seek(Duration d) async {
    await Future.wait([_result.seekTo(d), _original.seekTo(d)]);
  }

  Future<void> _save() async {
    setState(() => _busy = true);
    try {
      final path = await ensureLocalFile(
        job.resultPath ?? job.originalPath,
        job.id,
      );
      final ok = await GallerySaver.saveVideo(path, albumName: 'PrivacyBlur');
      if (mounted) showSnack(context, ok == true ? '갤러리에 저장했어요' : '저장하지 못했어요');
    } catch (e) {
      if (mounted) showSnack(context, '저장하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _share() async {
    setState(() => _busy = true);
    try {
      final path = await ensureLocalFile(
        job.resultPath ?? job.originalPath,
        job.id,
      );
      await Share.shareXFiles([XFile(path, mimeType: 'video/mp4')]);
    } catch (e) {
      if (mounted) showSnack(context, '공유하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final report = job.report;
    return Column(
      children: [
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
            children: [
              if (Env.useMock) ...[
                const InfoBanner(
                  text: '서버 연결 전이라 결과 영상은 원본과 같고, 리포트는 예시 값이에요.',
                ),
                const SizedBox(height: 10),
              ],
              if (!Env.useMock &&
                  (job.options.textTypes.isNotEmpty ||
                      (job.options.faceMode == FaceMode.synthetic &&
                          !(job.report?.syntheticFaces ?? false)))) ...[
                InfoBanner(
                  text: [
                    if (job.options.textTypes.isNotEmpty)
                      '글자(개인정보) 가리기는 아직 준비 중이라 이번 결과에는 빠졌어요.',
                    if (job.options.faceMode == FaceMode.synthetic &&
                        !(job.report?.syntheticFaces ?? false))
                      '가상 얼굴을 만들지 못해 블러로 대신 처리했어요.',
                  ].join('\n'),
                ),
                const SizedBox(height: 10),
              ],
              SegmentedButton<_View>(
                segments: const [
                  ButtonSegment(value: _View.result, label: Text('결과')),
                  ButtonSegment(value: _View.original, label: Text('원본')),
                  ButtonSegment(value: _View.both, label: Text('나란히')),
                ],
                selected: {_view},
                showSelectedIcon: false,
                onSelectionChanged: (s) => setState(() => _view = s.first),
              ),
              const SizedBox(height: 10),
              _players(),
              if (_ready)
                _Controls(
                  controller: _result,
                  onToggle: _togglePlay,
                  onSeek: _seek,
                ),
              if (report?.syntheticFaces ?? false) ...[
                const SizedBox(height: 8),
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Chip(
                    avatar: Icon(
                      Icons.auto_awesome,
                      size: 16,
                      color: Color(0xFF7C3AED),
                    ),
                    label: Text('AI 생성 얼굴 포함'),
                  ),
                ),
              ],
              if (job.pendingReviewCount > 0) ...[
                const SizedBox(height: 12),
                Material(
                  color: AppColors.text.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(14),
                  child: ListTile(
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                    ),
                    leading: const Icon(
                      Icons.help_outline,
                      color: AppColors.text,
                    ),
                    title: Text(
                      '확인이 필요한 항목 ${job.pendingReviewCount}개',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    subtitle: const Text('AI가 확신하지 못한 부분이에요. 일단 가려 두었어요.'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => context.push(Routes.review(job.id)),
                  ),
                ),
              ],
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(
                  onPressed: () => context.push(Routes.manual(job.id)),
                  icon: const Icon(Icons.touch_app_outlined, size: 18),
                  label: Text(
                    job.manualMasks.isEmpty
                        ? '놓친 부분 직접 가리기'
                        : '직접 가린 영역 ${job.manualMasks.length}개 · 수정',
                  ),
                ),
              ),
              if (report != null)
                _ReportSection(job: job, report: report, onSeek: _seek),
            ],
          ),
        ),
        SafeArea(
          top: false,
          minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: _busy ? null : _save,
                  icon: const Icon(Icons.download_outlined),
                  label: const Text('저장'),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: GradientButton(
                  height: 50,
                  onPressed: _busy ? null : _share,
                  icon: const Icon(Icons.ios_share),
                  child: const Text('공유'),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _players() {
    Widget player(VideoPlayerController c, String label) {
      final isOrig = identical(c, _original);
      final ready = isOrig ? _origReady : _ready;
      return ClipRRect(
        borderRadius: BorderRadius.circular(14),
        child: Container(
          color: Colors.black,
          height: _view == _View.both ? 180 : 260,
          alignment: Alignment.center,
          child: isOrig && _origFailed
              ? const Padding(
                  padding: EdgeInsets.all(20),
                  child: Text(
                    '원본 영상 형식(예: HDR)을 이 기기에서 재생할 수 없어요.\n결과 영상은 정상이에요.',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: Colors.white70,
                      fontSize: 13,
                      height: 1.4,
                    ),
                  ),
                )
              : !ready
              ? const CircularProgressIndicator(color: Colors.white)
              : GestureDetector(
                  onTap: _togglePlay,
                  child: Stack(
                    children: [
                      Center(
                        child: AspectRatio(
                          aspectRatio: c.value.aspectRatio,
                          child: VideoPlayer(c),
                        ),
                      ),
                      Positioned(
                        left: 10,
                        top: 10,
                        child: Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 3,
                          ),
                          decoration: BoxDecoration(
                            color: Colors.black54,
                            borderRadius: BorderRadius.circular(6),
                          ),
                          child: Text(
                            label,
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 12,
                            ),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
        ),
      );
    }

    return switch (_view) {
      _View.result => player(_result, '결과'),
      _View.original => player(_original, '원본'),
      _View.both => Column(
        children: [
          player(_original, '원본'),
          const SizedBox(height: 8),
          player(_result, '결과'),
        ],
      ),
    };
  }
}

class _Controls extends StatelessWidget {
  const _Controls({
    required this.controller,
    required this.onToggle,
    required this.onSeek,
  });
  final VideoPlayerController controller;
  final VoidCallback onToggle;
  final ValueChanged<Duration> onSeek;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder(
      valueListenable: controller,
      builder: (_, v, _) {
        final total = v.duration.inMilliseconds.toDouble();
        return Row(
          children: [
            IconButton(
              onPressed: onToggle,
              icon: Icon(
                v.isPlaying ? Icons.pause_rounded : Icons.play_arrow_rounded,
              ),
            ),
            Expanded(
              child: Slider(
                value: v.position.inMilliseconds.clamp(0, total).toDouble(),
                max: total <= 0 ? 1 : total,
                onChanged: (x) => onSeek(Duration(milliseconds: x.toInt())),
              ),
            ),
            Text(
              '${formatMs(v.position.inMilliseconds)} / ${formatMs(v.duration.inMilliseconds)}',
              style: const TextStyle(fontSize: 12),
            ),
          ],
        );
      },
    );
  }
}

class _ReportSection extends StatelessWidget {
  const _ReportSection({
    required this.job,
    required this.report,
    required this.onSeek,
  });
  final Job job;
  final JobReport report;
  final ValueChanged<Duration> onSeek;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SectionTitle('처리 리포트'),
        Row(
          children: [
            _Stat(
              label: '가린 얼굴',
              value: '${report.maskedFaces}',
              color: AppColors.face,
            ),
            const SizedBox(width: 8),
            _Stat(
              label: '가린 글자',
              value: '${report.maskedTexts}',
              color: AppColors.text,
            ),
            const SizedBox(width: 8),
            _Stat(
              label: '그대로 둔 등록자',
              value: '${report.keptRegistered}',
              color: AppColors.ok,
            ),
          ],
        ),
        if (report.textCounts.isNotEmpty) ...[
          const SizedBox(height: 12),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              for (final e in report.textCounts.entries)
                Chip(
                  visualDensity: VisualDensity.compact,
                  label: Text('${e.key.label} ${e.value}'),
                  backgroundColor: AppColors.text.withValues(alpha: 0.1),
                  side: BorderSide.none,
                ),
            ],
          ),
        ],
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '등장 구간',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 10),
                _Timeline(job: job, report: report, onSeek: onSeek),
                const SizedBox(height: 8),
                Row(
                  children: [
                    _legend(AppColors.face, '얼굴'),
                    const SizedBox(width: 12),
                    _legend(AppColors.text, '글자'),
                    const Spacer(),
                    Text(
                      '탭하면 그 구간으로 이동',
                      style: TextStyle(
                        fontSize: 11,
                        color: Colors.grey.shade500,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Column(
            children: [
              _InfoRow('처리 시간', '${report.processingSec.toStringAsFixed(1)}초'),
              _InfoRow('처리 속도', '${report.fps.toStringAsFixed(1)} FPS'),
              _InfoRow('저조도 보정', report.lowLightApplied ? '적용함' : '적용 안 함'),
              _InfoRow('얼굴 처리 방식', job.options.faceMode.label),
              if (report.reidRate != null)
                _InfoRow(
                  '재식별률 (낮을수록 안전)',
                  '${(report.reidRate! * 100).toStringAsFixed(1)}%',
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _legend(Color c, String t) => Row(
    children: [
      Container(
        width: 10,
        height: 10,
        decoration: BoxDecoration(
          color: c,
          borderRadius: BorderRadius.circular(3),
        ),
      ),
      const SizedBox(width: 4),
      Text(t, style: const TextStyle(fontSize: 12)),
    ],
  );
}

class _Timeline extends StatelessWidget {
  const _Timeline({
    required this.job,
    required this.report,
    required this.onSeek,
  });
  final Job job;
  final JobReport report;
  final ValueChanged<Duration> onSeek;

  @override
  Widget build(BuildContext context) {
    final total = job.durationMs <= 0 ? 1 : job.durationMs;
    return LayoutBuilder(
      builder: (_, c) {
        final w = c.maxWidth;
        Widget lane(SegmentKind kind) => SizedBox(
          height: 14,
          child: Stack(
            children: [
              Container(
                decoration: BoxDecoration(
                  color: Colors.grey.shade100,
                  borderRadius: BorderRadius.circular(4),
                ),
              ),
              for (final s in report.segments.where((e) => e.kind == kind))
                Positioned(
                  left: w * s.startMs / total,
                  width: (w * (s.endMs - s.startMs) / total).clamp(4, w),
                  top: 0,
                  bottom: 0,
                  child: GestureDetector(
                    onTap: () => onSeek(Duration(milliseconds: s.startMs)),
                    child: Container(
                      decoration: BoxDecoration(
                        color: kind == SegmentKind.face
                            ? AppColors.face
                            : AppColors.text,
                        borderRadius: BorderRadius.circular(4),
                      ),
                    ),
                  ),
                ),
            ],
          ),
        );
        return Column(
          children: [
            lane(SegmentKind.face),
            const SizedBox(height: 6),
            lane(SegmentKind.text),
            const SizedBox(height: 4),
            Row(
              children: [
                Text(
                  '00:00',
                  style: TextStyle(fontSize: 11, color: Colors.grey.shade500),
                ),
                const Spacer(),
                Text(
                  formatMs(job.durationMs),
                  style: TextStyle(fontSize: 11, color: Colors.grey.shade500),
                ),
              ],
            ),
          ],
        );
      },
    );
  }
}

class _Stat extends StatelessWidget {
  const _Stat({required this.label, required this.value, required this.color});
  final String label;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) => Expanded(
    child: Container(
      padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 12),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            value,
            style: TextStyle(
              fontSize: 24,
              fontWeight: FontWeight.w800,
              color: color,
            ),
          ),
          const SizedBox(height: 2),
          Text(
            label,
            style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
          ),
        ],
      ),
    ),
  );
}

class _InfoRow extends StatelessWidget {
  const _InfoRow(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => ListTile(
    dense: true,
    title: Text(label, style: TextStyle(color: Colors.grey.shade600)),
    trailing: Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
  );
}
