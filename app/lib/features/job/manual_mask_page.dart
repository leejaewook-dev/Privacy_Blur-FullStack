import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:video_player/video_player.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';
import 'video_source.dart';

/// 놓친 부분 직접 가리기: 영상을 멈추고 화면을 터치하면 그 시점·위치에 가림 영역을 추가한다.
class ManualMaskPage extends ConsumerWidget {
  const ManualMaskPage({super.key, required this.jobId});
  final String jobId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final job = ref.watch(jobProvider(jobId));
    return Scaffold(
      appBar: AppBar(title: const Text('직접 가리기')),
      body: job.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(child: Text('$e')),
        data: (j) => _Editor(job: j),
      ),
    );
  }
}

class _Editor extends ConsumerStatefulWidget {
  const _Editor({required this.job});
  final Job job;

  @override
  ConsumerState<_Editor> createState() => _EditorState();
}

class _EditorState extends ConsumerState<_Editor> {
  late final VideoPlayerController _c;
  late final List<ManualMask> _masks = [...widget.job.manualMasks];
  double _size = 0.18;
  bool _ready = false;
  bool _saving = false;

  /// 현재 시점 ±0.7초 안의 영역만 화면에 보여준다.
  static const _windowMs = 700;

  @override
  void initState() {
    super.initState();
    _c = videoControllerFor(widget.job.resultPath ?? widget.job.originalPath)
      ..initialize().then((_) {
        if (mounted) setState(() => _ready = true);
      });
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  void _addAt(Offset local, Size box) {
    if (_c.value.isPlaying) _c.pause();
    setState(() {
      _masks.add(ManualMask(
        timeMs: _c.value.position.inMilliseconds,
        x: (local.dx / box.width).clamp(0, 1),
        y: (local.dy / box.height).clamp(0, 1),
        size: _size,
      ));
    });
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      await ref.read(repositoryProvider).submitReview(
            jobId: widget.job.id,
            decisions: const {},
            manualMasks: _masks,
          );
      ref.invalidate(jobProvider(widget.job.id));
      await ref.read(jobsProvider.notifier).refresh(); // 다시 처리 시작 → 진행 알림
      if (!mounted) return;
      showSnack(context, '직접 가린 영역 ${_masks.length}개를 저장했어요');
      context.pop();
    } catch (e) {
      if (mounted) showSnack(context, '저장하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Expanded(
        child: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 16), children: [
          const InfoBanner(
            text: '영상을 멈추고 가릴 곳을 터치하세요. 그 시점부터 해당 위치를 따라가며 가려요.',
            icon: Icons.touch_app_outlined,
          ),
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(14),
            child: Container(
              color: Colors.black,
              height: 280,
              alignment: Alignment.center,
              child: !_ready
                  ? const CircularProgressIndicator(color: Colors.white)
                  : AspectRatio(
                      aspectRatio: _c.value.aspectRatio,
                      child: LayoutBuilder(builder: (_, box) {
                        final size = Size(box.maxWidth, box.maxHeight);
                        return GestureDetector(
                          onTapUp: (d) => _addAt(d.localPosition, size),
                          child: Stack(children: [
                            Positioned.fill(child: VideoPlayer(_c)),
                            ValueListenableBuilder(
                              valueListenable: _c,
                              builder: (_, v, _) {
                                final now = v.position.inMilliseconds;
                                return Stack(children: [
                                  for (final m in _masks)
                                    if ((m.timeMs - now).abs() <= _windowMs)
                                      Positioned(
                                        left: m.x * size.width - m.size * size.width / 2,
                                        top: m.y * size.height - m.size * size.width / 2,
                                        width: m.size * size.width,
                                        height: m.size * size.width,
                                        child: Container(
                                          decoration: BoxDecoration(
                                            color: Colors.black.withValues(alpha: 0.55),
                                            border: Border.all(color: AppColors.text, width: 2),
                                            borderRadius: BorderRadius.circular(6),
                                          ),
                                          child: const Icon(Icons.grid_on, color: Colors.white70),
                                        ),
                                      ),
                                ]);
                              },
                            ),
                          ]),
                        );
                      }),
                    ),
            ),
          ),
          if (_ready)
            ValueListenableBuilder(
              valueListenable: _c,
              builder: (_, v, _) => Row(children: [
                IconButton(
                  onPressed: () => v.isPlaying ? _c.pause() : _c.play(),
                  icon: Icon(v.isPlaying ? Icons.pause_rounded : Icons.play_arrow_rounded),
                ),
                Expanded(
                  child: Slider(
                    value: v.position.inMilliseconds
                        .clamp(0, v.duration.inMilliseconds)
                        .toDouble(),
                    max: v.duration.inMilliseconds <= 0 ? 1 : v.duration.inMilliseconds.toDouble(),
                    onChanged: (x) => _c.seekTo(Duration(milliseconds: x.toInt())),
                  ),
                ),
                Text(formatMs(v.position.inMilliseconds), style: const TextStyle(fontSize: 12)),
              ]),
            ),
          Row(children: [
            const Text('영역 크기', style: TextStyle(fontSize: 13)),
            Expanded(
              child: Slider(
                value: _size,
                min: 0.08,
                max: 0.4,
                onChanged: (v) => setState(() => _size = v),
              ),
            ),
          ]),
          SectionTitle('추가한 영역 ${_masks.length}개',
              trailing: _masks.isEmpty
                  ? null
                  : TextButton(
                      onPressed: () => setState(_masks.clear), child: const Text('모두 지우기'))),
          for (var i = 0; i < _masks.length; i++)
            Card(
              margin: const EdgeInsets.only(bottom: 8),
              child: ListTile(
                dense: true,
                leading: const Icon(Icons.crop_square, color: AppColors.text),
                title: Text('${formatMs(_masks[i].timeMs)}부터'),
                subtitle: Text(
                    '위치 ${(100 * _masks[i].x).round()}%, ${(100 * _masks[i].y).round()}%'),
                onTap: () => _c.seekTo(Duration(milliseconds: _masks[i].timeMs)),
                trailing: IconButton(
                  icon: const Icon(Icons.close),
                  onPressed: () => setState(() => _masks.removeAt(i)),
                ),
              ),
            ),
        ]),
      ),
      SafeArea(
        top: false,
        minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: GradientButton(
          onPressed: _saving ? null : _save,
          child: _saving
              ? const SizedBox(
                  width: 22, height: 22,
                  child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
              : const Text('저장하기'),
        ),
      ),
    ]);
  }
}
