#!/usr/bin/env bash
# PrivacyBlur 시연용 AWS 리소스 만들기 — AWS CloudShell(서울 리전)에서 실행.
#
#   curl -fsSLO https://raw.githubusercontent.com/leejaewook-dev/Privacy_Blur-FullStack/main/deploy/aws_up.sh
#   bash aws_up.sh
#
# 만드는 것(모두 이름 privacyblur-demo*, 태그 Project=privacyblur-demo):
#   S3 버킷(비공개·1일 뒤 자동 삭제) / EC2용 IAM 역할(그 버킷만 접근) / 키 페어 / 보안 그룹(22, 8000)
#   EC2 m7i-flex.large(2코어·8GB, 무료 플랜 대상) Ubuntu 24.04 + 디스크 30GB
#   — 부팅하면 deploy/setup_ec2.sh가 서버를 자동 설치
# 끝나면 aws_down.sh로 전부 지운다.
set -euo pipefail

REGION="${AWS_REGION:-ap-northeast-2}"
NAME="privacyblur-demo"
# 2025-07 이후 가입한 무료 플랜 계정은 프리 티어 대상 타입만 실행된다(t3.large는 불가).
INSTANCE_TYPE="${INSTANCE_TYPE:-m7i-flex.large}"
REPO="${REPO:-https://github.com/leejaewook-dev/Privacy_Blur-FullStack.git}"
BRANCH="${BRANCH:-main}"
SSH_CIDR="${SSH_CIDR:-0.0.0.0/0}"   # 가능하면 내 IP/32로 좁히기: SSH_CIDR=1.2.3.4/32 bash aws_up.sh
# 계속 켜 두기(교수님 체험 기간 등): KEEP_ON=1 → 고정 IP(Elastic IP) 연결 + 60분 자동 꺼짐 끄기
#   STOP_AT="2026-12-31 23:59 Asia/Seoul" 을 주면 그 시각에 서버를 자동 중지(삭제는 aws_down.sh)
KEEP_ON="${KEEP_ON:-0}"
STOP_AT="${STOP_AT:-}"
if [ "$KEEP_ON" = "1" ]; then IDLE_MINUTES=0; else IDLE_MINUTES="${PB_IDLE_MINUTES:-60}"; fi
export AWS_DEFAULT_REGION="$REGION"

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
BUCKET="${BUCKET:-${NAME}-${ACCOUNT}}"
STATE="$HOME/${NAME}.env"
TAGS="Key=Project,Value=${NAME}"
RAW="${REPO%.git}"; RAW="${RAW/github.com/raw.githubusercontent.com}/${BRANCH}"

echo "== 계정 ${ACCOUNT} / 리전 ${REGION} / 버킷 ${BUCKET} / ${INSTANCE_TYPE}"

# ---------- 0. 무료 플랜에서 쓸 수 있는 타입인지 먼저 확인(아무것도 만들기 전에) ----------
FREE_TYPES="$(aws ec2 describe-instance-types --filters Name=free-tier-eligible,Values=true \
  --query 'InstanceTypes[].InstanceType' --output text 2>/dev/null || true)"
if [ -n "$FREE_TYPES" ] && ! grep -qwF "$INSTANCE_TYPE" <<<"$FREE_TYPES"; then
  echo "!! ${INSTANCE_TYPE}은(는) 이 계정·리전의 프리 티어 대상이 아니다(무료 플랜이면 실행이 거부됨)."
  echo "   프리 티어 대상: ${FREE_TYPES}"
  echo "   다른 타입으로:  INSTANCE_TYPE=<타입> bash aws_up.sh"
  echo "   유료 플랜이라 그대로 쓰려면: ALLOW_NON_FREE=1 bash aws_up.sh"
  [ "${ALLOW_NON_FREE:-0}" = "1" ] || exit 1
fi

# ---------- 1. S3 버킷 ----------
if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "S3 버킷 있음: $BUCKET"
else
  aws s3api create-bucket --bucket "$BUCKET" \
    --create-bucket-configuration "LocationConstraint=${REGION}" >/dev/null
  echo "S3 버킷 만듦: $BUCKET"
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{${TAGS}}]"
# 원본·결과 영상은 1일 뒤 자동 삭제(개인정보 최소 보관)
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration '{
  "Rules": [
    {"ID": "expire-uploads", "Status": "Enabled", "Filter": {"Prefix": "uploads/"}, "Expiration": {"Days": 1}},
    {"ID": "expire-results", "Status": "Enabled", "Filter": {"Prefix": "results/"}, "Expiration": {"Days": 1}}
  ]}'

# ---------- 2. IAM 역할(EC2 → 이 버킷만) ----------
ROLE="${NAME}-ec2-role"
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --tags "$TAGS" --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]
  }' >/dev/null
  echo "IAM 역할 만듦: $ROLE"
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name "${NAME}-s3" --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": [\"s3:GetObject\", \"s3:PutObject\", \"s3:DeleteObject\"],
     \"Resource\": \"arn:aws:s3:::${BUCKET}/*\"},
    {\"Effect\": \"Allow\", \"Action\": [\"s3:ListBucket\"], \"Resource\": \"arn:aws:s3:::${BUCKET}\"}
  ]}"
PROFILE="${NAME}-profile"
if ! aws iam get-instance-profile --instance-profile-name "$PROFILE" >/dev/null 2>&1; then
  aws iam create-instance-profile --instance-profile-name "$PROFILE" >/dev/null
  aws iam add-role-to-instance-profile --instance-profile-name "$PROFILE" --role-name "$ROLE"
  echo "인스턴스 프로파일 만듦(전파 대기 15초)"; sleep 15
fi

# ---------- 3. 키 페어 ----------
KEY="${NAME}-key"
PEM="$HOME/${KEY}.pem"
if ! aws ec2 describe-key-pairs --key-names "$KEY" >/dev/null 2>&1; then
  aws ec2 create-key-pair --key-name "$KEY" --tag-specifications "ResourceType=key-pair,Tags=[{${TAGS}}]" \
    --query KeyMaterial --output text > "$PEM"
  chmod 400 "$PEM"
  echo "키 페어 만듦: $PEM (CloudShell 메뉴 Actions → Download file 로 PC에 받기)"
fi

# ---------- 4. 보안 그룹 ----------
VPC="$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)"
SG="$(aws ec2 describe-security-groups --filters "Name=group-name,Values=${NAME}-sg" "Name=vpc-id,Values=${VPC}" \
      --query 'SecurityGroups[0].GroupId' --output text)"
if [ "$SG" = "None" ]; then
  SG="$(aws ec2 create-security-group --group-name "${NAME}-sg" --description "PrivacyBlur demo" \
        --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{${TAGS}}]" \
        --query GroupId --output text)"
  aws ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 22 --cidr "$SSH_CIDR" >/dev/null
  aws ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 8000 --cidr 0.0.0.0/0 >/dev/null
  echo "보안 그룹 만듦: $SG (22 ← ${SSH_CIDR}, 8000 ← 전체)"
fi

# ---------- 5. EC2 ----------
AMI="$(aws ssm get-parameter \
  --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id \
  --query Parameter.Value --output text)"
USERDATA="$(mktemp)"
cat > "$USERDATA" <<EOF
#!/bin/bash
export PB_S3_BUCKET="${BUCKET}" AWS_REGION="${REGION}" REPO="${REPO}" BRANCH="${BRANCH}"
export PB_IDLE_MINUTES="${IDLE_MINUTES}" PB_STOP_AT="${STOP_AT}"
curl -fsSL "${RAW}/deploy/setup_ec2.sh" -o /root/setup_ec2.sh
bash /root/setup_ec2.sh > /var/log/privacyblur-setup.log 2>&1
EOF
IID="$(aws ec2 run-instances --image-id "$AMI" --instance-type "$INSTANCE_TYPE" \
  --key-name "$KEY" --security-group-ids "$SG" \
  --iam-instance-profile "Name=${PROFILE}" \
  --instance-initiated-shutdown-behavior stop \
  --metadata-options HttpTokens=required \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=30,VolumeType=gp3,DeleteOnTermination=true}' \
  --user-data "file://${USERDATA}" \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=${NAME}},{${TAGS}}]" \
                       "ResourceType=volume,Tags=[{${TAGS}}]" \
  --query 'Instances[0].InstanceId' --output text)"
rm -f "$USERDATA"
echo "EC2 시작: $IID — 실행 대기..."
aws ec2 wait instance-running --instance-ids "$IID"
IP="$(aws ec2 describe-instances --instance-ids "$IID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"

# ---------- 6. 고정 IP(KEEP_ON=1일 때만) — 서버를 껐다 켜도 앱에 넣은 주소가 그대로 ----------
EIP_ALLOC=""
if [ "$KEEP_ON" = "1" ]; then
  EIP_ALLOC="$(aws ec2 describe-addresses --filters "Name=tag:Project,Values=${NAME}" \
               --query 'Addresses[0].AllocationId' --output text)"
  if [ "$EIP_ALLOC" = "None" ] || [ -z "$EIP_ALLOC" ]; then
    EIP_ALLOC="$(aws ec2 allocate-address --domain vpc \
                 --tag-specifications "ResourceType=elastic-ip,Tags=[{${TAGS}}]" \
                 --query AllocationId --output text)"
  fi
  aws ec2 associate-address --instance-id "$IID" --allocation-id "$EIP_ALLOC" >/dev/null
  IP="$(aws ec2 describe-addresses --allocation-ids "$EIP_ALLOC" --query 'Addresses[0].PublicIp' --output text)"
  echo "고정 IP 연결: $IP"
fi

cat > "$STATE" <<EOF
EIP_ALLOC=${EIP_ALLOC}
REGION=${REGION}
BUCKET=${BUCKET}
INSTANCE_ID=${IID}
PUBLIC_IP=${IP}
SG=${SG}
KEY=${KEY}
ROLE=${ROLE}
PROFILE=${PROFILE}
EOF

cat <<EOF

== 완료 ==
EC2      : ${IID}  (${INSTANCE_TYPE})
계속 켜 둠: $([ "$KEEP_ON" = "1" ] && echo "예(고정 IP, 자동 꺼짐 없음${STOP_AT:+, ${STOP_AT}에 자동 중지})" || echo "아니오(60분 무요청 시 자동 중지)")
공인 IP  : ${IP}
S3 버킷  : ${BUCKET}
앱 서버 주소(홈 화면 → 서버 주소): http://${IP}:8000/api

서버 자동 설치에 15~20분 걸린다(모델 약 770MB). 진행 확인:
  ssh -i ${PEM} ubuntu@${IP} 'tail -f /var/log/privacyblur-setup.log'
준비되면:
  curl http://${IP}:8000/api/health     → {"ok":true,"storage":"s3"}

다 쓰고 나면: bash aws_down.sh   (상태 파일: ${STATE})
EOF
