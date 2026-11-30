import 'package:go_router/go_router.dart';

import '../../features/camera/camera_preview_page.dart';
import '../../features/home/home_page.dart';
import '../../features/job/job_progress_page.dart';
import '../../features/job/job_result_page.dart';
import '../../features/job/manual_mask_page.dart';
import '../../features/job/new_job_page.dart';
import '../../features/job/review_page.dart';
import '../../features/people/people_page.dart';
import '../../features/people/person_register_page.dart';

class Routes {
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

final appRouter = GoRouter(
  initialLocation: Routes.home,
  routes: [
    GoRoute(path: Routes.home, builder: (_, _) => const HomePage()),
    GoRoute(path: Routes.people, builder: (_, _) => const PeoplePage()),
    GoRoute(path: Routes.personNew, builder: (_, _) => const PersonRegisterPage()),
    GoRoute(
      path: Routes.jobNew,
      builder: (_, s) => NewJobPage(initialVideoPath: s.extra as String?),
    ),
    GoRoute(path: Routes.camera, builder: (_, _) => const CameraPreviewPage()),
    GoRoute(
      path: '/jobs/:id',
      builder: (_, s) => JobProgressPage(jobId: s.pathParameters['id']!),
      routes: [
        GoRoute(
          path: 'result',
          builder: (_, s) => JobResultPage(jobId: s.pathParameters['id']!),
        ),
        GoRoute(
          path: 'review',
          builder: (_, s) => ReviewPage(jobId: s.pathParameters['id']!),
        ),
        GoRoute(
          path: 'manual',
          builder: (_, s) => ManualMaskPage(jobId: s.pathParameters['id']!),
        ),
      ],
    ),
  ],
);
