import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'shared/data/local_store.dart';
import 'shared/job_alerts.dart';
import 'shared/providers.dart';
import 'shared/routes/app_router.dart';
import 'ui/theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final store = await LocalStore.open();
  await JobAlerts.init();
  runApp(ProviderScope(
    overrides: [localStoreProvider.overrideWithValue(store)],
    child: const PrivacyBlurApp(),
  ));
}

class PrivacyBlurApp extends ConsumerWidget {
  const PrivacyBlurApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // 작업 목록이 바뀔 때마다 진행·완료 알림 갱신(앱을 나가 있어도 폴링이 계속 돈다)
    ref.listen(jobsProvider, (prev, next) {
      final jobs = next.value;
      if (jobs != null) JobAlerts.onJobs(prev?.value, jobs);
    });
    return MaterialApp.router(
      title: 'PrivacyBlur',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      routerConfig: appRouter,
      locale: const Locale('ko'),
      supportedLocales: const [Locale('ko'), Locale('en')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
    );
  }
}
