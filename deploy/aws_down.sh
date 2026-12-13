#!/usr/bin/env bash
# PrivacyBlur 시연용 AWS 리소스 전부 삭제 — AWS CloudShell에서 실행.
#
#   bash aws_down.sh        (확인 질문)
#   bash aws_down.sh -y     (바로 삭제)
#
# EC2(디스크 포함) → 보안 그룹 → 키 페어 → IAM 역할·프로파일 → S3 버킷(안의 영상까지) 순서로 지운다.
# 지우고 나면 요금이 더 나가지 않는다. 되돌릴 수 없다.
set -uo pipefail

NAME="privacyblur-demo"
STATE="$HOME/${NAME}.env"
[ -f "$STATE" ] && source "$STATE"
REGION="${REGION:-${AWS_REGION:-ap-northeast-2}}"
export AWS_DEFAULT_REGION="$REGION"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="${BUCKET:-${NAME}-${ACCOUNT}}"
KEY="${KEY:-${NAME}-key}"
ROLE="${ROLE:-${NAME}-ec2-role}"
PROFILE="${PROFILE:-${NAME}-profile}"

# 태그로 찾기(상태 파일이 없어도 동작)
IIDS="$(aws ec2 describe-instances \
  --filters "Name=tag:Project,Values=${NAME}" "Name=instance-state-name,Values=pending,running,stopping,stopped" \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
SGID="$(aws ec2 describe-security-groups --filters "Name=group-name,Values=${NAME}-sg" \
  --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null)"

echo "삭제 대상 (리전 ${REGION})"
echo "  EC2      : ${IIDS:-없음}"
echo "  보안 그룹: ${SGID}"
echo "  키 페어  : ${KEY}"
echo "  IAM      : ${ROLE}, ${PROFILE}"
echo "  S3 버킷  : ${BUCKET} (안의 영상 포함)"
echo "  고정 IP  : 태그 Project=${NAME}인 Elastic IP(있으면)"
if [ "${1:-}" != "-y" ]; then
  read -r -p "정말 모두 삭제할까요? 되돌릴 수 없어요 [y/N] " ans
  [ "$ans" = "y" ] || { echo "취소"; exit 1; }
fi

if [ -n "$IIDS" ]; then
  aws ec2 terminate-instances --instance-ids $IIDS >/dev/null && echo "EC2 종료 요청: $IIDS"
  aws ec2 wait instance-terminated --instance-ids $IIDS && echo "EC2 종료됨(디스크도 함께 삭제)"
fi
# 고정 IP(KEEP_ON=1로 만든 것) 해제 — 연결된 채로 두면 시간당 요금이 계속 나간다
for A in $(aws ec2 describe-addresses --filters "Name=tag:Project,Values=${NAME}" \
             --query 'Addresses[].AllocationId' --output text); do
  aws ec2 release-address --allocation-id "$A" && echo "고정 IP 해제: $A"
done
if [ -n "$SGID" ] && [ "$SGID" != "None" ]; then
  aws ec2 delete-security-group --group-id "$SGID" && echo "보안 그룹 삭제"
fi
aws ec2 delete-key-pair --key-name "$KEY" 2>/dev/null && echo "키 페어 삭제"
rm -f "$HOME/${KEY}.pem"

aws iam remove-role-from-instance-profile --instance-profile-name "$PROFILE" --role-name "$ROLE" 2>/dev/null
aws iam delete-instance-profile --instance-profile-name "$PROFILE" 2>/dev/null && echo "인스턴스 프로파일 삭제"
aws iam delete-role-policy --role-name "$ROLE" --policy-name "${NAME}-s3" 2>/dev/null
aws iam delete-role --role-name "$ROLE" 2>/dev/null && echo "IAM 역할 삭제"

if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  aws s3 rm "s3://${BUCKET}" --recursive >/dev/null
  aws s3api delete-bucket --bucket "$BUCKET" && echo "S3 버킷 삭제"
fi

# 남은 것 확인
LEFT_VOL="$(aws ec2 describe-volumes --filters "Name=tag:Project,Values=${NAME}" --query 'Volumes[].VolumeId' --output text)"
LEFT_EIP="$(aws ec2 describe-addresses --query 'Addresses[].PublicIp' --output text)"
[ -n "$LEFT_VOL" ] && echo "⚠ 남은 디스크: $LEFT_VOL (aws ec2 delete-volume --volume-id ...)"
[ -n "$LEFT_EIP" ] && echo "⚠ 계정에 고정 IP(Elastic IP)가 있어요: $LEFT_EIP (쓰지 않으면 해제)"
rm -f "$STATE"
echo "== 삭제 완료. 며칠 뒤 Billing 화면에서 요금이 더 쌓이지 않는지 확인하세요."
