import 'dart:async';
import 'dart:io';
import 'dart:math' as math;

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:google_mlkit_face_detection/google_mlkit_face_detection.dart';
import 'package:image/image.dart' as img;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../ui/theme.dart';

/// 목표 각도 하나(가운데 + 8방향). yaw: 좌우(도), pitch: 상하(도).
class _Pose {
  const _Pose(this.yaw, this.pitch);
  final double yaw;
  final double pitch;

  bool get isCenter => yaw == 0 && pitch == 0;

  /// 미리보기(거울 모드) 화면에서의 방향 각도(라디안). 링의 어느 칸을 채울지 정한다.
  double get screenAngle => math.atan2(-pitch, -yaw);
}

/// Face ID처럼 고개를 돌리는 동안 여러 각도의 얼굴을 자동으로 찍는다.
/// 결과: 찍은 JPEG 경로 목록(Navigator.pop).
class FaceScanPage extends StatefulWidget {
  const FaceScanPage({super.key});

  @override
  State<FaceScanPage> createState() => _FaceScanPageState();
}

class _FaceScanPageState extends State<FaceScanPage> {
  // 가운데 + 8방향. 인식 모델이 헷갈리지 않도록 ±35° 안쪽만 쓴다.
  static const _poses = [
    _Pose(0, 0),
    _Pose(-25, 0), _Pose(25, 0), _Pose(0, 15), _Pose(0, -12),
    _Pose(-20, 12), _Pose(20, 12), _Pose(-20, -10), _Pose(20, -10),
  ];
  static const _yawTol = 9.0;
  static const _pitchTol = 7.0;
  static const _needed = 7; // 9칸 중 7칸 이상이면 완료

  CameraController? _controller;
  CameraDescription? _camera;
  final _detector = FaceDetector(
    options: FaceDetectorOptions(
      performanceMode: FaceDetectorMode.fast,
      enableClassification: true, // 눈 뜸 확률
      minFaceSize: 0.25,
    ),
  );

  final Map<int, String> _captured = {}; // 각도 칸 → 파일 경로
  int? _holding; // 연속으로 같은 칸에 머문 칸 번호(흔들림 방지)
  int _holdCount = 0;
  bool _busy = false;
  bool _saving = false;
  int _lastMs = 0;
  String _hint = '얼굴을 원 안에 맞춰 주세요';
  String? _error;
  int? _rotationDeg; // 저장 이미지 회전(첫 촬영 때 확인해 고정)
  Directory? _outDir;

  @override
  void initState() {
    super.initState();
    _init();
  }

  @override
  void dispose() {
    _controller?.dispose();
    _detector.close();
    super.dispose();
  }

  Future<void> _init() async {
    try {
      final cams = await availableCameras();
      _camera = cams.firstWhere((c) => c.lensDirection == CameraLensDirection.front,
          orElse: () => cams.first);
      final tmp = await getTemporaryDirectory();
      _outDir = Directory(p.join(tmp.path, 'face_scan_${DateTime.now().millisecondsSinceEpoch}'))
        ..createSync(recursive: true);
      final c = CameraController(_camera!, ResolutionPreset.high,
          enableAudio: false, imageFormatGroup: ImageFormatGroup.nv21);
      await c.initialize();
      await c.startImageStream(_onImage);
      if (mounted) setState(() => _controller = c);
    } on CameraException catch (e) {
      setState(() => _error = e.code == 'CameraAccessDenied'
          ? '카메라 권한이 필요해요. 설정에서 허용해 주세요.'
          : '카메라를 열 수 없어요: ${e.description}');
    } catch (e) {
      setState(() => _error = '카메라를 열 수 없어요: $e');
    }
  }

  int get _sensorRotation {
    final cam = _camera!;
    final dev = switch (_controller?.value.deviceOrientation) {
      DeviceOrientation.landscapeLeft => 90,
      DeviceOrientation.portraitDown => 180,
      DeviceOrientation.landscapeRight => 270,
      _ => 0,
    };
    return cam.lensDirection == CameraLensDirection.front
        ? (cam.sensorOrientation + dev) % 360
        : (cam.sensorOrientation - dev + 360) % 360;
  }

  Future<void> _onImage(CameraImage image) async {
    final now = DateTime.now().millisecondsSinceEpoch;
    if (_busy || _saving || now - _lastMs < 110 || _camera == null) return;
    if (image.planes.length != 1) return;
    _busy = true;
    _lastMs = now;
    try {
      final rot = InputImageRotationValue.fromRawValue(_sensorRotation);
      final fmt = InputImageFormatValue.fromRawValue(image.format.raw);
      if (rot == null || fmt == null) return;
      final plane = image.planes.first;
      final faces = await _detector.processImage(InputImage.fromBytes(
        bytes: plane.bytes,
        metadata: InputImageMetadata(
          size: Size(image.width.toDouble(), image.height.toDouble()),
          rotation: rot,
          format: fmt,
          bytesPerRow: plane.bytesPerRow,
        ),
      ));
      if (!mounted) return;
      if (faces.length != 1) {
        _setHint(faces.isEmpty ? '얼굴을 원 안에 맞춰 주세요' : '한 사람만 화면에 나오게 해 주세요');
        _holding = null;
        return;
      }
      final f = faces.first;
      final yaw = f.headEulerAngleY ?? 0;
      final pitch = f.headEulerAngleX ?? 0;
      final eyesOpen = (f.leftEyeOpenProbability ?? 1) > 0.4 && (f.rightEyeOpenProbability ?? 1) > 0.4;

      final bin = _binFor(yaw, pitch);
      if (bin == null || _captured.containsKey(bin) || !eyesOpen) {
        _holding = null;
        _setHint(_nextHint());
        return;
      }
      // 같은 칸에 2번 연속 들어오면(약 0.2초 멈춤) 촬영 → 흔들린 사진 줄이기
      if (_holding == bin) {
        _holdCount++;
      } else {
        _holding = bin;
        _holdCount = 1;
      }
      if (_holdCount < 2) return;
      _holding = null;
      await _capture(bin, image);
    } catch (_) {
      // 프레임 하나 실패는 무시
    } finally {
      _busy = false;
    }
  }

  int? _binFor(double yaw, double pitch) {
    for (var i = 0; i < _poses.length; i++) {
      final ps = _poses[i];
      if ((yaw - ps.yaw).abs() <= _yawTol && (pitch - ps.pitch).abs() <= _pitchTol) return i;
    }
    return null;
  }

  Future<void> _capture(int bin, CameraImage image) async {
    final plane = image.planes.first;
    final args = _ConvArgs(
      bytes: Uint8List.fromList(plane.bytes),
      width: image.width,
      height: image.height,
      rowStride: plane.bytesPerRow,
      rotation: _rotationDeg ?? _sensorRotation,
    );
    var jpg = await compute(_nv21ToJpeg, args);
    final path = p.join(_outDir!.path, 'pose_$bin.jpg');
    await File(path).writeAsBytes(jpg);

    // 첫 촬영 때 저장된 사진에서 얼굴이 실제로 잡히는지 확인해 회전 방향을 고정한다.
    if (_rotationDeg == null) {
      for (final r in [args.rotation, (360 - args.rotation) % 360, 0, 180]) {
        if (r != args.rotation) {
          jpg = await compute(_nv21ToJpeg, args.withRotation(r));
          await File(path).writeAsBytes(jpg);
        }
        final found = await _detector.processImage(InputImage.fromFilePath(path));
        if (found.length == 1) {
          _rotationDeg = r;
          break;
        }
      }
      if (_rotationDeg == null) return; // 이번 프레임은 버리고 다시 시도
    }

    HapticFeedback.selectionClick();
    if (!mounted) return;
    setState(() => _captured[bin] = path);
    _setHint(_nextHint());
    if (_captured.length >= _poses.length) _finish();
  }

  String _nextHint() {
    if (!_captured.containsKey(0)) return '정면을 바라봐 주세요';
    if (_captured.length >= _needed) return '좋아요! 완료를 누르거나 남은 칸을 채워 주세요';
    return '천천히 고개를 돌려 원 테두리를 채워 주세요';
  }

  void _setHint(String h) {
    if (h != _hint && mounted) setState(() => _hint = h);
  }

  Future<void> _finish() async {
    if (_saving) return;
    _saving = true;
    try {
      await _controller?.stopImageStream();
    } catch (_) {}
    if (!mounted) return;
    final paths = [
      for (var i = 0; i < _poses.length; i++)
        if (_captured[i] != null) _captured[i]!,
    ];
    Navigator.of(context).pop(paths);
  }

  @override
  Widget build(BuildContext context) {
    final c = _controller;
    final done = _captured.length >= _needed;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: const Text('얼굴 스캔', style: TextStyle(color: Colors.white)),
      ),
      body: SafeArea(
        child: Column(children: [
          const SizedBox(height: 16),
          Text(_hint,
              textAlign: TextAlign.center,
              style: const TextStyle(color: Colors.white, fontSize: 17, fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Text('${_captured.length} / ${_poses.length}',
              style: const TextStyle(color: Colors.white60, fontSize: 13)),
          Expanded(
            child: Center(
              child: _error != null
                  ? Padding(
                      padding: const EdgeInsets.all(24),
                      child: Text(_error!,
                          textAlign: TextAlign.center, style: const TextStyle(color: Colors.white)),
                    )
                  : c == null || !c.value.isInitialized
                      ? const CircularProgressIndicator(color: Colors.white)
                      : LayoutBuilder(builder: (_, box) {
                          final d = math.min(box.maxWidth, box.maxHeight) * 0.82;
                          return SizedBox(
                            width: d + 36,
                            height: d + 36,
                            child: Stack(alignment: Alignment.center, children: [
                              ClipOval(
                                child: SizedBox(
                                  width: d,
                                  height: d,
                                  child: FittedBox(
                                    fit: BoxFit.cover,
                                    child: SizedBox(
                                      width: c.value.previewSize?.height ?? d,
                                      height: c.value.previewSize?.width ?? d,
                                      child: CameraPreview(c),
                                    ),
                                  ),
                                ),
                              ),
                              CustomPaint(
                                size: Size(d + 36, d + 36),
                                painter: _RingPainter(
                                  poses: _poses,
                                  captured: _captured.keys.toSet(),
                                ),
                              ),
                            ]),
                          );
                        }),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 0, 24, 20),
            child: Column(children: [
              Text('정면 → 좌우 → 위아래 순서로 천천히 돌리면 빨라요. 안경은 벗어 주세요.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Colors.white.withValues(alpha: 0.6), fontSize: 12)),
              const SizedBox(height: 14),
              FilledButton(
                onPressed: done ? _finish : null,
                style: FilledButton.styleFrom(
                  disabledBackgroundColor: Colors.white12,
                  disabledForegroundColor: Colors.white38,
                ),
                child: Text(done ? '완료' : '${_needed - _captured.length}칸 더 채워 주세요'),
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}

/// 가운데(점) + 바깥 8칸 링. 찍힌 칸은 초록색.
class _RingPainter extends CustomPainter {
  _RingPainter({required this.poses, required this.captured});
  final List<_Pose> poses;
  final Set<int> captured;

  @override
  void paint(Canvas canvas, Size size) {
    final c = size.center(Offset.zero);
    final r = size.width / 2 - 8;
    const seg = math.pi * 2 / 8;
    for (var i = 0; i < poses.length; i++) {
      final ps = poses[i];
      final on = captured.contains(i);
      if (ps.isCenter) {
        // 정면은 링 안쪽의 얇은 원으로 표시
        canvas.drawCircle(
          c,
          r - 12,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 3
            ..color = on ? AppColors.ok : Colors.white24,
        );
        continue;
      }
      final paint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 10
        ..strokeCap = StrokeCap.round
        ..color = on ? AppColors.ok : Colors.white24;
      canvas.drawArc(Rect.fromCircle(center: c, radius: r), ps.screenAngle - seg / 2 + 0.08,
          seg - 0.16, false, paint);
    }
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.captured.length != captured.length;
}

class _ConvArgs {
  const _ConvArgs({
    required this.bytes,
    required this.width,
    required this.height,
    required this.rowStride,
    required this.rotation,
  });
  final Uint8List bytes;
  final int width;
  final int height;
  final int rowStride;
  final int rotation;

  _ConvArgs withRotation(int r) =>
      _ConvArgs(bytes: bytes, width: width, height: height, rowStride: rowStride, rotation: r);
}

/// NV21 → 회전 → JPEG (별도 isolate에서 실행).
Uint8List _nv21ToJpeg(_ConvArgs a) {
  final w = a.width, h = a.height, stride = a.rowStride, b = a.bytes;
  final frame = stride * h;
  final out = img.Image(width: w, height: h);
  for (var y = 0; y < h; y++) {
    final uvRow = frame + (y >> 1) * stride;
    for (var x = 0; x < w; x++) {
      final yy = b[y * stride + x];
      final uvi = uvRow + (x & ~1);
      if (uvi + 1 >= b.length) continue;
      final v = b[uvi] - 128;
      final u = b[uvi + 1] - 128;
      out.setPixelRgb(
        x,
        y,
        (yy + 1.370705 * v).clamp(0, 255).toInt(),
        (yy - 0.698001 * v - 0.337633 * u).clamp(0, 255).toInt(),
        (yy + 1.732446 * u).clamp(0, 255).toInt(),
      );
    }
  }
  var res = a.rotation == 0 ? out : img.copyRotate(out, angle: a.rotation);
  if (math.max(res.width, res.height) > 960) {
    res = res.width >= res.height ? img.copyResize(res, width: 960) : img.copyResize(res, height: 960);
  }
  return Uint8List.fromList(img.encodeJpg(res, quality: 90));
}

/// 스캔 결과 썸네일 줄(등록 화면에서 사용).
class ScanThumbs extends StatelessWidget {
  const ScanThumbs({super.key, required this.paths});
  final List<String> paths;

  @override
  Widget build(BuildContext context) => SizedBox(
        height: 56,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: paths.length,
          separatorBuilder: (_, _) => const SizedBox(width: 6),
          itemBuilder: (_, i) => ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: Image.file(File(paths[i]), width: 56, height: 56, fit: BoxFit.cover),
          ),
        ),
      );
}
