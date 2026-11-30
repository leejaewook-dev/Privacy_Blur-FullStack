import 'models.dart';

/// 앱 ↔ 서버 경계. 화면은 이 인터페이스만 사용한다.
/// - [MockPrivacyRepository]: 서버 없이 기기 안에서 처리 흐름을 흉내 낸다.
/// - [ApiPrivacyRepository]: FastAPI 서버와 통신한다(API_CONTRACT.md 참고).
abstract class PrivacyRepository {
  Future<List<Person>> listPeople();
  Future<Person> registerPerson({required String name, required List<String> photoPaths});
  Future<void> deletePerson(String id);

  Future<List<Job>> listJobs();
  Future<Job> createJob({
    required String videoPath,
    required int durationMs,
    required JobOptions options,
  });
  Future<Job> getJob(String id);
  Future<Job> submitReview({
    required String jobId,
    required Map<String, ReviewDecision> decisions,
    required List<ManualMask> manualMasks,
  });
  Future<void> deleteJob(String id);
}
