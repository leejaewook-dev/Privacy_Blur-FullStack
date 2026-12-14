import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import 'data/models.dart';
import 'routes/app_router.dart';

/// 처리 진행·완료 알림(Android).
///
/// - 처리 중: 포그라운드 서비스 알림 "영상 처리 중 · 45%". 서비스가 떠 있는 동안 앱 프로세스가
///   살아 있어서, 다른 앱으로 나가도 작업 목록 폴링(JobsNotifier)이 계속 돈다.
/// - 끝나면: 앱이 화면에 없을 때만 "처리 완료" 알림. 누르면 결과 화면으로 간다.
/// - 한계: 최근 앱 목록에서 앱을 밀어서 종료하면 폴링이 멈춰 완료 알림이 오지 않는다(서버 푸시 아님).
class JobAlerts {
  JobAlerts._();

  static final _local = FlutterLocalNotificationsPlugin();
  static const _icon = 'ic_stat_privacyblur';
  static const _doneChannel = AndroidNotificationChannel(
    'job_done',
    '처리 완료',
    description: '영상 처리가 끝나면 알려 줘요',
    importance: Importance.high,
  );

  static bool _ready = false;
  static bool _askedPermission = false;
  static String? _lastText;
  static String? _launchJobId;

  static bool get _android => !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  static Future<void> init() async {
    if (!_android) return;
    FlutterForegroundTask.init(
      androidNotificationOptions: AndroidNotificationOptions(
        channelId: 'job_progress',
        channelName: '처리 진행',
        channelDescription: '영상 처리 진행률',
        onlyAlertOnce: true,
      ),
      iosNotificationOptions: const IOSNotificationOptions(showNotification: false, playSound: false),
      foregroundTaskOptions: ForegroundTaskOptions(
        eventAction: ForegroundTaskEventAction.nothing(),
        allowWakeLock: true,
        allowWifiLock: true,
      ),
    );
    await _local.initialize(
      settings: const InitializationSettings(android: AndroidInitializationSettings(_icon)),
      onDidReceiveNotificationResponse: (r) => _openResult(r.payload),
    );
    await _local
        .resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()
        ?.createNotificationChannel(_doneChannel);
    final launch = await _local.getNotificationAppLaunchDetails();
    if (launch?.didNotificationLaunchApp ?? false) {
      _launchJobId = launch!.notificationResponse?.payload;
    }
    _ready = true;
  }

  /// 완료 알림을 눌러 앱이 새로 켜졌으면 그 작업 id(한 번만 돌려준다). 인트로가 끝날 때 쓴다.
  static String? takeLaunchJobId() {
    final id = _launchJobId;
    _launchJobId = null;
    return id;
  }

  static void _openResult(String? jobId) {
    if (jobId == null || jobId.isEmpty) return;
    appRouter.push(Routes.result(jobId));
  }

  /// 작업 목록이 바뀔 때마다 호출: 진행 알림 갱신 + 끝난 작업 알림.
  static Future<void> onJobs(List<Job>? before, List<Job> now) async {
    if (!_ready) return;
    final prev = {for (final j in before ?? const <Job>[]) j.id: j};
    for (final j in now) {
      final p = prev[j.id];
      if (p != null && p.status == JobStatus.processing && j.status != JobStatus.processing) {
        await _finished(j);
      }
    }
    await _progress(now.where((j) => j.status == JobStatus.processing).toList());
  }

  static Future<void> _progress(List<Job> running) async {
    if (running.isEmpty) {
      _lastText = null;
      if (await FlutterForegroundTask.isRunningService) await FlutterForegroundTask.stopService();
      return;
    }
    await _ensurePermission();
    final j = running.first;
    final pct = (j.progress * 100).round();
    final title = running.length > 1 ? '영상 ${running.length}개 처리 중 · $pct%' : '영상 처리 중 · $pct%';
    final text = '${j.stage.label} — ${j.fileName}';
    if ('$title|$text' == _lastText) return;
    _lastText = '$title|$text';
    if (await FlutterForegroundTask.isRunningService) {
      await FlutterForegroundTask.updateService(notificationTitle: title, notificationText: text);
    } else {
      await FlutterForegroundTask.startService(
        serviceId: 4801,
        notificationTitle: title,
        notificationText: text,
        notificationIcon: const NotificationIcon(metaDataName: 'kr.privacyblur.NOTIFICATION_ICON'),
        callback: _startCallback,
      );
    }
  }

  static Future<void> _finished(Job j) async {
    // 앱을 보고 있으면 진행 화면이 알아서 결과로 넘어가므로 알림은 생략
    if (WidgetsBinding.instance.lifecycleState == AppLifecycleState.resumed) return;
    final failed = j.status == JobStatus.failed;
    final pending = j.pendingReviewCount;
    await _local.show(
      id: j.id.hashCode & 0x7fffffff,
      title: failed ? '처리 실패' : '처리 완료',
      body: failed
          ? '${j.fileName} — 눌러서 확인하기'
          : pending > 0
              ? '${j.fileName} — 확인할 항목 $pending개가 있어요'
              : '${j.fileName} — 눌러서 결과 보기',
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails(
          _doneChannel.id,
          _doneChannel.name,
          channelDescription: _doneChannel.description,
          importance: Importance.high,
          priority: Priority.high,
          icon: _icon,
        ),
      ),
      payload: j.id,
    );
  }

  static Future<void> _ensurePermission() async {
    if (_askedPermission) return;
    _askedPermission = true;
    if (await FlutterForegroundTask.checkNotificationPermission() != NotificationPermission.granted) {
      await FlutterForegroundTask.requestNotificationPermission();
    }
  }
}

/// 포그라운드 서비스 진입점. 할 일은 없다(알림을 띄워 앱 프로세스를 살려 두는 용도).
@pragma('vm:entry-point')
void _startCallback() {
  FlutterForegroundTask.setTaskHandler(_KeepAliveHandler());
}

class _KeepAliveHandler extends TaskHandler {
  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {}

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp, bool isTimeout) async {}

  @override
  void onNotificationPressed() => FlutterForegroundTask.launchApp();
}
