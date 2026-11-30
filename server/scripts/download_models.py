"""모델 내려받기.

서버 실행에 필요(기본):
- OpenCV Zoo YuNet(얼굴 탐지, MIT), SFace(얼굴 인식, Apache-2.0)
- InsightFace genderage(성별·나이 추정, 비상업·연구용) — buffalo_s 공식 릴리스에서 추출
- inswapper_128 + ArcFace w600k_r50(얼굴 신원 교체, InsightFace 모델·비상업·연구용)
  — InsightFace 공식 배포가 내려가 FaceFusion 공개 에셋 릴리스에서 받는다(약 730MB)

얼굴 풀 재생성용(--pool):
- NVIDIA StyleGAN2-ADA FFHQ(NVIDIA Source Code License, 비상업·연구용) + 공식 코드(git clone)
"""
import argparse
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DST = ROOT / "models"

BASE = {
    "face_detection_yunet_2023mar.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
BUFFALO_S = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip"
STYLEGAN = "https://nvlabs-fi-cdn.nvidia.com/stylegan2-ada-pytorch/pretrained/ffhq.pkl"
FF = "https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/"


def fetch(url: str, path: Path) -> None:
    if path.exists() and path.stat().st_size > 100_000:
        print("있음:", path.name)
        return
    print("받는 중:", path.name)
    urllib.request.urlretrieve(url, path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", action="store_true", help="얼굴 풀 재생성용 StyleGAN2도 받기")
    args = ap.parse_args()
    DST.mkdir(exist_ok=True)

    for name, url in BASE.items():
        fetch(url, DST / name)

    ga = DST / "insightface_genderage.onnx"
    if not ga.exists():
        print("받는 중: insightface_genderage.onnx (buffalo_s.zip에서 추출)")
        with tempfile.TemporaryDirectory() as td:
            z = Path(td) / "buffalo_s.zip"
            urllib.request.urlretrieve(BUFFALO_S, z)
            with zipfile.ZipFile(z) as zf:
                ga.write_bytes(zf.read("genderage.onnx"))
    else:
        print("있음:", ga.name)

    fetch(FF + "inswapper_128.onnx", DST / "inswapper_128.onnx")
    fetch(FF + "arcface_w600k_r50.onnx", DST / "arcface_w600k_r50.onnx")
    emap = DST / "inswapper_emap.npy"
    if not emap.exists():
        import numpy as np
        import onnx
        from onnx import numpy_helper

        m = onnx.load(str(DST / "inswapper_128.onnx"))
        np.save(emap, numpy_helper.to_array(m.graph.initializer[-1]))
        print("추출: inswapper_emap.npy")

    if args.pool:
        fetch(STYLEGAN, DST / "stylegan2_ffhq.pkl")
        code = ROOT / "third_party" / "stylegan2-ada-pytorch"
        if not code.exists():
            code.parent.mkdir(exist_ok=True)
            subprocess.run(["git", "clone", "--depth", "1",
                            "https://github.com/NVlabs/stylegan2-ada-pytorch.git", str(code)], check=True)
    print("완료")


if __name__ == "__main__":
    main()
