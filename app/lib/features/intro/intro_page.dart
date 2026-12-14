import 'dart:math' as math;
import 'dart:ui';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../shared/job_alerts.dart';
import '../../shared/routes/app_router.dart';
import '../../ui/theme.dart';

/// 앱 시작 인트로(약 2.4초, 탭하면 건너뜀).
/// 모자이크로 가려진 사람 실루엣 위를 스캔 라인이 지나가며 왼쪽은 선명해지고(등록자),
/// 오른쪽은 모자이크로 남는다(다른 사람) → 앱 아이콘과 같은 모양으로 멈춘 뒤 홈으로.
class IntroPage extends StatefulWidget {
  const IntroPage({super.key});

  @override
  State<IntroPage> createState() => _IntroPageState();
}

class _IntroPageState extends State<IntroPage> with SingleTickerProviderStateMixin {
  late final AnimationController _c =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 2400))
        ..forward()
        ..addStatusListener((s) {
          if (s == AnimationStatus.completed) _goHome();
        });
  bool _left = false;

  void _goHome() {
    if (_left || !mounted) return;
    _left = true;
    context.go(Routes.home);
    // 완료 알림을 눌러 앱이 켜진 경우 → 홈 위에 결과 화면
    final jobId = JobAlerts.takeLaunchJobId();
    if (jobId != null) appRouter.push(Routes.result(jobId));
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  Animation<double> _iv(double a, double b, [Curve curve = Curves.easeOutCubic]) =>
      CurvedAnimation(parent: _c, curve: Interval(a, b, curve: curve));

  @override
  Widget build(BuildContext context) {
    final appear = _iv(0.0, 0.32, Curves.easeOutBack);
    final scan = _iv(0.22, 0.66, Curves.easeInOutCubic);
    final title = _iv(0.55, 0.85);
    final tagline = _iv(0.72, 1.0);
    final glow = _iv(0.0, 1.0, Curves.easeInOut);

    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light,
      child: Scaffold(
        backgroundColor: AppColors.navy,
        body: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: _goHome,
          child: AnimatedBuilder(
            animation: _c,
            builder: (_, _) {
              final size = MediaQuery.sizeOf(context);
              final mark = math.min(size.width * 0.42, 200.0);
              return Stack(children: [
                // 은은하게 퍼지는 보라 빛
                Positioned.fill(
                  child: DecoratedBox(
                    decoration: BoxDecoration(
                      gradient: RadialGradient(
                        center: const Alignment(0, -0.18),
                        radius: 0.55 + 0.25 * glow.value,
                        colors: [
                          AppColors.violet.withValues(alpha: 0.32 * appear.value.clamp(0, 1)),
                          AppColors.navy.withValues(alpha: 0),
                        ],
                      ),
                    ),
                  ),
                ),
                Positioned.fill(child: CustomPaint(painter: _GridPainter(glow.value))),
                Align(
                  alignment: const Alignment(0, -0.18),
                  child: Opacity(
                    opacity: appear.value.clamp(0.0, 1.0),
                    child: Transform.scale(
                      scale: 0.6 + 0.4 * appear.value,
                      child: SizedBox.square(
                        dimension: mark,
                        child: CustomPaint(painter: _MarkPainter(scan.value)),
                      ),
                    ),
                  ),
                ),
                Align(
                  alignment: const Alignment(0, 0.32),
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                    Opacity(
                      opacity: title.value,
                      child: ImageFiltered(
                        imageFilter: ImageFilter.blur(
                            sigmaX: 12 * (1 - title.value), sigmaY: 12 * (1 - title.value)),
                        child: Text(
                          'PrivacyBlur',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 34,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 6 * (1 - title.value) - 0.5,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Opacity(
                      opacity: tagline.value,
                      child: Transform.translate(
                        offset: Offset(0, 12 * (1 - tagline.value)),
                        child: Text(
                          '내 얼굴은 그대로, 다른 사람은 가상 얼굴로',
                          style: TextStyle(
                            color: Colors.white.withValues(alpha: 0.7),
                            fontSize: 15,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                    ),
                  ]),
                ),
              ]);
            },
          ),
        ),
      ),
    );
  }
}

/// 로고 마크: 그라데이션 원 + 사람 실루엣. 스캔 라인 왼쪽은 선명, 오른쪽은 모자이크.
class _MarkPainter extends CustomPainter {
  _MarkPainter(this.scan);

  /// 0: 전부 모자이크 → 1: 가운데까지 선명(최종 = 앱 아이콘 모양)
  final double scan;

  Path _bust(Size s) {
    final u = s.width / 1024;
    final cx = s.width / 2;
    final cy = s.height / 2 + 42 * u * 0.78;
    final k = 0.78; // 원 안 여백
    final hr = 128 * u * k;
    final head = Path()
      ..addOval(Rect.fromCircle(center: Offset(cx, cy - 70 * u * k), radius: hr));
    final top = cy + 95 * u * k;
    final shoulders = Path()
      ..addOval(Rect.fromLTRB(cx - 245 * u * k, top, cx + 245 * u * k, top + 380 * u * k));
    final clip = Path()..addRect(Rect.fromLTRB(0, 0, s.width, cy + 290 * u * k));
    return Path.combine(PathOperation.union, head, Path.combine(PathOperation.intersect, shoulders, clip));
  }

  @override
  void paint(Canvas canvas, Size s) {
    final r = s.width / 2;
    final c = Offset(r, r);
    // 원 + 바깥 빛
    canvas.drawCircle(
      c,
      r * 1.02,
      Paint()
        ..color = AppColors.violet.withValues(alpha: 0.45)
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 28),
    );
    canvas.drawCircle(c, r, Paint()..shader = AppColors.brand.createShader(Offset.zero & s));

    final bust = _bust(s);
    final scanX = s.width * 0.5 * scan; // 0 → 가운데
    final white = Paint()..color = Colors.white;

    // 왼쪽(스캔 지나간 곳): 선명한 실루엣
    canvas.save();
    canvas.clipRect(Rect.fromLTRB(0, 0, scanX - s.width * 0.007, s.height));
    canvas.drawPath(bust, white);
    canvas.restore();

    // 오른쪽: 모자이크 블록(블록 크기는 스캔이 진행될수록 작아짐)
    final block = s.width * (0.075 - 0.032 * scan);
    final inset = block * 0.08;
    final x0 = scanX + s.width * 0.007;
    for (double y = 0; y < s.height; y += block) {
      for (double x = x0; x < s.width; x += block) {
        // 블록 안 9점 표본으로 실루엣이 덮는 비율 → 투명도
        var hit = 0;
        for (var i = 0; i < 3; i++) {
          for (var j = 0; j < 3; j++) {
            if (bust.contains(Offset(x + block * (i + 0.5) / 3, y + block * (j + 0.5) / 3))) hit++;
          }
        }
        if (hit == 0) continue;
        canvas.drawRRect(
          RRect.fromRectAndRadius(
            Rect.fromLTWH(x + inset, y + inset, block - inset * 2, block - inset * 2),
            Radius.circular(block * 0.18),
          ),
          Paint()..color = Colors.white.withValues(alpha: (hit / 9) * 0.95),
        );
      }
    }

    // 스캔 라인(진행 중일 때만)
    if (scan > 0.01 && scan < 0.995) {
      final line = Rect.fromLTWH(scanX - 1.5, s.height * 0.12, 3, s.height * 0.76);
      canvas.drawRRect(
        RRect.fromRectAndRadius(line.inflate(6), const Radius.circular(8)),
        Paint()
          ..color = const Color(0xFFB9A8FF).withValues(alpha: 0.55)
          ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 10),
      );
      canvas.drawRRect(
        RRect.fromRectAndRadius(line, const Radius.circular(2)),
        Paint()..color = Colors.white,
      );
    }
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.scan != scan;
}

/// 배경의 희미한 픽셀 격자(천천히 반짝임).
class _GridPainter extends CustomPainter {
  _GridPainter(this.t);
  final double t;

  @override
  void paint(Canvas canvas, Size s) {
    const step = 28.0;
    final rnd = math.Random(7);
    for (double y = 0; y < s.height; y += step) {
      for (double x = 0; x < s.width; x += step) {
        final phase = rnd.nextDouble();
        final a = (math.sin((t * 2 + phase) * math.pi * 2) + 1) / 2;
        final dist = (Offset(x, y) - Offset(s.width / 2, s.height * 0.41)).distance / s.width;
        final o = (0.05 * a * (1 - dist).clamp(0.0, 1.0));
        if (o < 0.006) continue;
        canvas.drawRRect(
          RRect.fromRectAndRadius(Rect.fromLTWH(x + 6, y + 6, step - 12, step - 12), const Radius.circular(3)),
          Paint()..color = Colors.white.withValues(alpha: o),
        );
      }
    }
  }

  @override
  bool shouldRepaint(_GridPainter old) => old.t != t;
}
