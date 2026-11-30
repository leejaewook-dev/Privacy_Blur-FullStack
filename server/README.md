# PrivacyBlur 서버 (FastAPI)

앱 계약: `../app/API_CONTRACT.md`. 저장은 SQLite 파일 하나 + 로컬 폴더(`data/`).
서버 실행에 GPU·PyTorch는 필요 없다(CPU, OpenCV DNN + ONNX Runtime).

## 실행
```
cd server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\download_models.py      # YuNet·SFace·genderage·inswapper·ArcFace (약 770MB)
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
| 성별·나이 추정 | InsightFace genderage를 15프레임마다 적용, 추적 ID별 평균(성별)·중앙값(나이) |
| 가상 얼굴 선택 | 얼굴 풀에서 성별 → 나이대(≤35·≤55·그 이상) 순으로 맞추고, 원래 사람·등록자와 SFace 유사도 0.25 미만인 얼굴만. 추적이 끊긴 같은 사람(같은 프레임에 함께 안 나오고 유사도 ≥ 0.5)은 묶어서 같은 얼굴, 영상 안에서 얼굴 중복 없음, 작업·사람 기준으로 고정 |
| 얼굴 대체 (app/face_synth.py) | **inswapper_128**: 원본 얼굴을 ArcFace 정렬(128px)로 잘라 표정·각도·조명은 유지하고 신원만 풀 얼굴(ArcFace r50 벡터)로 바꾼 뒤 페더링 마스크로 되붙임. 랜드마크 EMA로 떨림 완화. 작은 얼굴은 블러. 모델이 없으면 2D 붙이기 방식으로 대체 |
| 재식별 검사 | 바뀐 얼굴을 15프레임마다 SFace로 다시 인식해 원래 사람과 τ 이상이면 실패로 집계 → `reid_rate` |
| 민감 텍스트(OCR+LLM) | **미구현** – 단계 건너뜀 |
| 합성 | 가상 얼굴/모자이크/블러, 직접 가리기 영역(1.5초), "AI-generated face" 표시, ffmpeg로 H.264+원본 오디오 |

## 얼굴 풀 (face_pool/)
StyleGAN2-ADA(FFHQ)로 시드 0~119를 생성해 자동 필터(얼굴 1개·정면·좌우 조명 균일)를 통과한 102장을 두고,
사람이 밀착 시트(`sheets/`)를 보며 성별·나이대·사용 여부를 `labels.json`에 적었다.
아이·안경·모자·손 가림·다른 얼굴 겹침·이물질은 제외해 **사용 68장(남 26·여 42)**.
모두 실존하지 않는 인물이다.

다시 만들려면:
```
.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python -m pip install -r requirements-pool.txt
.venv\Scripts\python scripts\download_models.py --pool   # StyleGAN2 약 380MB + 공식 코드
.venv\Scripts\python scripts\build_face_pool.py --count 120
# → face_pool/sheets/*.jpg를 보고 labels.json 작성
```

## 알려진 한계
- inswapper 출력이 128px라 고해상도 영상에서 바뀐 얼굴이 약간 부드럽게 보인다(얼굴 복원 모델 추가로 개선 가능).
- CPU에서 느리다: 1080×1920 영상 기준 약 1.3 FPS(녹화 시연용으로는 충분).
- genderage는 풀 라벨 기준 성별 정확도 97%(86/89), 프레임 오판은 추적 ID 평균으로 흡수.

## 모델 라이선스
YuNet(MIT), SFace(Apache-2.0), InsightFace genderage·inswapper_128·ArcFace w600k_r50(비상업·연구용), StyleGAN2-ADA FFHQ(NVIDIA Source Code License, 비상업·연구용).
상업적 이용 시 InsightFace 모델·얼굴 풀 생성 모델 교체가 필요하다.
