import 'package:flutter/material.dart';

/// 등록자(본인·지인). 서버에는 사진 대신 ArcFace 임베딩만 저장한다.
class Person {
  const Person({
    required this.id,
    required this.name,
    required this.photoPaths,
    required this.createdAt,
  });

  final String id;
  final String name;
  final List<String> photoPaths;
  final DateTime createdAt;

  factory Person.fromJson(Map<String, dynamic> j) => Person(
        id: j['id'] as String,
        name: j['name'] as String,
        photoPaths: (j['photo_paths'] as List? ?? []).cast<String>(),
        createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'name': name,
        'photo_paths': photoPaths,
        'created_at': createdAt.toIso8601String(),
      };
}

/// 비등록자 얼굴 처리 방식.
enum FaceMode {
  synthetic('가상 얼굴', Icons.face_retouching_natural),
  mosaic('모자이크', Icons.grid_on),
  blur('블러', Icons.blur_on);

  const FaceMode(this.label, this.icon);
  final String label;
  final IconData icon;

  static FaceMode parse(String? v) =>
      FaceMode.values.firstWhere((e) => e.name == v, orElse: () => FaceMode.mosaic);
}

/// 가릴 민감 텍스트 유형.
enum TextType {
  name('이름'),
  address('주소'),
  phone('연락처'),
  account('계좌번호'),
  plate('차량번호'),
  rrn('주민등록번호');

  const TextType(this.label);
  final String label;

  static TextType? tryParse(String? v) {
    for (final t in TextType.values) {
      if (t.name == v) return t;
    }
    return null;
  }
}

class JobOptions {
  const JobOptions({
    required this.keepPersonIds,
    required this.faceMode,
    required this.textTypes,
    required this.lowLightAuto,
  });

  final Set<String> keepPersonIds;
  final FaceMode faceMode;
  final Set<TextType> textTypes;
  final bool lowLightAuto;

  factory JobOptions.fromJson(Map<String, dynamic> j) => JobOptions(
        keepPersonIds: (j['keep_person_ids'] as List? ?? []).cast<String>().toSet(),
        faceMode: FaceMode.parse(j['face_mode'] as String?),
        textTypes: (j['text_types'] as List? ?? [])
            .map((e) => TextType.tryParse(e as String))
            .whereType<TextType>()
            .toSet(),
        lowLightAuto: j['low_light_auto'] as bool? ?? true,
      );

  Map<String, dynamic> toJson() => {
        'keep_person_ids': keepPersonIds.toList(),
        'face_mode': faceMode.name,
        'text_types': textTypes.map((e) => e.name).toList(),
        'low_light_auto': lowLightAuto,
      };
}

enum JobStatus {
  processing,
  done,
  failed;

  static JobStatus parse(String? v) =>
      JobStatus.values.firstWhere((e) => e.name == v, orElse: () => JobStatus.processing);
}

/// 서버 파이프라인 단계(기획서 순서).
enum JobStage {
  upload('영상 업로드'),
  enhance('밝기 분석·저조도 보정'),
  detect('얼굴 탐지·추적'),
  identify('등록자 판별'),
  text('민감 텍스트 판별'),
  compose('가리기 합성');

  const JobStage(this.label);
  final String label;

  static JobStage parse(String? v) =>
      JobStage.values.firstWhere((e) => e.name == v, orElse: () => JobStage.upload);
}

enum ReviewKind { face, text }

enum ReviewDecision { mask, keep }

/// AI가 확신하지 못해 사용자 확인이 필요한 항목.
class ReviewItem {
  const ReviewItem({
    required this.id,
    required this.kind,
    required this.timeMs,
    required this.title,
    required this.detail,
    this.similarity,
    this.textType,
    this.decision = ReviewDecision.mask,
    this.resolved = false,
  });

  final String id;
  final ReviewKind kind;
  final int timeMs;
  final String title;
  final String detail;
  final double? similarity;
  final TextType? textType;
  final ReviewDecision decision;
  final bool resolved;

  ReviewItem copyWith({ReviewDecision? decision, bool? resolved}) => ReviewItem(
        id: id,
        kind: kind,
        timeMs: timeMs,
        title: title,
        detail: detail,
        similarity: similarity,
        textType: textType,
        decision: decision ?? this.decision,
        resolved: resolved ?? this.resolved,
      );

  factory ReviewItem.fromJson(Map<String, dynamic> j) => ReviewItem(
        id: j['id'] as String,
        kind: j['kind'] == 'text' ? ReviewKind.text : ReviewKind.face,
        timeMs: (j['time_ms'] as num).toInt(),
        title: j['title'] as String? ?? '',
        detail: j['detail'] as String? ?? '',
        similarity: (j['similarity'] as num?)?.toDouble(),
        textType: TextType.tryParse(j['text_type'] as String?),
        decision: j['decision'] == 'keep' ? ReviewDecision.keep : ReviewDecision.mask,
        resolved: j['resolved'] as bool? ?? false,
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'kind': kind.name,
        'time_ms': timeMs,
        'title': title,
        'detail': detail,
        if (similarity != null) 'similarity': similarity,
        if (textType != null) 'text_type': textType!.name,
        'decision': decision.name,
        'resolved': resolved,
      };
}

/// 사용자가 화면을 터치해 직접 추가한 가림 영역(좌표는 0~1 정규화).
class ManualMask {
  const ManualMask({required this.timeMs, required this.x, required this.y, required this.size});

  final int timeMs;
  final double x;
  final double y;
  final double size;

  factory ManualMask.fromJson(Map<String, dynamic> j) => ManualMask(
        timeMs: (j['time_ms'] as num).toInt(),
        x: (j['x'] as num).toDouble(),
        y: (j['y'] as num).toDouble(),
        size: (j['size'] as num).toDouble(),
      );

  Map<String, dynamic> toJson() => {'time_ms': timeMs, 'x': x, 'y': y, 'size': size};
}

enum SegmentKind { face, text }

class TimelineSegment {
  const TimelineSegment({required this.startMs, required this.endMs, required this.kind});

  final int startMs;
  final int endMs;
  final SegmentKind kind;

  factory TimelineSegment.fromJson(Map<String, dynamic> j) => TimelineSegment(
        startMs: (j['start_ms'] as num).toInt(),
        endMs: (j['end_ms'] as num).toInt(),
        kind: j['kind'] == 'text' ? SegmentKind.text : SegmentKind.face,
      );

  Map<String, dynamic> toJson() => {'start_ms': startMs, 'end_ms': endMs, 'kind': kind.name};
}

/// 처리 리포트.
class JobReport {
  const JobReport({
    required this.maskedFaces,
    required this.keptRegistered,
    required this.textCounts,
    required this.segments,
    required this.processingSec,
    required this.fps,
    required this.lowLightApplied,
    required this.syntheticFaces,
    this.reidRate,
  });

  /// 가상 얼굴로 바꾼 뒤에도 원래 사람으로 인식된 비율(0~1). 검사 안 했으면 null.
  final double? reidRate;

  final int maskedFaces;
  final int keptRegistered;
  final Map<TextType, int> textCounts;
  final List<TimelineSegment> segments;
  final double processingSec;
  final double fps;
  final bool lowLightApplied;
  final bool syntheticFaces;

  int get maskedTexts => textCounts.values.fold(0, (a, b) => a + b);

  factory JobReport.fromJson(Map<String, dynamic> j) => JobReport(
        maskedFaces: (j['masked_faces'] as num? ?? 0).toInt(),
        keptRegistered: (j['kept_registered'] as num? ?? 0).toInt(),
        textCounts: {
          for (final e in (j['text_counts'] as Map? ?? {}).entries)
            if (TextType.tryParse(e.key as String) != null)
              TextType.tryParse(e.key as String)!: (e.value as num).toInt(),
        },
        segments: (j['segments'] as List? ?? [])
            .map((e) => TimelineSegment.fromJson(Map<String, dynamic>.from(e as Map)))
            .toList(),
        processingSec: (j['processing_sec'] as num? ?? 0).toDouble(),
        fps: (j['fps'] as num? ?? 0).toDouble(),
        lowLightApplied: j['low_light_applied'] as bool? ?? false,
        syntheticFaces: j['synthetic_faces'] as bool? ?? false,
        reidRate: (j['reid_rate'] as num?)?.toDouble(),
      );

  Map<String, dynamic> toJson() => {
        'masked_faces': maskedFaces,
        'kept_registered': keptRegistered,
        'text_counts': {for (final e in textCounts.entries) e.key.name: e.value},
        'segments': segments.map((e) => e.toJson()).toList(),
        'processing_sec': processingSec,
        'fps': fps,
        'low_light_applied': lowLightApplied,
        'synthetic_faces': syntheticFaces,
        if (reidRate != null) 'reid_rate': reidRate,
      };
}

class Job {
  const Job({
    required this.id,
    required this.fileName,
    required this.originalPath,
    required this.createdAt,
    required this.durationMs,
    required this.options,
    required this.status,
    required this.stage,
    required this.progress,
    this.resultPath,
    this.report,
    this.reviewItems = const [],
    this.manualMasks = const [],
    this.skippedStages = const {},
    this.errorMessage,
  });

  final String id;
  final String fileName;

  /// 원본 영상(기기 로컬 경로 또는 URL).
  final String originalPath;
  final DateTime createdAt;
  final int durationMs;
  final JobOptions options;
  final JobStatus status;
  final JobStage stage;

  /// 0.0 ~ 1.0
  final double progress;

  /// 결과 영상(기기 로컬 경로 또는 URL).
  final String? resultPath;
  final JobReport? report;
  final List<ReviewItem> reviewItems;
  final List<ManualMask> manualMasks;
  final Set<JobStage> skippedStages;
  final String? errorMessage;

  int get pendingReviewCount => reviewItems.where((e) => !e.resolved).length;
  bool get isDone => status == JobStatus.done;

  Job copyWith({
    JobStatus? status,
    JobStage? stage,
    double? progress,
    List<ReviewItem>? reviewItems,
    List<ManualMask>? manualMasks,
  }) =>
      Job(
        id: id,
        fileName: fileName,
        originalPath: originalPath,
        createdAt: createdAt,
        durationMs: durationMs,
        options: options,
        status: status ?? this.status,
        stage: stage ?? this.stage,
        progress: progress ?? this.progress,
        resultPath: resultPath,
        report: report,
        reviewItems: reviewItems ?? this.reviewItems,
        manualMasks: manualMasks ?? this.manualMasks,
        skippedStages: skippedStages,
        errorMessage: errorMessage,
      );

  factory Job.fromJson(Map<String, dynamic> j) => Job(
        id: j['id'] as String,
        fileName: j['file_name'] as String? ?? '영상',
        originalPath: j['original_path'] as String? ?? j['original_url'] as String? ?? '',
        createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
        durationMs: (j['duration_ms'] as num? ?? 0).toInt(),
        options: JobOptions.fromJson(Map<String, dynamic>.from(j['options'] as Map? ?? {})),
        status: JobStatus.parse(j['status'] as String?),
        stage: JobStage.parse(j['stage'] as String?),
        progress: (j['progress'] as num? ?? 0).toDouble(),
        resultPath: j['result_path'] as String? ?? j['result_url'] as String?,
        report: j['report'] == null
            ? null
            : JobReport.fromJson(Map<String, dynamic>.from(j['report'] as Map)),
        reviewItems: (j['review_items'] as List? ?? [])
            .map((e) => ReviewItem.fromJson(Map<String, dynamic>.from(e as Map)))
            .toList(),
        manualMasks: (j['manual_masks'] as List? ?? [])
            .map((e) => ManualMask.fromJson(Map<String, dynamic>.from(e as Map)))
            .toList(),
        skippedStages:
            (j['skipped_stages'] as List? ?? []).map((e) => JobStage.parse(e as String)).toSet(),
        errorMessage: j['error_message'] as String?,
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'file_name': fileName,
        'original_path': originalPath,
        'created_at': createdAt.toIso8601String(),
        'duration_ms': durationMs,
        'options': options.toJson(),
        'status': status.name,
        'stage': stage.name,
        'progress': progress,
        if (resultPath != null) 'result_path': resultPath,
        if (report != null) 'report': report!.toJson(),
        'review_items': reviewItems.map((e) => e.toJson()).toList(),
        'manual_masks': manualMasks.map((e) => e.toJson()).toList(),
        'skipped_stages': skippedStages.map((e) => e.name).toList(),
        if (errorMessage != null) 'error_message': errorMessage,
      };
}
