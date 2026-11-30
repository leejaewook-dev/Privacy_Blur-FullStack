"""OpenCV Zoo 얼굴 모델(YuNet 탐지, SFace 인식) 내려받기."""
import urllib.request
from pathlib import Path

MODELS = {
    "face_detection_yunet_2023mar.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}

dst = Path(__file__).resolve().parent.parent / "models"
dst.mkdir(exist_ok=True)
for name, url in MODELS.items():
    p = dst / name
    if p.exists() and p.stat().st_size > 100_000:
        print("있음:", name)
        continue
    print("받는 중:", name)
    urllib.request.urlretrieve(url, p)
print("완료")
