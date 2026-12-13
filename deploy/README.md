# AWS 시연 배포 (EC2 + S3, 시연할 때만 켰다가 삭제)

평소에는 PC 로컬 서버로 개발하고, **시연 영상을 찍을 때만** 개인 AWS 계정에 서버를 만들었다가
끝나면 전부 삭제한다. m7i-flex.large(2코어·8GB) 2~3시간 기준 약 $0.3~0.5이고,
신규 계정의 무료 플랜 크레딧에서 빠지므로 실제 결제는 0원.

```
[Android 앱] ──HTTP──▶ [EC2 m7i-flex.large · FastAPI + AI 파이프라인]
     │                        │  IAM 역할(이 버킷만 접근, 접근 키 없음)
     └──presigned PUT/GET──▶ [S3 버킷 · 비공개 · 1일 뒤 자동 삭제]
```

## 파일
| 파일 | 어디서 | 하는 일 |
|---|---|---|
| `aws_up.sh` | AWS CloudShell | S3 버킷·IAM 역할·키 페어·보안 그룹·EC2 생성, 부팅 시 자동 설치 |
| `setup_ec2.sh` | EC2(자동) | 코드 받기 → 패키지·모델 설치 → `privacyblur` 서비스 등록·실행 |
| `idle_shutdown.sh` | EC2(5분마다) | 처리 중 작업 없고 60분간 요청 없으면 서버 중지(깜빡 방지) |
| `aws_down.sh` | AWS CloudShell | 위에서 만든 것 전부 삭제 |

## 시연 당일 순서
1. **준비(한 번만)**: 개인 AWS 계정 가입(플랜 선택에서 **Free plan**), 루트 계정 MFA,
   Billing → Budgets에서 예산 알림(예: $5).
2. AWS 콘솔 오른쪽 위 리전을 **서울(ap-northeast-2)** 로 바꾸고 **CloudShell** 열기.
3. 만들기:
   ```
   curl -fsSLO https://raw.githubusercontent.com/leejaewook-dev/Privacy_Blur-FullStack/main/deploy/aws_up.sh
   bash aws_up.sh
   ```
   끝에 나오는 **공인 IP**를 적어 둔다.
4. 15~20분 기다린 뒤 확인: `curl http://<공인 IP>:8000/api/health` → `{"ok":true,"storage":"s3"}`
5. 폰 앱 홈 → 오른쪽 위 **서버 주소** → `http://<공인 IP>:8000/api` → 연결 확인 → 저장.
   (EC2 서버라 등록자는 새로 등록해야 한다.)
6. 얼굴 스캔 등록 → 영상 처리 → 결과 확인을 **화면 녹화**.
7. **보고서용 캡처(삭제 전에!)**: EC2 실행 화면, S3 버킷의 `uploads/`·`results/`, 앱 서버 주소 화면, Billing 금액.
8. 삭제:
   ```
   curl -fsSLO https://raw.githubusercontent.com/leejaewook-dev/Privacy_Blur-FullStack/main/deploy/aws_down.sh
   bash aws_down.sh
   ```
9. 며칠 뒤 Billing에서 요금이 더 쌓이지 않는지 확인.

## 교수님 체험 기간 동안 계속 켜 두기
```
AWS_REGION=ap-southeast-2 KEEP_ON=1 STOP_AT="2026-12-31 23:59 Asia/Seoul" bash aws_up.sh
```
- 고정 IP(Elastic IP)를 붙여 서버를 껐다 켜도 주소가 바뀌지 않고, 60분 자동 꺼짐은 끈다.
- `STOP_AT` 시각에 서버가 스스로 중지된다(디스크·고정 IP 요금은 남으니 그 뒤 `aws_down.sh`로 삭제).
- m7i-flex.large를 하루 종일 켜 두면 하루 약 $2.5~3(무료 플랜 크레딧에서 차감).
- 새 가입 방식(프로젝트 계정)은 한 리전만 허용될 수 있다. 우리 계정은 시드니(ap-southeast-2)만 허용됨.

## 문제 해결
- 설치 진행 보기: CloudShell에서 `ssh -i ~/privacyblur-demo-key.pem ubuntu@<IP> 'tail -f /var/log/privacyblur-setup.log'`
- 서버 로그: `sudo journalctl -u privacyblur -f`
- 기본 타입은 무료 플랜에서 쓸 수 있는 `m7i-flex.large`. `aws_up.sh`가 시작 전에 프리 티어 대상인지 확인하고,
  아니면 아무것도 만들지 않고 쓸 수 있는 타입 목록을 보여 준다.
  m7i-flex.large가 안 되면 `INSTANCE_TYPE=c7i-flex.large bash aws_up.sh`(4GB라 느릴 수 있어 스왑 4GB를 자동으로 붙임).
- SSH를 내 IP로만 열기: `SSH_CIDR=<내 IP>/32 bash aws_up.sh`

## 보안·비용 설계
- S3: 퍼블릭 접근 전부 차단, 앱은 1시간짜리 presigned URL로만 업로드, 결과는 6시간짜리 presigned URL로 재생.
- 영상(개인정보)은 버킷 수명주기로 1일 뒤 자동 삭제, 등록 얼굴은 사진 대신 벡터만 저장.
- EC2 → S3 권한은 인스턴스 IAM 역할(해당 버킷의 객체만), 코드·설정에 접근 키 없음.
- 쓸 때만 생성 → 끝나면 삭제, 깜빡해도 60분 뒤 자동 중지, 예산 알림.
