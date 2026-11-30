import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/env.dart';
import 'data/api_privacy_repository.dart';
import 'data/local_store.dart';
import 'data/mock_privacy_repository.dart';
import 'data/models.dart';
import 'data/privacy_repository.dart';

/// main()에서 열어 override 한다.
final localStoreProvider = Provider<LocalStore>((ref) => throw UnimplementedError());

final repositoryProvider = Provider<PrivacyRepository>((ref) {
  if (Env.useMock) return MockPrivacyRepository(ref.watch(localStoreProvider));
  return ApiPrivacyRepository();
});

// ---------------- 등록자 ----------------

final peopleProvider = AsyncNotifierProvider<PeopleNotifier, List<Person>>(PeopleNotifier.new);

class PeopleNotifier extends AsyncNotifier<List<Person>> {
  PrivacyRepository get _repo => ref.read(repositoryProvider);

  @override
  Future<List<Person>> build() => _repo.listPeople();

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
    final jobs = await _repo.listJobs();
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
  final repo = ref.read(repositoryProvider);
  while (true) {
    final job = await repo.getJob(id);
    yield job;
    if (job.status != JobStatus.processing) break;
    await Future<void>.delayed(const Duration(milliseconds: 800));
  }
});
