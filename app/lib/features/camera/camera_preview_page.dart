import 'dart:async';

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:google_mlkit_face_detection/google_mlkit_face_detection.dart';

import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';
import '../../ui/widgets.dart';

/// 촬영 미리보기: 기기 안(ML Kit)에서 얼굴을 실시간 탐지해 가려질 영역을 보여준다.
/// 등록자 판별은 서버에서 하므로, 미리보기에서는 찾은 얼굴을 모두 표시한다.
class CameraPreviewPage extends StatefulWidget {
  const CameraPreviewPage({super.key});

  @override
  State<CameraPreviewPage> createState() => _CameraPreviewPageState();
}

class _CameraPreviewPageState extends State<CameraPreviewPage> with WidgetsBindingObserver {
  List<CameraDescription> _cameras = [];
  int _camIndex = 0;
  CameraController? _controller;
  final _detector = FaceDetector(
    options: FaceDetectorOptions(performanceMode: FaceDetectorMode.fast, enableTracking: true),
  );

  List<Face> _faces = [];
  Size? _imageSize;
  bool _busy = false;
  bool _recording = false;
  String? _error;
  int _lastMs = 0;
  final Stopwatch _recordWatch = Stopwatch();
  Timer? _tick;

  static const _orientations = {
    DeviceOrientation.portraitUp: 0,
    DeviceOrientation.landscapeLeft: 90,
    DeviceOrientation.portraitDown: 180,
    DeviceOrientation.landscapeRight: 270,
  };

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _init();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _tick?.cancel();
    _controller?.dispose();
    _detector.close();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final c = _controller;
    if (c == null || !c.value.isInitialized) return;
    if (state == AppLifecycleState.inactive) {
      if (_recording) return;
      c.dispose();
      _controller = null;
      if (mounted) setState(() {});
    } else if (state == AppLifecycleState.resumed) {
      _start();
    }
  }

  Future<void> _init() async {
    try {
      _cameras = await availableCameras();
      if (_cameras.isEmpty) {
        setState(() => _error = '사용할 수 있는 카메라가 없어요');
        return;
      }
      final back = _cameras.indexWhere((c) => c.lensDirection == CameraLensDirection.back);
      _camIndex = back < 0 ? 0 : back;
      await _start();
    } catch (e) {
      setState(() => _error = '카메라를 열 수 없어요: $e');
    }
  }

  Future<void> _start() async {
    final old = _controller;
    _controller = null;
    await old?.dispose();
    final c = CameraController(
      _cameras[_camIndex],
      ResolutionPreset.high,
      enableAudio: true,
      imageFormatGroup: ImageFormatGroup.nv21,
    );
    try {
      await c.initialize();
      await c.startImageStream(_onImage);
      if (!mounted) return;
      setState(() {
        _controller = c;
        _faces = [];
        _error = null;
      });
    } on CameraException catch (e) {
      setState(() => _error = e.code == 'CameraAccessDenied'
          ? '카메라 권한이 필요해요. 설정에서 허용해 주세요.'
          : '카메라를 열 수 없어요: ${e.description}');
    }
  }

  Future<void> _onImage(CameraImage image) async {
    // 약 8fps로만 탐지해 발열·배터리 부담을 줄인다.
    final now = DateTime.now().millisecondsSinceEpoch;
    if (_busy || now - _lastMs < 120) return;
    _busy = true;
    _lastMs = now;
    try {
      final input = _toInputImage(image);
      if (input == null) return;
      final faces = await _detector.processImage(input);
      if (!mounted) return;
      setState(() {
        _faces = faces;
        _imageSize = Size(image.width.toDouble(), image.height.toDouble());
      });
    } catch (_) {
      // 프레임 하나 실패는 무시
    } finally {
      _busy = false;
    }
  }

  InputImage? _toInputImage(CameraImage image) {
    final c = _controller;
    if (c == null) return null;
    final camera = _cameras[_camIndex];
    InputImageRotation? rotation;
    if (defaultTargetPlatform == TargetPlatform.android) {
      final deviceDeg = _orientations[c.value.deviceOrientation] ?? 0;
      final comp = camera.lensDirection == CameraLensDirection.front
          ? (camera.sensorOrientation + deviceDeg) % 360
          : (camera.sensorOrientation - deviceDeg + 360) % 360;
      rotation = InputImageRotationValue.fromRawValue(comp);
    } else {
      rotation = InputImageRotationValue.fromRawValue(camera.sensorOrientation);
    }
    final format = InputImageFormatValue.fromRawValue(image.format.raw);
    if (rotation == null || format == null || image.planes.length != 1) return null;
    final plane = image.planes.first;
    return InputImage.fromBytes(
      bytes: plane.bytes,
      metadata: InputImageMetadata(
        size: Size(image.width.toDouble(), image.height.toDouble()),
        rotation: rotation,
        format: format,
        bytesPerRow: plane.bytesPerRow,
      ),
    );
  }

  Future<void> _switchCamera() async {
    if (_cameras.length < 2 || _recording) return;
    _camIndex = (_camIndex + 1) % _cameras.length;
    await _start();
  }

  Future<void> _toggleRecord() async {
    final c = _controller;
    if (c == null) return;
    if (!_recording) {
      try {
        await c.stopImageStream();
        // 녹화 중에도 프레임을 받아 얼굴 표시를 계속한다.
        await c.startVideoRecording(onAvailable: _onImage);
        _recordWatch
          ..reset()
          ..start();
        _tick = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
        setState(() => _recording = true);
      } catch (e) {
        if (mounted) showSnack(context, '녹화를 시작하지 못했어요: $e');
        await c.startImageStream(_onImage);
      }
    } else {
      try {
        final file = await c.stopVideoRecording();
        _tick?.cancel();
        _recordWatch.stop();
        setState(() => _recording = false);
        if (!mounted) return;
        await context.push(Routes.jobNew, extra: file.path);
        if (mounted) await _start();
      } catch (e) {
        if (mounted) showSnack(context, '녹화를 저장하지 못했어요: $e');
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = _controller;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: const Text('촬영 미리보기', style: TextStyle(color: Colors.white)),
      ),
      body: Column(children: [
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
                    : CameraPreview(
                        c,
                        child: CustomPaint(
                          painter: _FacePainter(
                            faces: _faces,
                            imageSize: _imageSize,
                            rotation: _cameras[_camIndex].sensorOrientation,
                            mirror: _cameras[_camIndex].lensDirection == CameraLensDirection.front,
                          ),
                        ),
                      ),
          ),
        ),
        Container(
          color: Colors.black,
          padding: const EdgeInsets.fromLTRB(24, 12, 24, 28),
          child: Column(children: [
            Text(
              _recording
                  ? '● 녹화 중 ${formatMs(_recordWatch.elapsedMilliseconds)}'
                  : '얼굴 ${_faces.length}개 · 등록자 판별은 처리할 때 해요',
              style: TextStyle(
                  color: _recording ? AppColors.warn : Colors.white70,
                  fontWeight: _recording ? FontWeight.w700 : FontWeight.normal),
            ),
            const SizedBox(height: 16),
            Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
              const SizedBox(width: 48),
              GestureDetector(
                onTap: _toggleRecord,
                child: Container(
                  width: 74,
                  height: 74,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    border: Border.all(color: Colors.white, width: 4),
                  ),
                  padding: const EdgeInsets.all(6),
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 200),
                    decoration: BoxDecoration(
                      color: AppColors.warn,
                      borderRadius: BorderRadius.circular(_recording ? 8 : 40),
                    ),
                    margin: EdgeInsets.all(_recording ? 14 : 0),
                  ),
                ),
              ),
              IconButton(
                onPressed: _cameras.length < 2 || _recording ? null : _switchCamera,
                icon: const Icon(Icons.cameraswitch_outlined, color: Colors.white, size: 30),
              ),
            ]),
          ]),
        ),
      ]),
    );
  }
}

/// 이미지 좌표의 얼굴 박스를 미리보기 좌표로 변환해 그린다.
class _FacePainter extends CustomPainter {
  _FacePainter({
    required this.faces,
    required this.imageSize,
    required this.rotation,
    required this.mirror,
  });

  final List<Face> faces;
  final Size? imageSize;
  final int rotation;
  final bool mirror;

  @override
  void paint(Canvas canvas, Size size) {
    final img = imageSize;
    if (img == null) return;
    // 세로 화면에서 센서가 90/270도면 가로·세로가 바뀐다.
    final rotated = rotation == 90 || rotation == 270;
    final w = rotated ? img.height : img.width;
    final h = rotated ? img.width : img.height;
    final sx = size.width / w;
    final sy = size.height / h;

    final fill = Paint()..color = Colors.black.withValues(alpha: 0.45);
    final stroke = Paint()
      ..color = AppColors.text
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2.5;

    for (final f in faces) {
      final b = f.boundingBox;
      var left = b.left * sx;
      var right = b.right * sx;
      if (mirror) {
        final l = size.width - right;
        right = size.width - left;
        left = l;
      }
      final r = Rect.fromLTRB(left, b.top * sy, right, b.bottom * sy);
      final rr = RRect.fromRectAndRadius(r, const Radius.circular(10));
      canvas.drawRRect(rr, fill);
      canvas.drawRRect(rr, stroke);
      final tp = TextPainter(
        text: const TextSpan(
          text: '가려질 수 있음',
          style: TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w600),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      tp.paint(canvas, Offset(r.left + 4, r.top - tp.height - 2));
    }
  }

  @override
  bool shouldRepaint(_FacePainter old) => old.faces != faces || old.imageSize != imageSize;
}
