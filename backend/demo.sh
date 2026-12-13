#!/usr/bin/env bash
# 用 curl 從建立專案走到「交付」。先啟動後端：./backend/run.sh
B="${BASE:-http://127.0.0.1:8000}/api"
j() { jq -r "$1"; }
P=$(curl -s -X POST "$B/projects?wait=true" -H 'content-type: application/json' \
  -d '{"idea":"大學生二手教科書交換平台"}' | j .id); echo "project=$P"
st() { curl -s "$B/projects/$P" ; }
say() { echo "→ $(st | jq -c '{status,stage,round,wait:.waiting_for.type,cp:.pending_checkpoint.kind}')"; }
msg() { curl -s -X POST "$B/projects/$P/messages?wait=true" -H 'content-type: application/json' -d "{\"content\":\"$1\"}" >/dev/null; say; }
dec() { local cid; cid=$(st | j .pending_checkpoint.id)
  curl -s -X POST "$B/projects/$P/checkpoints/$cid/decision?wait=true" -H 'content-type: application/json' -d "$1" >/dev/null; say; }
say
msg "同校大學生、兩者都要"
msg "校內面交"
dec '{"option_ids":["approve"]}'                       # 把關點1 確認需求
dec '{"option_ids":["mvp-1","mvp-2","mvp-3"]}'         # 把關點2 選 MVP
dec "{\"option_ids\":[\"$(st | jq -r '.pending_checkpoint.options[0].id')\"]}"                   # 把關點3 選風格（驗收退回一輪後才到把關點4）
dec '{"option_ids":["accept"]}'                        # 把關點4 試用
echo "artifacts:"; curl -s "$B/projects/$P/artifacts" | jq -c '.[]'
