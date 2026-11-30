# Privacy Blur – Full Stack

등록한 사람은 그대로 두고, 영상 속 다른 사람의 얼굴과 개인정보만 자동으로 가려주는 앱.
Flutter Android 앱 + FastAPI AI 서버로 구성한 풀스택 버전이다.
(연구용 baseline/improved 실험 코드는 [Privacy_Blur](https://github.com/leejaewook-dev/Privacy_Blur) 레포에 있다.)

> 개인정보 보호를 위해 얼굴 사진·영상·모델 파일·DB는 저장소에 포함하지 않는다.

## 구성
```
app/      Flutter Android 앱 (Riverpod · GoRouter · Dio)
server/   FastAPI 서버 (OpenCV YuNet 얼굴 탐지 · SFace 얼굴 인식 · 추적 · 합성)
```
- 앱 ↔ 서버 API: [app/API_CONTRACT.md](app/API_CONTRACT.md)
- 서버 실행·파이프라인: [server/README.md](server/README.md)

## 주요 기능
| 기능 | 위치 | 상태 |
|---|---|---|
| 얼굴 등록 (사진 3~5장, 기기에서 얼굴 1개 검사) | 앱 ML Kit + 서버 임베딩 | 완료 |
| 등록자 제외 선택적 모자이크/블러 | 서버 | 완료 |
| 저조도 자동 보정 (CLAHE + 감마, 원본 fallback) | 서버 | 완료 |
| "확인 필요" 판정 · 사용자 결정 반영 재합성 | 앱 + 서버 | 완료 |
| 화면 터치로 직접 가리기 | 앱 + 서버 | 완료 |
| 촬영 미리보기 (실시간 얼굴 표시 + 녹화) | 앱 ML Kit | 완료 |
| 처리 리포트 (가린 수 · 등장 구간 · FPS) | 앱 + 서버 | 완료 |
| 민감 텍스트 (OCR + LLM) | 서버 | 예정 |
| 가상 얼굴로 대체 | 서버 | 예정 (현재 블러로 대체) |
| 클라우드 배포 | – | 예정 |

## 빠른 실행
```
# 서버
cd server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\download_models.py
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 앱 (USB로 폰 연결)
adb reverse tcp:8000 tcp:8000
cd app
flutter run --dart-define=USE_MOCK=false --dart-define=BASE_URL=http://127.0.0.1:8000/api
```
서버 없이 화면만 보려면 `flutter run` (기본 Mock 모드).
