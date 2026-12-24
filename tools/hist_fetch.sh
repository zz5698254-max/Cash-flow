#!/bin/sh
# 續抓 2020～2024 的 5 分 K（history_ext.py plan 排好的），近的半年先抓；額度用完就停，隔天重跑同一行會接著抓。
# 用法：sh tools/hist_fetch.sh <金鑰所在的 .py 路徑>（只把路徑交給 sj_fetch.py）
cd "$(dirname "$0")/.." || exit 1
export PYTHONIOENCODING=utf-8
for h in 2024H2 2024H1 2023H2 2023H1 2022H2 2022H1 2021H2 2021H1 2020H2 2020H1; do
  echo "== $h"
  python tools/sj_fetch.py --cred-file "$1" --days-file data/raw/nightly/hist/plan_$h.csv --five --out data/raw/sj5m_old --sleep 0.15 > data/raw/nightly/hist/last.log 2>&1
  rc=$?
  grep -E "^\[" data/raw/nightly/hist/last.log | tail -n 1
  [ $rc -ne 0 ] && { echo "STOP $h"; exit 1; }
done
echo ALL-DONE
