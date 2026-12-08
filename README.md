# Privacy Blur – Full Stack

**영상 속 내가 등록한 사람은 그대로 두고, 나머지 사람의 얼굴은 AI가 만든 "실존하지 않는 얼굴"로 바꿔주는 앱.**
모자이크처럼 영상을 해치지 않으면서 촬영에 동의하지 않은 사람의 초상권을 보호한다.

Flutter Android 앱 + FastAPI AI 서버로 구성한 풀스택 버전이며,
연구용 baseline/improved 실험 코드는 [Privacy_Blur](https://github.com/leejaewook-dev/Privacy_Blur) 레포에 있다.

> 개인정보 보호를 위해 실제 사람의 얼굴 사진·영상·모델 파일·DB는 저장소에 포함하지 않는다.
> (`server/face_pool/`의 얼굴은 StyleGAN2가 만든 실존하지 않는 인물이다.)

## 어떻게 동작하나
```
[앱] 얼굴 스캔(Face ID처럼 고개 돌리며 9각도 자동 촬영) 또는 사진 3~5장
                    ─▶ [서버] SFace 임베딩 저장(사진은 저장 안 함)
[앱] 영상 업로드      ─▶ [서버] 저조도 판단·보정(선행 연구 코드) → 얼굴 탐지(YuNet) → 추적(IoU)
                              → 등록자 판별(코사인 유사도, multi-centroid)
                              → 성별·나이 추정(genderage) → 얼굴 풀(StyleGAN2로 미리 생성·라벨링)에서
                                같은 성별이고 외모(인종·인상)는 비슷하지만 다른 사람인 가상 얼굴 선택(사람마다 고정)
                              → inswapper로 표정·각도·조명은 유지하고 신원만 가상 인물로 교체
                              → 민감 텍스트 OCR(EasyOCR) + 규칙 판정 → 글자 영역 블러
                              → 재식별 검사 · "AI-generated face" 표시 · H.264 인코딩
[앱] 결과 비교 · 확인 필요 결정 · 직접 가리기 ─▶ [서버] 재합성
```

## 주요 기능
| 기능 | 위치 | 상태 |
|---|---|---|
| 얼굴 스캔 등록 (Face ID처럼 고개 각도 9구간 자동 촬영, 눈 감음·흔들림 거르기) | 앱 ML Kit + 서버 | 완료 · 실기기 확인 전 |
| 사진 등록 (지인용, 기기에서 얼굴 1개 검사) | 앱 ML Kit + 서버 | 완료 |
| 등록자 제외 선택적 처리 | 서버 | 완료 |
| **가상 얼굴 대체** (StyleGAN2 얼굴 풀 90장 · 성별·나이·외모 맞춤 · inswapper로 표정 유지 · 사람마다 고정) | 서버 | 완료 |
| 재식별 검사 (바뀐 얼굴이 원래 사람으로 인식되는 비율) | 서버 | 완료 |
| 모자이크 / 블러 모드 | 서버 | 완료 |
| 저조도 자동 보정 (선행 연구 코드: 밝기 판단 → 전역 감마 + CLAHE + 적응형 샤픈, 원본 fallback) | 서버 | 완료 |
| "확인 필요" 판정 · 사용자 결정 반영 재합성 | 앱 + 서버 | 완료 |
| 화면 터치로 직접 가리기 | 앱 + 서버 | 완료 |
| 촬영 미리보기 (실시간 얼굴 표시 + 녹화) | 앱 ML Kit | 완료 |
| 처리 리포트 (가린 수 · 등장 구간 · FPS · 재식별률) | 앱 + 서버 | 완료 |
| 민감 텍스트 블러 (EasyOCR + 연구 정규식 6유형, 애매한 글자는 확인 필요, 선택적으로 Claude 재판단) | 서버 | 완료 |
| AWS 배포 구성 (EC2 + S3 presigned, IAM 역할, 자동 꺼짐, 생성·삭제 스크립트) | deploy/ | 완료 · S3는 moto 테스트로 검증, 실제 배포는 시연 때 |

## 기술 스택
- **앱**: Flutter 3.38 (Android), Riverpod 3, GoRouter, Dio, Google ML Kit Face Detection, video_player
- **서버**: Python 3.10, FastAPI, OpenCV DNN (YuNet · SFace · genderage), ONNX Runtime (inswapper_128 · ArcFace r50), EasyOCR, ffmpeg, SQLite — CPU만으로 동작
- **가상 얼굴 풀**: StyleGAN2-ADA (FFHQ)로 미리 생성한 90장(라벨링, 동아시아인 외모 24장), 재생성 시에만 PyTorch 필요

## 구성
```
app/      Flutter Android 앱
deploy/   AWS 시연 배포 스크립트 (deploy/README.md)
server/   FastAPI 서버 (PB_STORAGE=local|s3) (app/pipeline.py: 처리 파이프라인, app/face_synth.py: 얼굴 풀 선택·대체, face_pool/: 가상 얼굴)
```
- 앱 ↔ 서버 API: [app/API_CONTRACT.md](app/API_CONTRACT.md)
- 서버 실행·파이프라인: [server/README.md](server/README.md)

## 빠른 실행
```
# 서버
cd server
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python scripts\download_models.py
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 앱 (폰과 PC를 같은 와이파이에 연결, <PC IP>는 ipconfig로 확인)
cd app
flutter run --dart-define=USE_MOCK=false --dart-define=BASE_URL=http://<PC IP>:8000/api
```
서버 주소는 앱 홈 화면 오른쪽 위 **서버 주소** 버튼에서도 바꿀 수 있다(다시 빌드 불필요, "연결 확인" 지원).
USB로만 연결할 때는 `adb reverse tcp:8000 tcp:8000` 후 `http://127.0.0.1:8000/api`.
서버 없이 화면만 보려면 `flutter run` (기본 Mock 모드).

## 윤리·법적 고려
- 대체 얼굴은 GAN이 만든 실존하지 않는 인물이며, 원래 사람·등록자와 닮지 않았는지 임베딩 유사도로 확인한 뒤 사용한다.
- 얼굴 교체(face swap)는 딥페이크 기술이지만, 여기서는 실존 인물이 아닌 GAN 가상 인물만 신원으로 쓰고 목적은 비동의자 비식별화다.
- 결과 영상에 "AI-generated face" 표시를 넣는다(생성형 AI 결과물 표시).
- 얼굴만 바뀌므로 옷차림·목소리 등으로 신원이 드러날 수 있다는 한계를 안내한다.

## 모델 라이선스
YuNet (MIT), SFace (Apache-2.0), InsightFace genderage·inswapper_128·ArcFace (비상업·연구용), StyleGAN2-ADA FFHQ (NVIDIA Source Code License – 비상업·연구용).
상업적 이용 시 생성 모델 교체가 필요하다.
