import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../shared/data/models.dart';

/// 처리 단계마다 바뀌는 움직이는 그림(진행 링 가운데).
/// 업로드 → 밝기 보정 → 얼굴 탐지 → 등록자 판별 → 민감 텍스트 → 가상 얼굴 합성 → 완료
class StageArt extends StatelessWidget {
  const StageArt({super.key, required this.stage, this.done = false, this.failed = false, this.size = 112});

  final JobStage stage;
  final bool done;
  final bool failed;
  final double size;

  @override
  Widget build(BuildContext context) {
    final key = failed ? 'failed' : done ? 'done' : stage.name;
    return SizedBox.square(
      dimension: size,
      child: AnimatedSwitcher(
        duration: const Duration(milliseconds: 550),
        switchInCurve: Curves.easeOutBack,
        switchOutCurve: Curves.easeIn,
        transitionBuilder: (child, a) => FadeTransition(
          opacity: a,
          child: ScaleTransition(scale: Tween(begin: 0.7, end: 1.0).animate(a), child: child),
        ),
        child: KeyedSubtree(key: ValueKey(key), child: _scene(key)),
      ),
    );
  }

  Widget _scene(String key) => switch (key) {
        'failed' => _Static(icon: Icons.error_outline, size: size),
        'done' => _Done(size: size),
        'upload' => _Upload(size: size),
        'enhance' => _Enhance(size: size),
        'detect' => _Detect(size: size),
        'identify' => _Identify(size: size),
        'text' => _Text(size: size),
        _ => _Compose(size: size),
      };
}

const _white = Colors.white;

/// 반복 애니메이션 공통: t는 0→1을 [period]마다 반복.
class _Loop extends StatefulWidget {
  const _Loop({required this.builder, this.period = const Duration(milliseconds: 1800)});
  final Widget Function(double t) builder;
  final Duration period;

  @override
  State<_Loop> createState() => _LoopState();
}

class _LoopState extends State<_Loop> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(vsync: this, duration: widget.period)..repeat();

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      AnimatedBuilder(animation: _c, builder: (_, _) => widget.builder(_c.value));
}

/// 0→1→0 왕복 값.
double _pingPong(double t) => 1 - (2 * t - 1).abs();

// ---------------- 1. 업로드: 구름으로 화살표가 계속 올라감 ----------------
class _Upload extends StatelessWidget {
  const _Upload({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 1300),
        builder: (t) => Stack(alignment: Alignment.center, children: [
          Icon(Icons.cloud_outlined, size: size * 0.82, color: _white),
          Transform.translate(
            offset: Offset(0, size * (0.22 - 0.3 * Curves.easeOut.transform(t))),
            child: Opacity(
              opacity: (1 - t).clamp(0.0, 1.0),
              child: Icon(Icons.arrow_upward_rounded, size: size * 0.34, color: _white),
            ),
          ),
        ]),
      );
}

// ---------------- 2. 밝기 분석·저조도 보정: 달 → 해, 빛이 퍼짐 ----------------
class _Enhance extends StatelessWidget {
  const _Enhance({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 2400),
        builder: (t) {
          final p = Curves.easeInOut.transform(_pingPong(t)); // 0=어두움, 1=밝음
          return Stack(alignment: Alignment.center, children: [
            Container(
              width: size * (0.35 + 0.35 * p),
              height: size * (0.35 + 0.35 * p),
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                boxShadow: [BoxShadow(color: Colors.amber.withValues(alpha: 0.45 * p), blurRadius: 30 * p, spreadRadius: 6 * p)],
              ),
            ),
            Opacity(
              opacity: 1 - p,
              child: Icon(Icons.dark_mode_outlined, size: size * 0.6, color: _white.withValues(alpha: 0.7)),
            ),
            Opacity(
              opacity: p,
              child: Transform.rotate(
                angle: t * math.pi / 2,
                child: Icon(Icons.wb_sunny_rounded, size: size * 0.66, color: Color.lerp(_white, const Color(0xFFFFE08A), p)),
              ),
            ),
          ]);
        },
      );
}

// ---------------- 3. 얼굴 탐지·추적: 탐지 상자 + 스캔 라인 ----------------
class _Detect extends StatelessWidget {
  const _Detect({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 1600),
        builder: (t) => Stack(alignment: Alignment.center, children: [
          Icon(Icons.face_outlined, size: size * 0.62, color: _white),
          CustomPaint(size: Size.square(size * 0.86), painter: _BracketPainter(0.75 + 0.25 * _pingPong(t))),
          Positioned(
            top: size * (0.1 + 0.8 * Curves.easeInOut.transform(_pingPong(t))),
            child: Container(
              width: size * 0.78,
              height: 3,
              decoration: BoxDecoration(
                color: const Color(0xFF67E8F9),
                borderRadius: BorderRadius.circular(2),
                boxShadow: const [BoxShadow(color: Color(0xFF67E8F9), blurRadius: 10, spreadRadius: 1)],
              ),
            ),
          ),
        ]),
      );
}

/// 얼굴 탐지 상자의 네 모서리.
class _BracketPainter extends CustomPainter {
  _BracketPainter(this.alpha);
  final double alpha;

  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..color = _white.withValues(alpha: alpha)
      ..strokeWidth = 3.5
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    final l = s.width * 0.22;
    final w = s.width, h = s.height;
    for (final (x, y, dx, dy) in [(0.0, 0.0, 1.0, 1.0), (w, 0.0, -1.0, 1.0), (0.0, h, 1.0, -1.0), (w, h, -1.0, -1.0)]) {
      canvas.drawLine(Offset(x, y), Offset(x + dx * l, y), p);
      canvas.drawLine(Offset(x, y), Offset(x, y + dy * l), p);
    }
  }

  @override
  bool shouldRepaint(_BracketPainter old) => old.alpha != alpha;
}

// ---------------- 4. 등록자 판별: 회전하는 인식 링 + 확인 배지 ----------------
class _Identify extends StatelessWidget {
  const _Identify({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 2000),
        builder: (t) {
          final badge = t < 0.45 ? 0.0 : Curves.elasticOut.transform(((t - 0.45) / 0.4).clamp(0.0, 1.0));
          return Stack(alignment: Alignment.center, children: [
            Transform.rotate(
              angle: t * 2 * math.pi,
              child: CustomPaint(size: Size.square(size * 0.9), painter: _DashRingPainter()),
            ),
            Icon(Icons.person_rounded, size: size * 0.58, color: _white),
            Positioned(
              right: size * 0.1,
              bottom: size * 0.12,
              child: Transform.scale(
                scale: badge,
                child: Container(
                  decoration: const BoxDecoration(color: Color(0xFF34D399), shape: BoxShape.circle),
                  padding: const EdgeInsets.all(3),
                  child: Icon(Icons.check_rounded, size: size * 0.2, color: _white),
                ),
              ),
            ),
          ]);
        },
      );
}

class _DashRingPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size s) {
    final p = Paint()
      ..color = _white.withValues(alpha: 0.85)
      ..strokeWidth = 3
      ..strokeCap = StrokeCap.round
      ..style = PaintingStyle.stroke;
    final rect = Offset.zero & s;
    const n = 12;
    for (var i = 0; i < n; i++) {
      canvas.drawArc(rect.deflate(2), i * 2 * math.pi / n, math.pi / n * 0.9, false, p);
    }
  }

  @override
  bool shouldRepaint(_DashRingPainter old) => false;
}

// ---------------- 5. 민감 텍스트: 문서 줄을 돋보기가 훑고 지나간 줄이 가려짐 ----------------
class _Text extends StatelessWidget {
  const _Text({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 2200),
        builder: (t) {
          final w = size * 0.62;
          Widget line(double frac, {bool sensitive = false, double cover = 0}) => Container(
                width: w * frac,
                height: size * 0.07,
                margin: EdgeInsets.symmetric(vertical: size * 0.035),
                child: Stack(children: [
                  Container(
                    decoration: BoxDecoration(
                      color: _white.withValues(alpha: 0.85),
                      borderRadius: BorderRadius.circular(3),
                    ),
                  ),
                  if (sensitive)
                    FractionallySizedBox(
                      widthFactor: cover,
                      child: Container(
                        decoration: BoxDecoration(
                          color: const Color(0xFF1E1B4B).withValues(alpha: 0.85),
                          borderRadius: BorderRadius.circular(3),
                        ),
                      ),
                    ),
                ]),
              );
          final sweep = Curves.easeInOut.transform((t / 0.7).clamp(0.0, 1.0));
          return Stack(alignment: Alignment.center, children: [
            Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              line(1.0),
              line(0.8, sensitive: true, cover: sweep),
              line(0.95),
              line(0.6, sensitive: true, cover: ((sweep - 0.3) / 0.7).clamp(0.0, 1.0)),
            ]),
            Positioned(
              left: size * 0.12 + w * 0.8 * sweep,
              top: size * 0.3,
              child: Icon(Icons.search_rounded, size: size * 0.34, color: const Color(0xFF67E8F9)),
            ),
          ]);
        },
      );
}

// ---------------- 6. 가리기 합성: 얼굴이 가상 얼굴로 바뀌며 반짝임 ----------------
class _Compose extends StatelessWidget {
  const _Compose({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => _Loop(
        period: const Duration(milliseconds: 2400),
        builder: (t) {
          final p = Curves.easeInOut.transform(_pingPong(t));
          Widget sparkle(double dx, double dy, double phase) {
            final s = _pingPong((t + phase) % 1.0);
            return Positioned(
              left: size * dx,
              top: size * dy,
              child: Opacity(
                opacity: s,
                child: Transform.scale(scale: 0.5 + 0.5 * s, child: Icon(Icons.auto_awesome, size: size * 0.2, color: const Color(0xFFFFE08A))),
              ),
            );
          }

          return Stack(alignment: Alignment.center, children: [
            Opacity(opacity: 1 - p, child: Icon(Icons.face_outlined, size: size * 0.66, color: _white)),
            Opacity(opacity: p, child: Icon(Icons.face_retouching_natural, size: size * 0.66, color: _white)),
            sparkle(0.08, 0.1, 0.0),
            sparkle(0.7, 0.05, 0.33),
            sparkle(0.74, 0.68, 0.66),
          ]);
        },
      );
}

// ---------------- 완료 / 실패 ----------------
class _Done extends StatelessWidget {
  const _Done({required this.size});
  final double size;

  @override
  Widget build(BuildContext context) => TweenAnimationBuilder<double>(
        tween: Tween(begin: 0, end: 1),
        duration: const Duration(milliseconds: 700),
        curve: Curves.elasticOut,
        builder: (_, v, _) => Transform.scale(
          scale: v,
          child: Icon(Icons.check_circle_rounded, size: size * 0.72, color: _white),
        ),
      );
}

class _Static extends StatelessWidget {
  const _Static({required this.icon, required this.size});
  final IconData icon;
  final double size;

  @override
  Widget build(BuildContext context) => Center(child: Icon(icon, size: size * 0.66, color: _white));
}
