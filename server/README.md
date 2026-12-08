# PrivacyBlur 서버 (FastAPI)

앱 계약: `../app/API_CONTRACT.md`. 저장은 SQLite 파일 하나 + 로컬 폴더(`data/`).
GPU 없이 CPU로 동작한다(OpenCV DNN + ONNX Runtime, 민감 텍스트 OCR만 CPU용 PyTorch 사용).

## 실행
```
cd server
python -m venv .venv
.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\download_models.py      # YuNet·SFace·genderage·inswapper·ArcFace (약 770MB)
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
API 문서: http://localhost:8000/docs

저장소: 기본은 로컬 폴더, `PB_STORAGE=s3 PB_S3_BUCKET=<버킷>`이면 S3(presigned URL). AWS 배포는 `../deploy/README.md`.
테스트(S3는 moto로 흉내): `.venv\Scripts\python -m pip install -r requirements-dev.txt` 후 `.venv\Scripts\python -m pytest tests -q`

## 폰(USB) 연결
```
adb reverse tcp:8000 tcp:8000
cd ..\app
flutter run --dart-define=USE_MOCK=false --dart-define=BASE_URL=http://127.0.0.1:8000/api
```
`adb reverse`를 쓰면 폰의 127.0.0.1:8000이 PC 서버로 이어져 Wi-Fi·방화벽 설정이 필요 없다.

## 파이프라인 (app/pipeline.py)
| 단계 | 구현 |
|---|---|
| 밝기 분석·저조도 보정 (app/lowlight.py) | 선행 연구 [Privacy_Blur](https://github.com/leejaewook-dev/Privacy_Blur) improved 코드를 그대로 이식. 프레임 60장의 중앙 80% 휘도 중앙값 < 90 **이고** 75퍼센타일 < 120이면 어두운 영상(과노출 3% 초과면 제외) → 탐지·인식·OCR 입력만 전역 감마(목표 Y 130, γ 0.6~1.6) + CLAHE, 선명도(Laplacian 분산) < 120이면 언샤프 마스크. 결과 영상은 원본 색 그대로, 보정본에서 얼굴을 못 찾으면 원본 재탐지 |
| 얼굴 탐지 | OpenCV YuNet (기획서 SCRFD 자리) |
| 추적 | IoU 추적기 (ByteTrack 자리) |
| 등록자 판별 | OpenCV SFace 임베딩(기획서 ArcFace 자리), 사진별 벡터 모두 비교(multi-centroid), 새 ID·15프레임마다 재인식, 원본 τ=0.40 / 보정본 0.43, τ-0.06~τ는 "확인 필요" |
| 성별·나이 추정 | InsightFace genderage를 15프레임마다 적용, 추적 ID별 평균(성별)·중앙값(나이) |
| 가상 얼굴 선택 | 같은 성별 풀 얼굴 중 원래 사람과 **다른 사람**(ArcFace 유사도 < 0.3, SFace < 0.25, 등록자와도 다름)이면서 **외모가 가장 비슷한** 얼굴(ArcFace 유사도 최대, 나이대 일치 가산점) → 인종·인상이 비슷한 얼굴을 고른다. 추적이 끊긴 같은 사람(같은 프레임에 함께 안 나오고 유사도 ≥ 0.5)은 묶어서 같은 얼굴, 영상 안에서 얼굴 중복 없음, 작업·사람 기준으로 고정 |
| 얼굴 대체 (app/face_synth.py) | **inswapper_128**: 원본 얼굴을 ArcFace 정렬(128px)로 잘라 표정·각도·조명은 유지하고 신원만 풀 얼굴(ArcFace r50 벡터)로 바꾼 뒤 페더링 마스크로 되붙임. 랜드마크 EMA로 떨림 완화. 작은 얼굴은 블러. 모델이 없으면 2D 붙이기 방식으로 대체 |
| 재식별 검사 | 바뀐 얼굴을 15프레임마다 SFace로 다시 인식해 원래 사람과 τ 이상이면 실패로 집계 → `reid_rate` |
| 민감 텍스트 (app/text_privacy.py) | 선행 연구와 같은 **EasyOCR(ko·en)** + 연구 정규식을 앱 유형 6가지(이름·주소·연락처·계좌·차량번호·주민번호)로 나눔. 10프레임마다 읽고(어두우면 보정본으로) 앞뒤 10프레임 동안 다각형 블러. 형식이 분명한 것은 바로 가리고, 넓은 규칙(긴 숫자·번지·지명·소속)은 가린 채 "확인 필요"로 올림. 날짜·시각은 제외. (선택) `PB_LLM_TEXT=1`이면 애매한 글자만 Claude(claude-opus-5-5, 구조화 출력)로 재판단 — 이미지 없이 글자만 보냄 |
| 합성 | 가상 얼굴/모자이크/블러, 직접 가리기 영역(1.5초), "AI-generated face" 표시, ffmpeg로 H.264+원본 오디오 |

## 얼굴 풀 (face_pool/)
StyleGAN2-ADA(FFHQ)로 시드 0~899를 생성해 자동 필터(얼굴 1개·정면·좌우 조명 균일)를 통과한 780장 중,
사람이 밀착 시트를 보며 성별·나이대·사용 여부를 `labels.json`에 적었다.
- 시드 0~119: 전부 검토 → 68장 사용
- 시드 120~899: FFHQ에 서양인 얼굴이 많아, 동아시아인 외모 후보를 ArcFace 유사도로 앞쪽에 모은 순위 시트
  (`scripts/rank_pool_candidates.py`)를 보고 동아시아인 외모 22장을 추가(`look: east_asian`)
- 아이·안경·모자·손 가림·다른 얼굴 겹침·이물질은 제외 → **사용 90장(남 34·여 56, 동아시아인 외모 24)**
- `arcface_r50.json`: 외모 매칭용 ArcFace 벡터 캐시, 라벨 전 후보 이미지는 `unlabeled/`(git 제외)

모두 실존하지 않는 인물이다.

다시 만들려면:
```
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-pool.txt
.venv\Scripts\python scripts\download_models.py --pool   # StyleGAN2 약 380MB + 공식 코드
.venv\Scripts\python scripts\build_face_pool.py --count 120
# → face_pool/sheets/*.jpg를 보고 labels.json 작성
```

## 평가 스크립트
- `scripts/eval_research_set.py`: 선행 연구 GT(밝은·어두운 1,487프레임)로 등록자 판별 정확도·FPS·재식별률
- `scripts/eval_text_privacy.py`: 가짜 개인정보·일반 글자 카드 30장 영상(밝은/어두운)으로 민감 텍스트 정밀도·재현율, 저조도 보정 켬/끔 비교

## 알려진 한계
- OCR은 CPU에서 720p 프레임당 약 2.5초라 10프레임마다만 읽는다(빠르게 지나가는 글자는 놓칠 수 있음, `PB_OCR_EVERY`로 조절).
- inswapper 출력이 128px라 고해상도 영상에서 바뀐 얼굴이 약간 부드럽게 보인다(얼굴 복원 모델 추가로 개선 가능).
- CPU에서 느리다: 1080×1920 영상 기준 전체 약 0.6 FPS(분석+합성, 녹화 시연용으로는 충분).
- genderage는 풀 라벨 기준 성별 정확도 97%(86/89), 프레임 오판은 추적 ID 평균으로 흡수.

## 모델 라이선스
YuNet(MIT), SFace(Apache-2.0), EasyOCR(Apache-2.0), InsightFace genderage·inswapper_128·ArcFace w600k_r50(비상업·연구용), StyleGAN2-ADA FFHQ(NVIDIA Source Code License, 비상업·연구용).
상업적 이용 시 InsightFace 모델·얼굴 풀 생성 모델 교체가 필요하다.
