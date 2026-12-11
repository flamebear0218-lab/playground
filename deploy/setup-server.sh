#!/usr/bin/env bash
# FromSON 서버 처음 설치 (AWS EC2 · Ubuntu 24.04, Arm/x86 모두). 서버를 새로 만들었을 때 한 번만 실행한다.
#
# 사용법 (EC2 → 연결 → EC2 Instance Connect 브라우저 창에 붙여 넣기):
#   curl -fsSL https://raw.githubusercontent.com/flamebear0218-lab/playground/<브랜치>/deploy/setup-server.sh -o setup.sh
#   bash setup.sh <브랜치>
#
# 하는 일: 스왑(메모리 보조) → Docker 설치 → 코드 받기 → 설정(.env) 묻기 → 켜기 → 5분마다 자동 업데이트 등록
# 비밀값(API 키·비밀번호)은 이 서버의 /opt/fromson/.env 에만 저장된다 (저장소·채팅에 올리지 않는다).
set -euo pipefail

BRANCH="${1:-main}"
REPO="https://github.com/flamebear0218-lab/playground.git"
DIR=/opt/fromson
DOMAIN=fromson.co.kr

say() { printf '\n\033[1;33m▶ %s\033[0m\n' "$*"; }

say "1/6 메모리 보조 공간(스왑 2GB) 만들기"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

say "2/6 시간대(서울)·기본 도구·자동 보안 업데이트"
sudo timedatectl set-timezone Asia/Seoul
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git curl unattended-upgrades >/dev/null

say "3/6 Docker 설치"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh >/dev/null
fi

say "4/6 코드 받기 ($BRANCH)"
if [ ! -d "$DIR/.git" ]; then
  sudo git clone -q --branch "$BRANCH" "$REPO" "$DIR"
fi
sudo chown -R "$USER" "$DIR"
echo "$BRANCH" > "$DIR/.branch"

say "5/6 설정(.env) 만들기"
if [ -f "$DIR/.env" ]; then
  echo "이미 있어요. 고치려면: nano $DIR/.env  → 저장 뒤  sudo $DIR/deploy/update.sh --force"
else
  ask() {  # ask 이름 설명 [숨김]
    local v
    if [ "${3:-}" = "secret" ]; then
      read -rsp "  $2: " v </dev/tty; echo
    else
      read -rp "  $2: " v </dev/tty
    fi
    case "$v" in *"'"*) echo "  ※ 작은따옴표(')는 쓸 수 없어요. 빼고 다시 넣어 주세요."; ask "$@"; return;; esac
    printf "%s='%s'\n" "$1" "$v" >> "$DIR/.env"
  }
  umask 077
  {
    echo "# FromSon 서버 설정 (이 파일은 서버에만 있다. 저장소에 올리지 않는다)"
    echo "DOMAIN=$DOMAIN"
    echo "PUBLIC_URL=https://$DOMAIN"
    echo "SESSION_SECRET=$(openssl rand -base64 48 | tr -d '\n/+=')"
    echo "STORE_REPO=flamebear0218-lab/playground-config"
  } > "$DIR/.env"
  echo "값은 Streamlit Secrets에 넣어 둔 것과 같아요. 모르면 엔터로 건너뛰고 나중에 넣어도 돼요."
  echo "(비밀값은 쳐도 화면에 안 보여요. 붙여 넣기: 마우스 오른쪽 또는 Ctrl+Shift+V)"
  ask ADMINS "관리자 구글 이메일 (쉼표로 여러 명)"
  ask ADMIN_PASSWORD "관리 메뉴 비밀번호 (Secrets의 admin_password)" secret
  ask CONTACT "로그인 화면 문의처 (Secrets의 contact)"
  ask GOOGLE_CLIENT_ID "구글 로그인 client_id (Secrets [auth])"
  ask GOOGLE_CLIENT_SECRET "구글 로그인 client_secret (Secrets [auth])" secret
  ask STORE_TOKEN "설정 저장소 열쇠 github_pat_… (Secrets [store] token)" secret
  ask ANTHROPIC_API_KEY "AI 키 sk-ant-… (Secrets [anthropic] api_key)" secret
  chmod 600 "$DIR/.env"
  umask 022
fi

say "6/6 켜기 + 5분마다 자동 업데이트 등록"
sudo tee /etc/systemd/system/fromson-update.service >/dev/null <<EOF
[Unit]
Description=FromSon: 새 코드가 있으면 받아서 다시 켜기
After=docker.service network-online.target
[Service]
Type=oneshot
ExecStart=$DIR/deploy/update.sh
EOF
sudo tee /etc/systemd/system/fromson-update.timer >/dev/null <<EOF
[Unit]
Description=FromSon 자동 업데이트 (5분마다)
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
EOF
chmod +x "$DIR/deploy/update.sh"
sudo systemctl daemon-reload
sudo systemctl enable --now fromson-update.timer >/dev/null
sudo "$DIR/deploy/update.sh" --force

say "끝! 1~3분 뒤 https://$DOMAIN 을 열어 보세요."
echo "  (도메인 연결(DNS)이 아직 퍼지지 않았으면 자물쇠(https) 발급이 늦어질 수 있어요. Caddy가 저절로 다시 시도해요.)"
echo "  상태 보기:  cd $DIR && sudo docker compose ps"
echo "  기록 보기:  cd $DIR && sudo docker compose logs --tail 50"
