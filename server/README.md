# PrivacyBlur 서버 (FastAPI)

앱 계약: `../app/API_CONTRACT.md`. 저장은 SQLite 파일 하나 + 로컬 폴더(`data/`).

## 실행
```
cd server
python -m venv .venv
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\download_models.py      # YuNet·SFace(약 39MB) + StyleGAN2(약 380MB)
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
API 문서: http://localhost:8000/docs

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
| 밝기 분석·저조도 보정 | 중앙 80% 휘도 중앙값 < 90이면 CLAHE + 자동 감마, 보정본 실패 시 원본 재탐지 |
| 얼굴 탐지 | OpenCV YuNet (기획서 SCRFD 자리) |
| 추적 | IoU 추적기 (ByteTrack 자리) |
| 등록자 판별 | OpenCV SFace 임베딩(기획서 ArcFace 자리), 사진별 벡터 모두 비교(multi-centroid), 새 ID·15프레임마다 재인식, 원본 τ=0.40 / 보정본 0.43, τ-0.06~τ는 "확인 필요" |
| 민감 텍스트(OCR+LLM) | **미구현** – 단계 건너뜀 |
| 가상 얼굴 (app/face_synth.py) | 비등록자마다 StyleGAN2(FFHQ)로 얼굴 생성(작업·ID별 고정 시드) → 원래 사람·등록자와 유사도 0.25 미만일 때만 사용(최대 5회 재생성) → 5점 랜드마크 닮음변환 + LAB 색 보정 + 타원 페더링 합성, 랜드마크 EMA로 떨림 완화. 옆얼굴·작은 얼굴·모델 없음은 블러 |
| 재식별 검사 | 바뀐 얼굴을 15프레임마다 SFace로 다시 인식해 원래 사람과 τ 이상이면 실패로 집계 → `reid_rate` |
| 합성 | 가상 얼굴/모자이크/블러, 직접 가리기 영역(1.5초), "AI-generated face" 표시, ffmpeg로 H.264+원본 오디오 |

모델 라이선스: YuNet(MIT), SFace(Apache-2.0), StyleGAN2-ADA FFHQ(NVIDIA Source Code License, 비상업·연구용).
StyleGAN2 모델(약 380MB)과 공식 코드는 `scripts/download_models.py`가 받아 `models/`, `third_party/`에 둔다(git 제외).
