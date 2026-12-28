#!/bin/bash
# launchd com.offdayz.stories 呼叫:Sona 每日抓完 IG(posts.json 有變)就跑。
# 在專用工作區(固定跟 origin/main)更新旅行筆記並推上線。
set -uo pipefail
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
cd "$(dirname "$0")/.."
log() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
fail() { log "錯誤：$*"; /usr/bin/osascript -e 'on run a' -e 'display notification (item 1 of a) with title "OffDayz 旅行筆記"' -e 'end run' "$*" >/dev/null 2>&1; exit 1; }
[[ "$(git rev-parse --abbrev-ref HEAD)" == HEAD ]] || fail '這裡不是專用工作區，停止'
sleep "${STORIES_WAIT:-60}"   # 等 posts.json 寫完
for try in 1 2; do
    [[ -z "$(git status --porcelain)" ]] || fail '工作區有未提交的改動，停止'
    git fetch -q origin main && git checkout -q --detach origin/main || fail '更新 main 失敗'
    /usr/bin/python3 tools/auto_stories.py; rc=$?
    [[ $rc == 0 || $rc == 3 ]] || fail "產生頁面失敗（$rc）"
    if [[ -n "$(git status --porcelain)" ]]; then
        # 只提交筆記相關檔案
        git add docs/stories docs/data/stories.json docs/index.html
        git commit -qm "旅行筆記：自動加入新發佈的 IG 內容 $(date '+%Y-%m-%d')" || fail '提交失敗'
        if ! git push -q origin HEAD:main; then
            log '推送被拒，重新來一次'; continue
        fi
        log '已推上線'
    fi
    [[ $rc == 3 ]] && fail '有帖文對不到原稿，沒有上站，詳見 log'
    log '完成'; exit 0
done
fail '推送失敗兩次'
