"""모델 내려받기.

- OpenCV Zoo: YuNet(얼굴 탐지, MIT), SFace(얼굴 인식, Apache-2.0)
- NVIDIA StyleGAN2-ADA FFHQ(가상 얼굴 생성, NVIDIA Source Code License: 비상업·연구용)
  + 모델을 불러오는 데 필요한 공식 코드(git clone)
"""
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = {
    "face_detection_yunet_2023mar.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "stylegan2_ffhq.pkl":
        "https://nvlabs-fi-cdn.nvidia.com/stylegan2-ada-pytorch/pretrained/ffhq.pkl",
}

dst = ROOT / "models"
dst.mkdir(exist_ok=True)
for name, url in MODELS.items():
    p = dst / name
    if p.exists() and p.stat().st_size > 100_000:
        print("있음:", name)
        continue
    print("받는 중:", name)
    urllib.request.urlretrieve(url, p)

code = ROOT / "third_party" / "stylegan2-ada-pytorch"
if not code.exists():
    code.parent.mkdir(exist_ok=True)
    subprocess.run(["git", "clone", "--depth", "1",
                    "https://github.com/NVlabs/stylegan2-ada-pytorch.git", str(code)], check=True)
print("완료")
