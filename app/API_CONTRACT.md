# PrivacyBlur 앱 ↔ 서버 API 계약 (초안)

앱의 `ApiPrivacyRepository`(lib/shared/data/api_privacy_repository.dart)가 이 계약대로 호출한다.
백엔드(FastAPI) 구현 시 이 형태에 맞추면 앱은 `--dart-define=USE_MOCK=false`만으로 붙는다.
필드는 모두 snake_case. 기본 경로 `BASE_URL` = `http://<서버>:8000/api`.

## 기기별 분리 (로그인 없음)
모든 `/api/people`, `/api/jobs` 요청에 헤더 `X-Device-Id: <16바이트 hex>`를 붙인다(앱이 처음 실행할 때 무작위로 만들어 저장).
서버는 등록자·작업을 이 번호별로만 돌려주고, 작업의 `keep_person_ids`도 같은 기기 등록자만 인정한다.
다른 기기의 작업 id로 조회·삭제하면 404. 헤더가 없으면 공용(빈 번호)으로 취급한다.

## 등록자
| 메서드 | 경로 | 요청 | 응답 |
|---|---|---|---|
| GET | `/people` | – | `{ items: [Person] }` |
| POST | `/people` | multipart: `name`, `photos[]`(3~5장) | `Person` |
| DELETE | `/people/{id}` | – | 204 |

`Person = { id, name, created_at, photo_paths?: [] }`
서버는 사진에서 ArcFace 임베딩만 뽑아 저장하고 원본 사진은 저장하지 않는다.

## 업로드
| POST | `/uploads/presign` | `{ file_name, content_type, size }` | `{ upload_url, key }` |
앱은 `upload_url`로 영상 바이트를 **PUT** 한다(S3 presigned URL 또는 로컬 개발용 서버 URL).

## 작업
| 메서드 | 경로 | 요청 | 응답 |
|---|---|---|---|
| GET | `/jobs` | – | `{ items: [Job] }` (최신순) |
| POST | `/jobs` | `{ video_key, file_name, duration_ms, options }` | `Job` |
| GET | `/jobs/{id}` | – | `Job` (앱이 0.8초마다 폴링) |
| POST | `/jobs/{id}/review` | `{ decisions: [{item_id, decision: mask|keep}], manual_masks: [ManualMask] }` | `Job` |
| DELETE | `/jobs/{id}` | – | 204 |

```
options = {
  keep_person_ids: [string],          # 가리지 않을 등록자
  face_mode: "mosaic" | "blur" | "synthetic",
  text_types: ["name","address","phone","account","plate","rrn"],
  low_light_auto: bool
}

Job = {
  id, file_name, created_at, duration_ms, options,
  status: "processing" | "done" | "failed",
  stage: "upload" | "enhance" | "detect" | "identify" | "text" | "compose",
  progress: 0.0~1.0,
  skipped_stages: [stage],
  original_url, result_url,           # 재생·저장용 (presigned GET 등)
  report?: Report,
  review_items: [ReviewItem],
  manual_masks: [ManualMask],
  error_message?
}

Report = {
  masked_faces, kept_registered,
  text_counts: { "<text_type>": int },
  segments: [{ start_ms, end_ms, kind: "face"|"text" }],
  processing_sec, fps, low_light_applied, synthetic_faces,
  reid_rate?, reid_checks?, brightness?   # brightness: 밝기 판단 값(y_median, y_p75 등)
}

ReviewItem = {
  id, kind: "face"|"text", time_ms, title, detail,
  similarity?, text_type?, decision: "mask"|"keep", resolved
}

ManualMask = { time_ms, x, y, size }   # x,y,size는 영상 가로 기준 0~1 정규화
```
