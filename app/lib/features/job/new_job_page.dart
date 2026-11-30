import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:video_player/video_player.dart';

import '../../shared/data/models.dart';
import '../../shared/providers.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';

/// 영상 선택·보호 설정.
class NewJobPage extends ConsumerStatefulWidget {
  const NewJobPage({super.key, this.initialVideoPath});
  final String? initialVideoPath;

  @override
  ConsumerState<NewJobPage> createState() => _NewJobPageState();
}

class _NewJobPageState extends ConsumerState<NewJobPage> {
  String? _videoPath;
  VideoPlayerController? _video;
  FaceMode _faceMode = FaceMode.synthetic;
  final Set<TextType> _textTypes = TextType.values.toSet();
  Set<String>? _keep;
  bool _lowLight = true;
  bool _starting = false;

  @override
  void initState() {
    super.initState();
    if (widget.initialVideoPath != null) {
      _setVideo(widget.initialVideoPath!);
    } else {
      WidgetsBinding.instance.addPostFrameCallback((_) => _pickVideo());
    }
  }

  @override
  void dispose() {
    _video?.dispose();
    super.dispose();
  }

  Future<void> _pickVideo() async {
    final f = await ImagePicker().pickVideo(source: ImageSource.gallery);
    if (f != null) await _setVideo(f.path);
  }

  Future<void> _setVideo(String path) async {
    final old = _video;
    final c = VideoPlayerController.file(File(path));
    setState(() {
      _videoPath = path;
      _video = c;
    });
    await old?.dispose();
    try {
      await c.initialize();
      await c.setLooping(true);
    } catch (_) {
      if (mounted) showSnack(context, '영상을 열 수 없어요. 다른 영상을 골라 주세요.');
    }
    if (mounted) setState(() {});
  }

  Future<void> _start() async {
    final people = ref.read(peopleProvider).value ?? [];
    setState(() => _starting = true);
    try {
      final job = await ref.read(jobsProvider.notifier).create(
            videoPath: _videoPath!,
            durationMs: _video?.value.duration.inMilliseconds ?? 0,
            options: JobOptions(
              keepPersonIds: _keep ?? people.map((e) => e.id).toSet(),
              faceMode: _faceMode,
              textTypes: _textTypes,
              lowLightAuto: _lowLight,
            ),
          );
      if (mounted) context.pushReplacement(Routes.job(job.id));
    } catch (e) {
      if (mounted) showSnack(context, '처리를 시작하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _starting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final people = ref.watch(peopleProvider).value ?? [];
    final keep = _keep ?? people.map((e) => e.id).toSet();

    return Scaffold(
      appBar: AppBar(title: const Text('보호 설정')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        children: [
          _VideoCard(video: _video, onPick: _pickVideo),
          const SectionTitle('다른 사람 얼굴은'),
          SegmentedButton<FaceMode>(
            segments: [
              for (final m in FaceMode.values)
                ButtonSegment(value: m, icon: Icon(m.icon, size: 18), label: Text(m.label)),
            ],
            selected: {_faceMode},
            showSelectedIcon: false,
            onSelectionChanged: (s) => setState(() => _faceMode = s.first),
          ),
          if (_faceMode == FaceMode.synthetic) ...[
            const SizedBox(height: 10),
            const InfoBanner(
              text: '실제로 없는 사람의 얼굴을 AI로 만들어 바꿔요. 같은 사람에게는 영상 끝까지 같은 얼굴을 써요. '
                  '옆모습처럼 바꾸기 어려운 장면은 블러로 가려요. 결과 영상에는 "AI-generated face" 표시가 들어가요.',
              icon: Icons.auto_awesome,
              color: Color(0xFF7C3AED),
            ),
          ],
          SectionTitle('그대로 둘 사람',
              trailing: TextButton(
                onPressed: () => context.push(Routes.personNew),
                child: const Text('+ 추가'),
              )),
          if (people.isEmpty)
            const InfoBanner(text: '등록한 사람이 없어서 모든 얼굴을 가려요.')
          else
            Wrap(spacing: 8, runSpacing: 8, children: [
              for (final p in people)
                FilterChip(
                  avatar: PersonAvatar(p, radius: 12),
                  label: Text(p.name),
                  selected: keep.contains(p.id),
                  onSelected: (v) => setState(() {
                    final next = {...keep};
                    v ? next.add(p.id) : next.remove(p.id);
                    _keep = next;
                  }),
                ),
            ]),
          SectionTitle('가릴 글자',
              trailing: TextButton(
                onPressed: () => setState(() => _textTypes.length == TextType.values.length
                    ? _textTypes.clear()
                    : _textTypes.addAll(TextType.values)),
                child: Text(_textTypes.length == TextType.values.length ? '모두 해제' : '모두 선택'),
              )),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final t in TextType.values)
              FilterChip(
                label: Text(t.label),
                selected: _textTypes.contains(t),
                onSelected: (v) =>
                    setState(() => v ? _textTypes.add(t) : _textTypes.remove(t)),
              ),
          ]),
          const SizedBox(height: 6),
          Text('택배 송장·서류·모니터 화면 속 글자를 읽고, 문맥을 보고 개인정보인지 판단해요.',
              style: TextStyle(fontSize: 12, color: Colors.grey.shade600)),
          const SizedBox(height: 16),
          Card(
            child: SwitchListTile(
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
              value: _lowLight,
              onChanged: (v) => setState(() => _lowLight = v),
              secondary: const Icon(Icons.nightlight_outlined),
              title: const Text('어두운 영상 자동 보정'),
              subtitle: const Text('밤·실내 영상은 밝기를 보정한 뒤 찾아요'),
            ),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: FilledButton.icon(
          onPressed: _videoPath == null || _starting ? null : _start,
          icon: _starting
              ? const SizedBox(
                  width: 20, height: 20,
                  child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
              : const Icon(Icons.play_arrow_rounded),
          label: Text(_videoPath == null ? '영상을 먼저 골라 주세요' : '처리 시작'),
        ),
      ),
    );
  }
}

class _VideoCard extends StatelessWidget {
  const _VideoCard({required this.video, required this.onPick});
  final VideoPlayerController? video;
  final VoidCallback onPick;

  @override
  Widget build(BuildContext context) {
    final v = video;
    if (v == null) {
      return Material(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: onPick,
          child: SizedBox(
            height: 180,
            child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
              const Icon(Icons.video_library_outlined, size: 40, color: AppColors.primary),
              const SizedBox(height: 8),
              const Text('갤러리에서 영상 고르기', style: TextStyle(fontWeight: FontWeight.w600)),
            ]),
          ),
        ),
      );
    }
    final ready = v.value.isInitialized;
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(children: [
        Container(
          color: Colors.black,
          height: 220,
          alignment: Alignment.center,
          child: ready
              ? GestureDetector(
                  onTap: () => v.value.isPlaying ? v.pause() : v.play(),
                  child: Stack(alignment: Alignment.center, children: [
                    AspectRatio(aspectRatio: v.value.aspectRatio, child: VideoPlayer(v)),
                    ValueListenableBuilder(
                      valueListenable: v,
                      builder: (_, value, _) => value.isPlaying
                          ? const SizedBox.shrink()
                          : const CircleAvatar(
                              radius: 26,
                              backgroundColor: Colors.black45,
                              child: Icon(Icons.play_arrow, color: Colors.white, size: 30),
                            ),
                    ),
                  ]),
                )
              : const CircularProgressIndicator(color: Colors.white),
        ),
        ListTile(
          dense: true,
          leading: const Icon(Icons.movie_outlined),
          title: Text(ready ? '길이 ${formatMs(v.value.duration.inMilliseconds)}' : '불러오는 중'),
          trailing: TextButton(onPressed: onPick, child: const Text('다른 영상')),
        ),
      ]),
    );
  }
}
