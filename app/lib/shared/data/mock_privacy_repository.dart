import 'dart:io';
import 'dart:math';

import 'package:path/path.dart' as p;
import 'package:uuid/uuid.dart';

import 'local_store.dart';
import 'models.dart';
import 'privacy_repository.dart';

/// 서버 없이 처리 흐름을 흉내 내는 저장소.
///
/// - 사진·영상은 앱 폴더로 복사한다(업로드 대신).
/// - 진행률은 작업 생성 시각으로부터 경과 시간으로 계산한다.
/// - 결과 영상은 원본을 그대로 쓰고, 리포트·확인 필요 항목은 예시 데이터로 만든다.
class MockPrivacyRepository implements PrivacyRepository {
  MockPrivacyRepository(this._store);

  final LocalStore _store;
  static const _uuid = Uuid();

  static const _stageSeconds = {
    JobStage.upload: 1.5,
    JobStage.enhance: 1.5,
    JobStage.detect: 3.0,
    JobStage.identify: 2.0,
    JobStage.text: 2.0,
    JobStage.compose: 2.0,
  };

  // ---------------- 등록자 ----------------

  @override
  Future<List<Person>> listPeople() async =>
      _store.list('people').map(Person.fromJson).toList();

  @override
  Future<Person> registerPerson({required String name, required List<String> photoPaths}) async {
    final id = _uuid.v4();
    final dir = await _store.subDir(p.join('faces', id));
    final copied = <String>[];
    for (var i = 0; i < photoPaths.length; i++) {
      final ext = p.extension(photoPaths[i]).isEmpty ? '.jpg' : p.extension(photoPaths[i]);
      final dst = p.join(dir.path, 'photo_$i$ext');
      await File(photoPaths[i]).copy(dst);
      copied.add(dst);
    }
    final person = Person(id: id, name: name, photoPaths: copied, createdAt: DateTime.now());
    final all = _store.list('people')..add(person.toJson());
    await _store.putList('people', all);
    await Future<void>.delayed(const Duration(milliseconds: 600)); // 임베딩 생성 흉내
    return person;
  }

  @override
  Future<void> deletePerson(String id) async {
    final all = _store.list('people')..removeWhere((e) => e['id'] == id);
    await _store.putList('people', all);
    final dir = Directory(p.join(_store.dir.path, 'faces', id));
    if (await dir.exists()) await dir.delete(recursive: true);
  }

  // ---------------- 작업 ----------------

  @override
  Future<List<Job>> listJobs() async {
    final jobs = _store.list('jobs').map(Job.fromJson).map(_advance).toList();
    jobs.sort((a, b) => b.createdAt.compareTo(a.createdAt));
    return jobs;
  }

  @override
  Future<Job> createJob({
    required String videoPath,
    required int durationMs,
    required JobOptions options,
  }) async {
    final id = _uuid.v4();
    final dir = await _store.subDir('videos');
    final ext = p.extension(videoPath).isEmpty ? '.mp4' : p.extension(videoPath);
    final dst = p.join(dir.path, '$id$ext');
    await File(videoPath).copy(dst);

    final skipped = <JobStage>{
      if (!options.lowLightAuto) JobStage.enhance,
      if (options.textTypes.isEmpty) JobStage.text,
    };
    final job = Job(
      id: id,
      fileName: p.basename(videoPath),
      originalPath: dst,
      createdAt: DateTime.now(),
      durationMs: durationMs,
      options: options,
      status: JobStatus.processing,
      stage: JobStage.upload,
      progress: 0,
      resultPath: dst,
      report: _fakeReport(id, durationMs, options, skipped),
      reviewItems: _fakeReviewItems(id, durationMs, options),
      skippedStages: skipped,
    );
    await _save(job);
    return job;
  }

  @override
  Future<Job> getJob(String id) async {
    final raw = _store.list('jobs').firstWhere((e) => e['id'] == id,
        orElse: () => throw StateError('작업을 찾을 수 없어요'));
    final job = _advance(Job.fromJson(raw));
    if (job.status == JobStatus.done && raw['status'] != 'done') await _save(job);
    return job;
  }

  @override
  Future<Job> submitReview({
    required String jobId,
    required Map<String, ReviewDecision> decisions,
    required List<ManualMask> manualMasks,
  }) async {
    final job = await getJob(jobId);
    final items = job.reviewItems
        .map((e) => decisions.containsKey(e.id)
            ? e.copyWith(decision: decisions[e.id], resolved: true)
            : e)
        .toList();
    final updated = job.copyWith(reviewItems: items, manualMasks: manualMasks);
    await _save(updated);
    await Future<void>.delayed(const Duration(milliseconds: 700)); // 재합성 흉내
    return updated;
  }

  @override
  Future<void> deleteJob(String id) async {
    final raw = _store.list('jobs');
    final target = raw.where((e) => e['id'] == id).toList();
    raw.removeWhere((e) => e['id'] == id);
    await _store.putList('jobs', raw);
    for (final t in target) {
      final f = File(t['original_path'] as String);
      if (await f.exists()) await f.delete();
    }
  }

  // ---------------- 내부 ----------------

  Future<void> _save(Job job) async {
    final all = _store.list('jobs')..removeWhere((e) => e['id'] == job.id);
    all.add(job.toJson());
    await _store.putList('jobs', all);
  }

  /// 경과 시간으로 단계·진행률 계산.
  Job _advance(Job job) {
    if (job.status != JobStatus.processing) return job;
    final stages = JobStage.values.where((s) => !job.skippedStages.contains(s)).toList();
    final total = stages.fold<double>(0, (a, s) => a + _stageSeconds[s]!);
    final elapsed = DateTime.now().difference(job.createdAt).inMilliseconds / 1000;
    if (elapsed >= total) {
      return job.copyWith(status: JobStatus.done, stage: JobStage.compose, progress: 1);
    }
    var acc = 0.0;
    var stage = stages.first;
    for (final s in stages) {
      if (elapsed < acc + _stageSeconds[s]!) {
        stage = s;
        break;
      }
      acc += _stageSeconds[s]!;
    }
    return job.copyWith(stage: stage, progress: (elapsed / total).clamp(0, 0.99));
  }

  JobReport _fakeReport(String id, int durationMs, JobOptions o, Set<JobStage> skipped) {
    final r = Random(id.hashCode);
    final dur = max(durationMs, 3000);
    final textCounts = <TextType, int>{};
    for (final t in o.textTypes) {
      final n = (t == TextType.phone || t == TextType.address) ? 1 + r.nextInt(2) : r.nextInt(2);
      if (n > 0) textCounts[t] = n;
    }
    final segments = <TimelineSegment>[];
    // 비등록자 얼굴 1명이 영상 대부분에 등장한다고 가정(두 사람 데모).
    final fStart = (dur * 0.05).toInt();
    segments.add(TimelineSegment(startMs: fStart, endMs: (dur * 0.9).toInt(), kind: SegmentKind.face));
    for (var i = 0; i < textCounts.length; i++) {
      final s = (dur * (0.15 + 0.6 * r.nextDouble())).toInt();
      segments.add(TimelineSegment(
          startMs: s, endMs: min(dur, s + (dur * 0.12).toInt()), kind: SegmentKind.text));
    }
    final fps = 15 + r.nextDouble() * 8;
    return JobReport(
      maskedFaces: 1,
      keptRegistered: o.keepPersonIds.isEmpty ? 0 : 1,
      textCounts: textCounts,
      segments: segments,
      processingSec: dur / 1000 * 30 / fps,
      fps: fps,
      lowLightApplied: !skipped.contains(JobStage.enhance) && r.nextBool(),
      syntheticFaces: o.faceMode == FaceMode.synthetic,
      reidRate: o.faceMode == FaceMode.synthetic ? 0.0 : null,
    );
  }

  List<ReviewItem> _fakeReviewItems(String id, int durationMs, JobOptions o) {
    final dur = max(durationMs, 3000);
    return [
      ReviewItem(
        id: '${id}_f1',
        kind: ReviewKind.face,
        timeMs: (dur * 0.35).toInt(),
        title: '등록자와 비슷한 얼굴',
        detail: '옆모습이라 등록자인지 확신하기 어려워요. 일단 가려 두었어요.',
        similarity: 0.38,
      ),
      if (o.textTypes.contains(TextType.phone))
        ReviewItem(
          id: '${id}_t1',
          kind: ReviewKind.text,
          timeMs: (dur * 0.6).toInt(),
          title: '010-12**-56**',
          detail: '연락처일 수도, 가격표일 수도 있어요.',
          textType: TextType.phone,
        ),
    ];
  }
}
