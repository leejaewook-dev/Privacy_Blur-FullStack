import 'dart:async';
import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/env.dart';
import 'data/api_privacy_repository.dart';
import 'data/local_store.dart';
import 'data/mock_privacy_repository.dart';
import 'data/models.dart';
import 'data/privacy_repository.dart';

/// main()에서 열어 override 한다.
final localStoreProvider = Provider<LocalStore>((ref) => throw UnimplementedError());

/// 서버 주소(앱 안에서 바꿀 수 있음, 기본값은 빌드 시 BASE_URL).
final serverUrlProvider = NotifierProvider<ServerUrlNotifier, String>(ServerUrlNotifier.new);

class ServerUrlNotifier extends Notifier<String> {
  static const _key = 'server_url';

  @override
  String build() => ref.read(localStoreProvider).getString(_key) ?? Env.baseUrl;

  Future<void> set(String url) async {
    final v = url.trim().replaceAll(RegExp(r'/+$'), '');
    await ref.read(localStoreProvider).putString(_key, v);
    state = v;
  }
}

/// 이 폰의 고유번호(처음 실행 때 무작위로 만들어 저장). 서버가 등록자·작업을 기기별로 나누는 데 쓴다.
/// 로그인·개인정보 없이 "내 폰에서 만든 것만 보이게" 하는 용도. 앱을 지우면 새 번호가 된다.
final deviceIdProvider = Provider<String>((ref) {
  final store = ref.watch(localStoreProvider);
  final saved = store.getString('device_id');
  if (saved != null && saved.length >= 16) return saved;
  final r = Random.secure();
  final id = List.generate(16, (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
  store.putString('device_id', id);
  return id;
});

final repositoryProvider = Provider<PrivacyRepository>((ref) {
  if (Env.useMock) return MockPrivacyRepository(ref.watch(localStoreProvider));
  return ApiPrivacyRepository(baseUrl: ref.watch(serverUrlProvider), deviceId: ref.watch(deviceIdProvider));
});

// ---------------- 등록자 ----------------

final peopleProvider = AsyncNotifierProvider<PeopleNotifier, List<Person>>(PeopleNotifier.new);

class PeopleNotifier extends AsyncNotifier<List<Person>> {
  PrivacyRepository get _repo => ref.read(repositoryProvider);

  @override
  Future<List<Person>> build() => ref.watch(repositoryProvider).listPeople();

  Future<void> register(String name, List<String> photoPaths) async {
    await _repo.registerPerson(name: name, photoPaths: photoPaths);
    state = AsyncData(await _repo.listPeople());
  }

  Future<void> remove(String id) async {
    await _repo.deletePerson(id);
    state = AsyncData(await _repo.listPeople());
  }
}

// ---------------- 작업 목록 ----------------

final jobsProvider = AsyncNotifierProvider<JobsNotifier, List<Job>>(JobsNotifier.new);

class JobsNotifier extends AsyncNotifier<List<Job>> {
  PrivacyRepository get _repo => ref.read(repositoryProvider);
  Timer? _poll;

  @override
  Future<List<Job>> build() async {
    ref.onDispose(() => _poll?.cancel());
    final jobs = await ref.watch(repositoryProvider).listJobs(); // 서버 주소가 바뀌면 다시 불러옴
    _schedule(jobs);
    return jobs;
  }

  /// 처리 중인 작업이 있으면 2초마다 목록 갱신.
  void _schedule(List<Job> jobs) {
    _poll?.cancel();
    if (jobs.any((j) => j.status == JobStatus.processing)) {
      _poll = Timer(const Duration(seconds: 2), refresh);
    }
  }

  Future<void> refresh() async {
    final jobs = await _repo.listJobs();
    state = AsyncData(jobs);
    _schedule(jobs);
  }

  Future<Job> create({
    required String videoPath,
    required int durationMs,
    required JobOptions options,
  }) async {
    final job =
        await _repo.createJob(videoPath: videoPath, durationMs: durationMs, options: options);
    await refresh();
    return job;
  }

  Future<void> remove(String id) async {
    await _repo.deleteJob(id);
    await refresh();
  }
}

// ---------------- 작업 단건(진행률 폴링) ----------------

final jobProvider = StreamProvider.autoDispose.family<Job, String>((ref, id) async* {
  final repo = ref.watch(repositoryProvider);
  while (true) {
    final job = await repo.getJob(id);
    yield job;
    if (job.status != JobStatus.processing) break;
    await Future<void>.delayed(const Duration(milliseconds: 800));
  }
});
