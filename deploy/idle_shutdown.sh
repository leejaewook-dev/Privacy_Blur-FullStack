#!/usr/bin/env bash
# 처리 중인 작업이 없고 PB_IDLE_MINUTES(기본 60분) 동안 API 요청이 없으면 서버를 끈다.
# EC2는 instance-initiated-shutdown-behavior=stop 이라 "중지"된다(디스크 요금만 남음, 데이터 유지).
# 시연이 끝나면 aws_down.sh로 완전히 지우는 게 원칙이고, 이건 깜빡했을 때의 안전장치다.
set -u
IDLE_MINUTES="${PB_IDLE_MINUTES:-60}"
[ "$IDLE_MINUTES" = "0" ] && exit 0   # 0 = 계속 켜 두기(aws_up.sh KEEP_ON=1)

# 부팅 직후(설치 중)는 건너뛴다
up=$(cut -d. -f1 /proc/uptime)
[ "$up" -lt 1800 ] && exit 0

json=$(curl -fs -m 5 http://127.0.0.1:8000/api/activity) || exit 0   # 서버가 안 떠 있으면 판단 보류
idle=$(echo "$json" | python3 -c 'import sys, json; print(json.load(sys.stdin)["idle_seconds"])')
busy=$(echo "$json" | python3 -c 'import sys, json; print(json.load(sys.stdin)["processing"])')

if [ "$busy" -eq 0 ] && [ "$idle" -ge $((IDLE_MINUTES * 60)) ]; then
  logger -t privacyblur "요청 없음 ${idle}초, 처리 중 0 → 서버 종료"
  /sbin/shutdown -h now
fi
