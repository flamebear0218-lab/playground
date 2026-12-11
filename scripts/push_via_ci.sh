#!/usr/bin/env bash
# 데이터 갱신 커밋 올리기 (GitHub Actions 안에서 실행).
# main은 "자동 시험(server·web·docker) 통과 필수" 규칙으로 보호된다. 그래서 main에 올릴 때는:
#   1) 임시 브랜치(auto/data-실행번호)에 먼저 올리고  2) 그 커밋으로 자동 시험을 돌리고
#   3) 세 시험이 모두 통과하면 같은 커밋을 main에 올린다. 하나라도 실패하면 main에 올리지 않는다(작업 실패 → 메일).
# main이 아닌 브랜치(작업 브랜치)는 그냥 올린다.
# 필요: env GH_TOKEN, 권한 contents:write · actions:write · checks:read
set -euo pipefail
target="${GITHUB_REF_NAME}"
git pull --rebase origin "$target"            # 다른 작업이 먼저 저장했으면 받아서 이어 붙인다
if [ "$target" != "main" ]; then
  git push origin "HEAD:refs/heads/$target"
  exit 0
fi
if [ "$(git rev-parse HEAD)" = "$(git rev-parse "origin/$target")" ]; then
  echo "올릴 새 커밋이 없어요."; exit 0
fi
sha=$(git rev-parse HEAD)
tmp="auto/data-${GITHUB_RUN_ID}"
cleanup() { git push -q origin --delete "$tmp" 2>/dev/null || true; }
trap cleanup EXIT
git push origin "HEAD:refs/heads/$tmp"
gh workflow run test.yml --ref "$tmp"
echo "자동 시험을 기다리는 중 (커밋 ${sha:0:7})…"
for _ in $(seq 1 90); do                       # 최대 30분
  sleep 20
  runs=$(gh api "repos/${GITHUB_REPOSITORY}/commits/${sha}/check-runs?per_page=100" \
    --jq '[.check_runs[] | select(.name=="server" or .name=="web" or .name=="docker") | "\(.name)=\(.status)/\(.conclusion)"] | join(" ")')
  echo "  $runs"
  case " $runs " in *"/failure"*|*"/cancelled"*|*"/timed_out"*) echo "자동 시험 실패 → main에 올리지 않아요."; exit 1;; esac
  ok=$(echo "$runs" | tr ' ' '\n' | grep -c "=completed/success" || true)
  if [ "$ok" -ge 3 ]; then
    git push origin "${sha}:refs/heads/${target}"
    echo "시험 통과 → main에 올렸어요 (${sha:0:7})."
    exit 0
  fi
done
echo "30분 안에 자동 시험이 끝나지 않았어요."; exit 1
