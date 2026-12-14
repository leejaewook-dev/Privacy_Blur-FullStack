import 'dart:io';

import 'package:dio/dio.dart';
import 'package:path/path.dart' as p;

import '../../core/env.dart';
import 'models.dart';
import 'privacy_repository.dart';

/// FastAPI 서버와 통신하는 저장소. 엔드포인트는 API_CONTRACT.md에 정리했다.
/// (백엔드 구현 전이라 아직 실서버로 검증하지 않았다.)
class ApiPrivacyRepository implements PrivacyRepository {
  /// [deviceId]: 이 폰의 고유번호. 서버는 등록자·작업을 이 번호별로만 보여 준다(로그인 없음).
  ApiPrivacyRepository({String? baseUrl, String? deviceId, Dio? dio})
      : _dio = dio ??
            Dio(BaseOptions(
              baseUrl: baseUrl ?? Env.baseUrl,
              headers: {'X-Device-Id': ?deviceId},
              contentType: Headers.jsonContentType,
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 60),
            ));

  final Dio _dio;

  /// 서버 연결 확인(설정 화면).
  static Future<bool> ping(String baseUrl) async {
    try {
      final res = await Dio(BaseOptions(
        connectTimeout: const Duration(seconds: 4),
        receiveTimeout: const Duration(seconds: 4),
      )).get('${baseUrl.replaceAll(RegExp(r'/+$'), '')}/health');
      return res.data is Map && res.data['ok'] == true;
    } catch (_) {
      return false;
    }
  }

  Map<String, dynamic> _map(dynamic d) => Map<String, dynamic>.from(d as Map);

  // ---------------- 등록자 ----------------

  @override
  Future<List<Person>> listPeople() async {
    final res = await _dio.get('/people');
    return (res.data['items'] as List).map((e) => Person.fromJson(_map(e))).toList();
  }

  @override
  Future<Person> registerPerson({required String name, required List<String> photoPaths}) async {
    final form = FormData.fromMap({
      'name': name,
      'photos': [
        for (final path in photoPaths)
          await MultipartFile.fromFile(path, filename: p.basename(path)),
      ],
    });
    final res = await _dio.post('/people', data: form);
    // 서버는 사진을 저장하지 않으므로 썸네일용 로컬 경로를 붙여 둔다.
    final person = Person.fromJson(_map(res.data));
    return Person(
        id: person.id,
        name: person.name,
        photoPaths: photoPaths,
        createdAt: person.createdAt,
        photoCount: person.photoCount);
  }

  @override
  Future<void> deletePerson(String id) => _dio.delete('/people/$id');

  // ---------------- 작업 ----------------

  @override
  Future<List<Job>> listJobs() async {
    final res = await _dio.get('/jobs');
    return (res.data['items'] as List).map((e) => Job.fromJson(_map(e))).toList();
  }

  @override
  Future<Job> createJob({
    required String videoPath,
    required int durationMs,
    required JobOptions options,
  }) async {
    final file = File(videoPath);
    final size = await file.length();

    // 1) presigned URL 발급
    final presign = await _dio.post('/uploads/presign', data: {
      'file_name': p.basename(videoPath),
      'content_type': 'video/mp4',
      'size': size,
    });
    final uploadUrl = presign.data['upload_url'] as String;
    final key = presign.data['key'] as String;

    // 2) S3(또는 로컬 서버)에 직접 업로드
    await Dio().put(
      uploadUrl,
      data: file.openRead(),
      options: Options(headers: {
        Headers.contentLengthHeader: size,
        Headers.contentTypeHeader: 'video/mp4',
      }),
    );

    // 3) 작업 생성
    final res = await _dio.post('/jobs', data: {
      'video_key': key,
      'file_name': p.basename(videoPath),
      'duration_ms': durationMs,
      'options': options.toJson(),
    });
    return Job.fromJson(_map(res.data));
  }

  @override
  Future<Job> getJob(String id) async {
    final res = await _dio.get('/jobs/$id');
    return Job.fromJson(_map(res.data));
  }

  @override
  Future<Job> submitReview({
    required String jobId,
    required Map<String, ReviewDecision> decisions,
    required List<ManualMask> manualMasks,
  }) async {
    final res = await _dio.post('/jobs/$jobId/review', data: {
      'decisions': [
        for (final e in decisions.entries) {'item_id': e.key, 'decision': e.value.name},
      ],
      'manual_masks': manualMasks.map((e) => e.toJson()).toList(),
    });
    return Job.fromJson(_map(res.data));
  }

  @override
  Future<void> deleteJob(String id) => _dio.delete('/jobs/$id');
}
