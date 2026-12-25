#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单 pod 日志写入器：应用日志按行哈希去重追加；`[WS]` 连接/心跳控制行写到独立 sidecar。

设计要点：
  - 服务端 `/log` WebSocket 单连接寿命约 60s（硬上限，与是否有数据无关），必须持续重连；
  - 每次连接 `--tail-lines N` 回放最近 N 行：首次拿头部，重连补齐断线窗口；
  - 保留最近 window 行哈希，回放窗口内已存在的行跳过 → 重连不重复、不丢；
  - `[WS]` 控制行写 `<out>.ws.log`，主日志只留应用输出；
  - 一个 pod 一个主日志文件，只追加，禁止轮转。

用法：
  python scripts/ws_append.py \
      --infer2 <infer2>/scripts/infer_api.py \
      --endpoint https://modelarts-<region>.myhuaweicloud.com --region <region> \
      --project-id <PID> --service-id <SID> \
      --service-group infer-<部署ID> --instance <实例名> --pod <pod名> \
      --out /tmp/vllm-mon-<SID>/<role>_<pod>.log [--tail 500] [--retry-interval 1]
"""
import argparse
import collections
import os
import subprocess
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--infer2', required=True, help='infer_api.py 路径')
    ap.add_argument('--endpoint', required=True)
    ap.add_argument('--region', required=True)
    ap.add_argument('--project-id', required=True)
    ap.add_argument('--service-id', required=True)
    ap.add_argument('--service-group', required=True,
                    help='list_infer_deployments 返回的 service_group_name（infer-<部署ID>），不是部署 ID')
    ap.add_argument('--instance', required=True)
    ap.add_argument('--pod', required=True)
    ap.add_argument('--out', required=True, help='应用日志（主）')
    ap.add_argument('--ctrl-out', default='', help='控制行 sidecar，缺省 <out>.ws.log')
    ap.add_argument('--tail', type=int, default=500)
    ap.add_argument('--retry-interval', type=int, default=1)
    ap.add_argument('--window', type=int, default=5000, help='去重哈希窗口（行数）')
    a = ap.parse_args()

    ctrl = a.ctrl_out or (a.out + '.ws.log')
    recent = collections.deque(maxlen=a.window)
    seen = set()
    if os.path.exists(a.out):
        try:
            with open(a.out, encoding='utf-8', errors='ignore') as f:
                for line in f.readlines()[-a.window:]:
                    h = hash(line.rstrip('\n'))
                    recent.append(h)
                    seen.add(h)
        except OSError:
            pass

    cmd = [sys.executable, '-B', a.infer2,
           '--endpoint', a.endpoint, '--region', a.region,
           '--project-id', a.project_id, '--auth', 'aksk',
           'service-log', a.service_id, '--source', 'ws', '--follow', '--auto-retry',
           '--retry-interval', str(a.retry_interval), '--max-attempts', '0',
           '--tail-lines', str(a.tail),
           '--deployment-name', a.service_group, '--instance-name', a.instance,
           '--pod-name', a.pod]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding='utf-8', errors='ignore', bufsize=1)

    budget = 0
    with open(a.out, 'a', encoding='utf-8', buffering=1) as fo, \
            open(ctrl, 'a', encoding='utf-8', buffering=1) as fc:
        for line in p.stdout:
            line = line.rstrip('\n')
            if '已连接 pod=' in line:
                budget = a.tail
                fc.write(line + '\n')
                continue
            if line.startswith('[WS]'):
                fc.write(line + '\n')
                continue
            h = hash(line)
            if budget > 0:
                budget -= 1
                if h in seen:
                    continue
            fo.write(line + '\n')
            recent.append(h)
            seen.add(h)


if __name__ == '__main__':
    main()
