#!/usr/bin/env bash
# 새 코드가 있으면 받아서 다시 켠다. 서버가 5분마다 저절로 실행한다 (fromson-update.timer).
# 지금 바로 다시 켜기:  sudo /opt/fromson/deploy/update.sh --force
# 매주 데이터 갱신(GitHub Actions)이 저장소에 올라오면 이 스크립트가 받아서 반영한다.
set -euo pipefail

main() {  # 함수로 감싼다: 실행 중에 이 파일이 새 버전으로 바뀌어도 꼬이지 않게
  local dir=/opt/fromson
  cd "$dir"
  local branch g
  branch=$(cat .branch 2>/dev/null || echo main)
  g="git -c safe.directory=$dir"
  $g fetch -q origin "$branch"
  if [ "${1:-}" != "--force" ] && [ "$($g rev-parse HEAD)" = "$($g rev-parse FETCH_HEAD)" ]; then
    return 0  # 바뀐 것 없음
  fi
  $g reset -q --hard FETCH_HEAD
  docker compose up -d --build --remove-orphans
  docker image prune -f >/dev/null
  echo "$(date '+%F %T') 반영: $($g log -1 --format='%h %s')" | tee -a /var/log/fromson-update.log
}

main "$@"
exit 0
