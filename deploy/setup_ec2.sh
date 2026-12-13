#!/usr/bin/env bash
# EC2(Ubuntu 24.04)에 PrivacyBlur 서버 설치 — aws_up.sh의 user-data가 첫 부팅 때 root로 실행한다.
# 수동 실행: sudo PB_S3_BUCKET=<버킷> AWS_REGION=ap-northeast-2 bash setup_ec2.sh
# 로그: /var/log/privacyblur-setup.log, 끝나면 /var/lib/privacyblur-ready 생성
set -euxo pipefail

REPO="${REPO:-https://github.com/leejaewook-dev/Privacy_Blur-FullStack.git}"
BRANCH="${BRANCH:-main}"
APP_DIR=/opt/privacyblur
SRV="$APP_DIR/server"
IDLE_MINUTES="${PB_IDLE_MINUTES:-60}"

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3-venv python3-pip git curl

# 스왑 4GB: 메모리 4GB 타입(c7i-flex.large 등)으로 바꿔도 모델 로딩 중 메모리 부족으로 죽지 않게
if [ ! -f /swapfile ]; then
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
swapon /swapfile 2>/dev/null || true

id -u pb >/dev/null 2>&1 || useradd -m -s /bin/bash pb
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" fetch --depth 1 origin "$BRANCH" && git -C "$APP_DIR" reset --hard "origin/$BRANCH"
else
  git clone --depth 1 -b "$BRANCH" "$REPO" "$APP_DIR"
fi
chown -R pb:pb "$APP_DIR"

sudo -u pb python3 -m venv "$SRV/.venv"
sudo -u pb "$SRV/.venv/bin/pip" install --upgrade pip
# EasyOCR용 PyTorch는 CPU 전용 휠로(CUDA 휠보다 훨씬 작다)
sudo -u pb "$SRV/.venv/bin/pip" install torch torchvision --index-url https://download.pytorch.org/whl/cpu
sudo -u pb "$SRV/.venv/bin/pip" install -r "$SRV/requirements.txt"
sudo -u pb bash -c "cd '$SRV' && .venv/bin/python scripts/download_models.py"
# EasyOCR 한국어·영어 모델을 미리 받아 둔다(첫 작업이 느려지지 않게)
sudo -u pb bash -c "cd '$SRV' && .venv/bin/python -c \"import easyocr; easyocr.Reader(['ko','en'], gpu=False)\""

# 설정(접근 키 없음 — S3 권한은 인스턴스 IAM 역할로)
cat > /etc/privacyblur.env <<EOF
PB_STORAGE=s3
PB_S3_BUCKET=${PB_S3_BUCKET:?PB_S3_BUCKET 필요}
AWS_REGION=${AWS_REGION:-ap-northeast-2}
PB_IDLE_MINUTES=${IDLE_MINUTES}
EOF

cat > /etc/systemd/system/privacyblur.service <<EOF
[Unit]
Description=PrivacyBlur API (FastAPI)
After=network-online.target
Wants=network-online.target

[Service]
User=pb
WorkingDirectory=${SRV}
EnvironmentFile=/etc/privacyblur.env
ExecStart=${SRV}/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

# 자동 꺼짐: 5분마다 확인, 처리 중인 작업이 없고 IDLE_MINUTES 동안 요청이 없으면 shutdown(→ EC2 중지)
install -m 755 "$APP_DIR/deploy/idle_shutdown.sh" /usr/local/bin/privacyblur-idle-shutdown
cat > /etc/systemd/system/privacyblur-idle.service <<EOF
[Unit]
Description=PrivacyBlur idle shutdown check

[Service]
Type=oneshot
EnvironmentFile=/etc/privacyblur.env
ExecStart=/usr/local/bin/privacyblur-idle-shutdown
EOF
cat > /etc/systemd/system/privacyblur-idle.timer <<EOF
[Unit]
Description=Run PrivacyBlur idle check every 5 minutes

[Timer]
OnBootSec=15min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
EOF

# 정해진 시각에 자동 중지(PB_STOP_AT, 예: "2026-12-31 23:59 Asia/Seoul") — 체험 기간이 끝나면 꺼지게
if [ -n "${PB_STOP_AT:-}" ]; then
  cat > /etc/systemd/system/privacyblur-stop.service <<EOF
[Unit]
Description=PrivacyBlur scheduled stop

[Service]
Type=oneshot
ExecStart=/sbin/shutdown -h now
EOF
  cat > /etc/systemd/system/privacyblur-stop.timer <<EOF
[Unit]
Description=Stop PrivacyBlur server at ${PB_STOP_AT}

[Timer]
OnCalendar=${PB_STOP_AT}

[Install]
WantedBy=timers.target
EOF
fi

systemctl daemon-reload
systemctl enable --now privacyblur.service
# PB_IDLE_MINUTES=0 이면 계속 켜 두기(자동 꺼짐 없음)
if [ "$IDLE_MINUTES" != "0" ]; then
  systemctl enable --now privacyblur-idle.timer
fi
if [ -n "${PB_STOP_AT:-}" ]; then
  systemctl enable --now privacyblur-stop.timer
fi

for i in $(seq 1 60); do
  curl -fs http://127.0.0.1:8000/api/health && break
  sleep 2
done
date > /var/lib/privacyblur-ready
echo "PrivacyBlur 설치 완료"
