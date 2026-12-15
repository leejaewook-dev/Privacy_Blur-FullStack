"""서버 설정. 환경변수로 덮어쓸 수 있다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("PB_DATA_DIR", ROOT / "data"))
MODEL_DIR = Path(os.getenv("PB_MODEL_DIR", ROOT / "models"))

UPLOAD_DIR = DATA_DIR / "uploads"
RESULT_DIR = DATA_DIR / "results"
WORK_DIR = DATA_DIR / "work"
DB_PATH = DATA_DIR / "privacyblur.sqlite3"

YUNET_PATH = MODEL_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"
GENDERAGE_PATH = MODEL_DIR / "insightface_genderage.onnx"   # 성별·나이 추정(가상 얼굴 맞춤용)
INSWAPPER_PATH = MODEL_DIR / "inswapper_128.onnx"            # 얼굴 신원 교체(표정·각도 유지)
INSWAPPER_EMAP_PATH = MODEL_DIR / "inswapper_emap.npy"      # inswapper 신원 변환 행렬
ARCFACE_R50_PATH = MODEL_DIR / "arcface_w600k_r50.onnx"     # inswapper용 신원 벡터
STYLEGAN_PKL = MODEL_DIR / "stylegan2_ffhq.pkl"
FACE_POOL_DIR = ROOT / "face_pool"   # 미리 생성해 라벨을 단 가상 얼굴(git에 포함)
STYLEGAN_CODE_DIR = ROOT / "third_party" / "stylegan2-ada-pytorch"
SYNTH_MAX_SIM = 0.25      # 풀 얼굴이 원래 사람·등록자와 이 이상 닮으면 탈락
SAME_PERSON_SIM = 0.5     # 끊긴 추적 ID를 같은 사람으로 묶는 임베딩 유사도
ARC_MAX_SIM = float(os.getenv("PB_ARC_MAX_SIM", "0.3"))  # 가상 얼굴이 원래 사람과 ArcFace로 이 이상 닮으면 제외
# 교체 후 검증: 후보 얼굴로 표본 프레임을 실제로 바꿔 보고, 바뀐 얼굴이 원래 사람으로 인식되는지(SFace) 확인
SWAP_VERIFY_K = int(os.getenv("PB_SWAP_VERIFY_K", "6"))            # 검증할 후보 수(알맞은 순서대로)
SWAP_VERIFY_SAMPLES = 3                                             # 사람마다 검증에 쓰는 프레임 수
SWAP_VERIFY_SAFE = float(os.getenv("PB_SWAP_VERIFY_SAFE", "0.30"))  # 이 미만이면 바로 채택(재식별 기준 TAU보다 여유)

MAX_UPLOAD_BYTES = int(os.getenv("PB_MAX_UPLOAD_MB", "500")) * 1024 * 1024

# ---- 저장소: local(기본) / s3 ----
STORAGE_BACKEND = os.getenv("PB_STORAGE", "local").lower()
S3_BUCKET = os.getenv("PB_S3_BUCKET", "")
AWS_REGION = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-northeast-2"))

# ---- 파이프라인 파라미터 (기획서 값 기준, SFace 코사인 스케일에 맞춤) ----
TAU = float(os.getenv("PB_TAU", "0.40"))          # 원본 프레임 임베딩 기준
TAU_ENH = float(os.getenv("PB_TAU_ENH", "0.43"))  # 보정 프레임 임베딩은 더 엄격
DELTA = float(os.getenv("PB_DELTA", "0.06"))      # tau-delta ~ tau 구간 = "확인 필요"
REID_INTERVAL = 15        # 같은 ID는 15프레임마다 다시 인식
DET_SCORE = 0.6           # YuNet 탐지 점수 하한
DET_MAX_SIDE = 640        # 탐지 입력 긴 변(속도용 축소)
LOW_LIGHT_Y = 90          # 중앙 영역 휘도 중앙값이 이보다 낮으면 저조도
MANUAL_MASK_MS = 1500     # 직접 가리기 영역 유지 시간

for d in (UPLOAD_DIR, RESULT_DIR, WORK_DIR):
    d.mkdir(parents=True, exist_ok=True)
