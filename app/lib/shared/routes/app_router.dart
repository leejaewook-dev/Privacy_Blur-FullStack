import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../features/camera/camera_preview_page.dart';
import '../../features/home/home_page.dart';
import '../../features/intro/intro_page.dart';
import '../../features/job/job_progress_page.dart';
import '../../features/job/job_result_page.dart';
import '../../features/job/manual_mask_page.dart';
import '../../features/job/new_job_page.dart';
import '../../features/job/review_page.dart';
import '../../features/people/people_page.dart';
import '../../features/people/person_register_page.dart';

class Routes {
  static const intro = '/intro';
  static const home = '/';
  static const people = '/people';
  static const personNew = '/people/new';
  static const jobNew = '/jobs/new';
  static const camera = '/camera';
  static String job(String id) => '/jobs/$id';
  static String result(String id) => '/jobs/$id/result';
  static String review(String id) => '/jobs/$id/review';
  static String manual(String id) => '/jobs/$id/manual';
}

/// 화면 전환: 살짝 오른쪽에서 밀려오며 나타남(뒤 화면은 살짝 어두워짐).
Page<void> _page(GoRouterState s, Widget child) => CustomTransitionPage<void>(
      key: s.pageKey,
      child: child,
      transitionDuration: const Duration(milliseconds: 320),
      reverseTransitionDuration: const Duration(milliseconds: 260),
      transitionsBuilder: (_, anim, sec, child) {
        final a = CurvedAnimation(parent: anim, curve: Curves.easeOutCubic, reverseCurve: Curves.easeInCubic);
        return FadeTransition(
          opacity: a,
          child: SlideTransition(
            position: Tween(begin: const Offset(0.06, 0), end: Offset.zero).animate(a),
            child: child,
          ),
        );
      },
    );

/// 인트로 → 홈: 천천히 겹쳐 사라짐.
Page<void> _fadePage(GoRouterState s, Widget child) => CustomTransitionPage<void>(
      key: s.pageKey,
      child: child,
      transitionDuration: const Duration(milliseconds: 600),
      transitionsBuilder: (_, anim, _, child) =>
          FadeTransition(opacity: CurvedAnimation(parent: anim, curve: Curves.easeOut), child: child),
    );

final appRouter = GoRouter(
  initialLocation: Routes.intro,
  routes: [
    GoRoute(path: Routes.intro, pageBuilder: (_, s) => _fadePage(s, const IntroPage())),
    GoRoute(path: Routes.home, pageBuilder: (_, s) => _fadePage(s, const HomePage())),
    GoRoute(path: Routes.people, pageBuilder: (_, s) => _page(s, const PeoplePage())),
    GoRoute(path: Routes.personNew, pageBuilder: (_, s) => _page(s, const PersonRegisterPage())),
    GoRoute(
      path: Routes.jobNew,
      pageBuilder: (_, s) => _page(s, NewJobPage(initialVideoPath: s.extra as String?)),
    ),
    GoRoute(path: Routes.camera, pageBuilder: (_, s) => _page(s, const CameraPreviewPage())),
    GoRoute(
      path: '/jobs/:id',
      pageBuilder: (_, s) => _page(s, JobProgressPage(jobId: s.pathParameters['id']!)),
      routes: [
        GoRoute(
          path: 'result',
          pageBuilder: (_, s) => _page(s, JobResultPage(jobId: s.pathParameters['id']!)),
        ),
        GoRoute(
          path: 'review',
          pageBuilder: (_, s) => _page(s, ReviewPage(jobId: s.pathParameters['id']!)),
        ),
        GoRoute(
          path: 'manual',
          pageBuilder: (_, s) => _page(s, ManualMaskPage(jobId: s.pathParameters['id']!)),
        ),
      ],
    ),
  ],
);
