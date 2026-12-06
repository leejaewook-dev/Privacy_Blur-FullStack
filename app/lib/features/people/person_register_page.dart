import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:google_mlkit_face_detection/google_mlkit_face_detection.dart';
import 'package:image_picker/image_picker.dart';

import '../../shared/providers.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';
import 'face_scan_page.dart';

enum _PhotoCheck { checking, ok, noFace, manyFaces }

/// 등록 방식: 얼굴 스캔(본인 추천) / 사진 고르기(지인)
enum _Mode { scan, photos }

class _Photo {
  _Photo(this.path);
  final String path;
  _PhotoCheck check = _PhotoCheck.checking;
}

/// 얼굴 등록.
/// - 얼굴 스캔: Face ID처럼 고개를 돌리며 여러 각도를 자동 촬영(본인 추천)
/// - 사진: 3~5장 선택, 기기 안에서 ML Kit로 "얼굴이 정확히 1개인지" 먼저 검사(지인 등록용)
class PersonRegisterPage extends ConsumerStatefulWidget {
  const PersonRegisterPage({super.key});

  @override
  ConsumerState<PersonRegisterPage> createState() => _PersonRegisterPageState();
}

class _PersonRegisterPageState extends ConsumerState<PersonRegisterPage> {
  static const _min = 3;
  static const _max = 5;
  static const _guides = ['정면', '왼쪽', '오른쪽', '자유', '자유'];

  final _name = TextEditingController();
  final _photos = <_Photo>[];
  final _picker = ImagePicker();
  final _detector = FaceDetector(options: FaceDetectorOptions(performanceMode: FaceDetectorMode.accurate));
  bool _saving = false;
  _Mode _mode = _Mode.scan;
  List<String> _scanPaths = [];

  @override
  void initState() {
    super.initState();
    final people = ref.read(peopleProvider).value ?? [];
    if (people.isEmpty) _name.text = '나';
  }

  Future<void> _startScan() async {
    final paths = await Navigator.of(context).push<List<String>>(
      MaterialPageRoute(builder: (_) => const FaceScanPage(), fullscreenDialog: true),
    );
    if (paths == null || paths.isEmpty || !mounted) return;
    setState(() => _scanPaths = paths);
    if (_name.text.trim().isNotEmpty) await _save();
  }

  @override
  void dispose() {
    _name.dispose();
    _detector.close();
    super.dispose();
  }

  int get _okCount => _photos.where((p) => p.check == _PhotoCheck.ok).length;
  bool get _checking => _photos.any((p) => p.check == _PhotoCheck.checking);
  bool get _canSave =>
      !_saving &&
      _name.text.trim().isNotEmpty &&
      (_mode == _Mode.scan ? _scanPaths.isNotEmpty : !_checking && _okCount >= _min);

  Future<void> _add(ImageSource source) async {
    final remain = _max - _photos.length;
    if (remain <= 0) return;
    List<XFile> files;
    if (source == ImageSource.camera) {
      final f = await _picker.pickImage(
          source: source, preferredCameraDevice: CameraDevice.front, maxWidth: 1280);
      files = f == null ? [] : [f];
    } else {
      files = await _picker.pickMultiImage(maxWidth: 1280);
    }
    if (files.length > remain) {
      if (mounted) showSnack(context, '최대 $_max장까지 등록할 수 있어요. 앞의 $remain장만 넣었어요.');
      files = files.take(remain).toList();
    }
    for (final f in files) {
      final photo = _Photo(f.path);
      setState(() => _photos.add(photo));
      _check(photo);
    }
  }

  Future<void> _check(_Photo photo) async {
    try {
      final faces = await _detector.processImage(InputImage.fromFilePath(photo.path));
      photo.check = faces.isEmpty
          ? _PhotoCheck.noFace
          : faces.length > 1
              ? _PhotoCheck.manyFaces
              : _PhotoCheck.ok;
    } catch (_) {
      photo.check = _PhotoCheck.noFace;
    }
    if (mounted) setState(() {});
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    try {
      final paths = _mode == _Mode.scan
          ? _scanPaths
          : _photos.where((p) => p.check == _PhotoCheck.ok).map((p) => p.path).toList();
      await ref.read(peopleProvider.notifier).register(_name.text.trim(), paths);
      if (!mounted) return;
      showSnack(context, '${_name.text.trim()}님을 등록했어요');
      context.pop();
    } catch (e) {
      if (mounted) showSnack(context, '등록하지 못했어요: $e');
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  void _pickSource() {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (c) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(
            leading: const Icon(Icons.photo_camera_outlined),
            title: const Text('카메라로 찍기'),
            onTap: () {
              Navigator.pop(c);
              _add(ImageSource.camera);
            },
          ),
          ListTile(
            leading: const Icon(Icons.photo_library_outlined),
            title: const Text('갤러리에서 고르기'),
            onTap: () {
              Navigator.pop(c);
              _add(ImageSource.gallery);
            },
          ),
          const SizedBox(height: 8),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('얼굴 등록')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
        children: [
          const Text('이름',
              style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
          const SizedBox(height: 8),
          TextField(
            controller: _name,
            onChanged: (_) => setState(() {}),
            decoration: InputDecoration(
              hintText: '예: 나, 친구 민수',
              filled: true,
              fillColor: Colors.white,
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(12),
                borderSide: BorderSide.none,
              ),
            ),
          ),
          const SizedBox(height: 20),
          SegmentedButton<_Mode>(
            segments: const [
              ButtonSegment(value: _Mode.scan, icon: Icon(Icons.face_unlock_outlined), label: Text('얼굴 스캔')),
              ButtonSegment(value: _Mode.photos, icon: Icon(Icons.photo_library_outlined), label: Text('사진으로')),
            ],
            selected: {_mode},
            showSelectedIcon: false,
            onSelectionChanged: (v) => setState(() => _mode = v.first),
          ),
          const SizedBox(height: 16),
          if (_mode == _Mode.scan) ..._scanSection() else ..._photoSection(),
          const SizedBox(height: 16),
          const InfoBanner(
            text: '사진은 얼굴 특징값(벡터)을 만드는 데만 쓰고, 서버에는 벡터만 저장해요.',
            icon: Icons.lock_outline,
          ),
        ],
      ),
      bottomNavigationBar: _bottom(),
    );
  }

  List<Widget> _scanSection() => [
        Material(
          color: AppColors.primary.withValues(alpha: 0.08),
          borderRadius: BorderRadius.circular(16),
          child: InkWell(
            borderRadius: BorderRadius.circular(16),
            onTap: _saving ? null : _startScan,
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
              child: Column(children: [
                const Icon(Icons.face_unlock_outlined, size: 56, color: AppColors.primary),
                const SizedBox(height: 10),
                Text(_scanPaths.isEmpty ? '얼굴 스캔 시작' : '다시 스캔하기',
                    style: const TextStyle(
                        fontSize: 17, fontWeight: FontWeight.w700, color: AppColors.primary)),
                const SizedBox(height: 6),
                Text('휴대폰을 얼굴 앞에 들고, 원을 따라 고개를 천천히 돌리면\n여러 각도가 자동으로 찍혀요(약 10초).',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 13, color: Colors.grey.shade700, height: 1.4)),
              ]),
            ),
          ),
        ),
        if (_scanPaths.isNotEmpty) ...[
          const SizedBox(height: 12),
          Text('찍힌 각도 ${_scanPaths.length}장',
              style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: AppColors.ok)),
          const SizedBox(height: 8),
          ScanThumbs(paths: _scanPaths),
        ],
        const SizedBox(height: 12),
        Text('옆모습까지 등록돼서 고개를 돌린 장면에서도 더 정확하게 알아봐요. 그 자리에 없는 지인은 "사진으로"를 쓰세요.',
            style: TextStyle(fontSize: 12, color: Colors.grey.shade600, height: 1.4)),
      ];

  List<Widget> _photoSection() => [
          Row(children: [
            const Expanded(
              child: Text('얼굴 사진',
                  style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
            ),
            Text('$_okCount / $_min~$_max장',
                style: TextStyle(
                    fontSize: 13,
                    color: _okCount >= _min ? AppColors.ok : Colors.grey.shade600,
                    fontWeight: FontWeight.w600)),
          ]),
          const SizedBox(height: 4),
          Text('정면·왼쪽·오른쪽 등 여러 각도로 찍으면 더 정확해요. 한 장에 얼굴은 한 명만 나오게 해 주세요.',
              style: TextStyle(fontSize: 13, color: Colors.grey.shade600, height: 1.4)),
          const SizedBox(height: 12),
          GridView.count(
            crossAxisCount: 3,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            children: [
              for (var i = 0; i < _max; i++)
                i < _photos.length
                    ? _PhotoTile(
                        photo: _photos[i],
                        onRemove: () => setState(() => _photos.removeAt(i)),
                      )
                    : i == _photos.length
                        ? _AddTile(guide: _guides[i], onTap: _pickSource)
                        : _EmptyTile(guide: _guides[i]),
            ],
          ),
      ];

  Widget _bottom() => SafeArea(
        minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: GradientButton(
          onPressed: _canSave ? _save : null,
          child: _saving
              ? const SizedBox(
                  width: 22, height: 22,
                  child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
              : Text(_bottomLabel),
        ),
      );

  String get _bottomLabel {
    if (_name.text.trim().isEmpty) return '이름을 입력해 주세요';
    if (_mode == _Mode.scan) return _scanPaths.isEmpty ? '먼저 얼굴을 스캔해 주세요' : '등록하기';
    return _okCount < _min ? '사진을 ${_min - _okCount}장 더 넣어 주세요' : '등록하기';
  }
}

class _PhotoTile extends StatelessWidget {
  const _PhotoTile({required this.photo, required this.onRemove});
  final _Photo photo;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final (String? msg, Color color) = switch (photo.check) {
      _PhotoCheck.checking => ('확인 중', Colors.black54),
      _PhotoCheck.ok => (null, AppColors.ok),
      _PhotoCheck.noFace => ('얼굴 없음', AppColors.warn),
      _PhotoCheck.manyFaces => ('여러 명', AppColors.warn),
    };
    return ClipRRect(
      borderRadius: BorderRadius.circular(14),
      child: Stack(fit: StackFit.expand, children: [
        Image.file(File(photo.path), fit: BoxFit.cover),
        if (msg != null)
          Container(
            color: color.withValues(alpha: 0.55),
            alignment: Alignment.center,
            child: photo.check == _PhotoCheck.checking
                ? const SizedBox(
                    width: 20, height: 20,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                : Text(msg,
                    style: const TextStyle(color: Colors.white, fontWeight: FontWeight.w700)),
          )
        else
          const Positioned(
            left: 6,
            bottom: 6,
            child: CircleAvatar(
              radius: 11,
              backgroundColor: AppColors.ok,
              child: Icon(Icons.check, size: 14, color: Colors.white),
            ),
          ),
        Positioned(
          right: 4,
          top: 4,
          child: InkWell(
            onTap: onRemove,
            child: const CircleAvatar(
              radius: 12,
              backgroundColor: Colors.black54,
              child: Icon(Icons.close, size: 14, color: Colors.white),
            ),
          ),
        ),
      ]),
    );
  }
}

class _AddTile extends StatelessWidget {
  const _AddTile({required this.guide, required this.onTap});
  final String guide;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: AppColors.primary.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(14),
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: onTap,
          child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
            const Icon(Icons.add_a_photo_outlined, color: AppColors.primary),
            const SizedBox(height: 4),
            Text(guide,
                style: const TextStyle(
                    color: AppColors.primary, fontSize: 12, fontWeight: FontWeight.w600)),
          ]),
        ),
      );
}

class _EmptyTile extends StatelessWidget {
  const _EmptyTile({required this.guide});
  final String guide;

  @override
  Widget build(BuildContext context) => Container(
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: Colors.grey.shade200),
        ),
        alignment: Alignment.center,
        child: Text(guide, style: TextStyle(color: Colors.grey.shade400, fontSize: 12)),
      );
}
