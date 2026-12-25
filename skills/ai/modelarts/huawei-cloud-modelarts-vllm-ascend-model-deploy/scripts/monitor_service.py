#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署后监控（方式 A）：M00 建立表 + pod 状态机 + 逐 pod 日志 + 状态变化主动退出上报。

设计要点（对应 post-deploy-monitor.md）：
  - 身份文件 <out-dir>/monitor.json：{pid, service_id, started_at, followers}；停止/清理只认它，禁止按进程年龄猜；
  - 状态文件 <out-dir>/state.json：service_status / instance / 各 pod state / updated_at / last_hit；
  - 状态变化驱动退出：RUNNING / FAILED / STOPPED、实例重建、pod 消失、HIT、ESCALATE 任一发生即写摘要并退出(0)，
    由调用方在收到完成通知后立即汇报并按需重启——把"被动轮询"变成"主动上报"；
  - 应用日志一 pod 一文件（经 ws_append.py 回放+哈希去重），`[WS]` 控制行进 .ws.log sidecar。
"""
import argparse
import collections
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time

RULES = [
    ('M01', r'Traceback \(most recent call last\)|Fatal Python error'),
    ('M02', r'ValidationError: \d+ validation error'),
    ('M03', r'Flash Comm v1 is only supported when tp_size > 1'),
    ('M04', r'attention heads \(\d+\) must be divisible by tensor parallel size'),
    ('M05', r'expected src to have a size equal to the slice of self'),
    ('M06', r'must use --headless|must not use --headless'),
    ('M07', r"KV transfer 'prefill' config has a conflicting data parallel size"),
    ('M08', r'Did not receive response from front-end process within 5 minutes'),
    ('M09', r'Syntax error: "\('),
    ('M10', r'No available memory for the cache blocks|KV cache is needed, which is larger than|estimated maximum model length'),
    ('M11', r'OOMKilled|ExitCode 137|out of memory'),
    ('M12', r'exec format error'),
    ('M13', r'Repo id must be in the form'),
    ('M14', r"can't open file '/code/|No such file or directory|target dir is invalid|Permission denied"),
    ('M15', r'Address already in use|ZMQError'),
    ('M16', r'hcclCommInitRootInfoConfig|EI0009|transport init error|RootInfoDetect failed'),
    ('M17', r'HCCL_BUFFSIZE_EP is too SMALL|errno 561002|561000'),
    ('M18', r'device hrn5_\d+ already allocated'),
    ('M19', r'ImportError|ModuleNotFoundError|does not recognize this architecture'),
    ('M20', r'ModelArts\.\d{4}'),
    ('M22', r'FailedScheduling|ErrImagePull|ImagePullBackOff|CrashLoopBackOff|Unhealthy'),
]
INIT_CLASS = [('R', r'insufficient memory or CPU'), ('W', r'disk full|disk corruption|OBS download'),
              ('P', r'FailedScheduling'), ('I', r'ErrImagePull|ImagePullBackOff')]
READY_RE = r'Application startup complete|Uvicorn running on|Route server (started|listening)'


def _write_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--infer2', required=True, help='infer_api.py 路径')
    ap.add_argument('--endpoint', required=True)
    ap.add_argument('--region', required=True)
    ap.add_argument('--project-id', required=True)
    ap.add_argument('--workspace-id', default='0')
    ap.add_argument('--service-id', required=True)
    ap.add_argument('--out-dir', default='')
    ap.add_argument('--poll', type=float, default=5.0)
    ap.add_argument('--event-every', type=float, default=10.0)
    ap.add_argument('--retry-interval', type=int, default=1)
    ap.add_argument('--tail', type=int, default=500)
    ap.add_argument('--win', type=float, default=600.0)
    ap.add_argument('--threshold', type=int, default=2)
    ap.add_argument('--max-seconds', type=int, default=3600)
    ap.add_argument('--exit-on-running', type=int, default=1)
    ap.add_argument('--force', action='store_true', help='忽略已有 monitor.json 直接启动')
    a = ap.parse_args()

    sys.path.insert(0, os.path.dirname(os.path.abspath(a.infer2)))
    from infer_api import ApiClient  # noqa: E402
    import psutil  # noqa: E402

    out = a.out_dir or os.path.join('/tmp', 'vllm-mon-' + a.service_id)
    os.makedirs(out, exist_ok=True)
    mon_path = os.path.join(out, 'monitor.json')
    state_path = os.path.join(out, 'state.json')

    # 身份文件：已有存活监控则拒绝启动；否则清理同 SID 残留 follower（禁止按进程年龄猜）
    if os.path.exists(mon_path) and not a.force:
        try:
            old = json.load(open(mon_path, encoding='utf-8'))
            if old.get('pid') and psutil.pid_exists(old['pid']):
                sys.exit(f"[错误] 已有监控在运行 pid={old['pid']}（见 {mon_path}）；如需强启加 --force")
        except (OSError, ValueError):
            pass
    killed = 0
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        if (p.info.get('name') or '').lower() != 'python.exe':
            continue
        cl = ' '.join(p.info.get('cmdline') or [])
        if a.service_id in cl and ('service-log' in cl or 'ws_append.py' in cl):
            try:
                p.terminate()
                killed += 1
            except Exception:
                pass

    client = ApiClient(a.endpoint, a.project_id, auth_mode='aksk',
                       ak=os.environ.get('HW_ACCESS_KEY', ''), sk=os.environ.get('HW_SECRET_KEY', ''),
                       verify=False, workspace_id=a.workspace_id)
    skill_scripts = os.path.dirname(os.path.abspath(__file__))

    def q(fn, *args, **kw):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                return fn(*args, **kw)
            except SystemExit as e:
                return {'__err__': str(e)}

    started = time.time()
    followed = {}
    offsets = {}
    seen_evt = set()
    hits = []
    escalations = []
    prev_status = None
    prev_instance = None
    prev_live = set()
    last_event = 0.0
    last_state = 0.0
    dep = None
    sgn = None
    exit_reason = None

    def save_identity():
        _write_json(mon_path, {'pid': os.getpid(), 'service_id': a.service_id,
                               'started_at': int(started), 'out_dir': out,
                               'followers': {k: v['p'].pid for k, v in followed.items()}})

    def stop_all(archive=False):
        for pod in list(followed):
            rec = followed.pop(pod)
            if rec['p'].poll() is None:
                try:
                    rec['p'].terminate()
                except Exception:
                    pass

    def spawn(role, inst, pod):
        log = os.path.join(out, f'{role}_{pod}.log')
        cmd = [sys.executable, '-B', os.path.join(skill_scripts, 'ws_append.py'),
               '--infer2', os.path.abspath(a.infer2), '--endpoint', a.endpoint, '--region', a.region,
               '--project-id', a.project_id, '--service-id', a.service_id,
               '--service-group', sgn, '--instance', inst, '--pod', pod, '--out', log,
               '--tail', str(a.tail), '--retry-interval', str(a.retry_interval)]
        f = open(log, 'ab', buffering=0)
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT,
                             creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
        followed[pod] = {'p': p, 'f': log, 'role': role, 'inst': inst}
        offsets.setdefault(log, 0)
        save_identity()
        print(f'[follow] {role} {pod} pid={p.pid}', flush=True)

    def state_of(pod, live):
        rec = followed.get(pod)
        if pod not in live:
            return 'DEAD'
        if not rec:
            return 'PENDING'
        def _tail(path):
            try:
                with open(path, 'rb') as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 400000))
                    return f.read().decode('utf-8', 'ignore')
            except OSError:
                return ''
        txt = _tail(rec['f'])
        if re.search(READY_RE, txt):
            return 'READY'
        if '已连接 pod=' in _tail(rec['f'] + '.ws.log'):
            return 'STREAMING'
        if '握手未就绪 HTTP 400' in _tail(rec['f'] + '.ws.log'):
            return 'INIT_WAIT'
        return 'PENDING'

    def scan():
        new_hits = []
        for pod, rec in list(followed.items()):
            path = rec['f']
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            off = offsets.get(path, 0)
            if size <= off:
                continue
            try:
                with open(path, 'rb') as f:
                    f.seek(off)
                    chunk = f.read(size - off).decode('utf-8', 'ignore')
                offsets[path] = size
            except OSError:
                continue
            for line in chunk.splitlines():
                if line.startswith('[WS]') or not line:
                    continue
                for rid, pat in RULES:
                    if re.search(pat, line):
                        key = (pod, rid, line[:200])
                        if key in seen_evt:
                            continue
                        seen_evt.add(key)
                        hits.append({'pod': pod, 'rule': rid, 'line': line[:300]})
                        new_hits.append(hits[-1])
        return new_hits

    def events():
        ev = q(client.call, 'list_infer_service_events', path_args={'service_id': a.service_id},
               query={'limit': '200'})
        now = time.time()
        init_all = []
        for e in (ev.get('data') or ev.get('items') or []):
            info = e.get('event_info') or ''
            ts = e.get('create_at')
            tsec = ts / 1000 if isinstance(ts, int) else now
            for cls, pat in INIT_CLASS:
                if re.search(pat, info):
                    init_all.append((tsec, cls, info))
            k = (ts, info)
            if k in seen_evt:
                continue
            seen_evt.add(k)
            print(f'  EVT {time.strftime("%H:%M:%S", time.localtime(tsec))} {e.get("event_type")} {info[:150]}', flush=True)
        recent = [x for x in init_all if now - x[0] <= a.win and x[0] >= started - 60]
        if len(recent) >= a.threshold:
            classes = sorted({c for _, c, _ in recent})
            key = ('init', 'esc')
            if key not in seen_evt:
                seen_evt.add(key)
                escalations.append({'classes': classes, 'count': len(recent),
                                    'at': time.strftime('%H:%M:%S')})
                print(f'  [ESCALATE] init 失败 {int(a.win)}s 内 {len(recent)} 次(类别 {"/".join(classes)})', flush=True)
        return bool(recent)

    try:
        while time.time() - started < a.max_seconds:
            r = q(client.call, 'show_infer_service', path_args={'service_id': a.service_id})
            st = r.get('status')
            if not dep:
                deps = q(client.call, 'list_infer_deployments', path_args={'service_id': a.service_id}, query={'limit': '10'})
                for d in (deps.get('data') or deps.get('items') or []):
                    if d.get('id'):
                        dep = d['id']
                        sgn = d.get('service_group_name') or ('infer-' + dep)
                        break
            live = {}
            inst_now = None
            if dep:
                ins = q(client.call, 'list_infer_deployment_instances', path_args={'id': a.service_id, 'name': dep}, query={'limit': '10'})
                for i in (ins.get('data') or []):
                    if i.get('status') == 'DELETED':
                        continue
                    inst_now = i.get('instance_name')
                    pods = q(client.call, 'list_infer_deployment_pods',
                             path_args={'id': a.service_id, 'deployment_name': dep, 'name': inst_now}, query={'limit': '50'})
                    for p in (pods.get('data') or []):
                        pn = p.get('pod_name')
                        if pn and p.get('status') != 'DELETED':
                            live[pn] = (inst_now, p.get('pod_role_name') or 'pod')
            for pn, (inst, role) in live.items():
                rec = followed.get(pn)
                if not rec or rec['p'].poll() is not None:
                    if rec:
                        dead = followed.pop(pn, None)
                        if dead and dead['p'].poll() is None:
                            dead['p'].terminate()
                    spawn(role, inst, pn)
            for pn in list(followed):
                if pn not in live:
                    rec = followed.pop(pn)
                    if rec['p'].poll() is None:
                        rec['p'].terminate()

            new_hits = scan()
            if time.time() - last_event >= a.event_every:
                events()
                last_event = time.time()

            pod_states = {pn: state_of(pn, live) for pn in live}
            if time.time() - last_state >= 30 or last_state == 0:
                print(f'[{time.strftime("%H:%M:%S")}] service={st} live_pods={len(live)}', flush=True)
                for pn, (inst, role) in live.items():
                    rec = followed.get(pn)
                    print(f'    {role} | {pn[-30:]} | {inst[-6:]} | {rec["p"].pid if rec else "-"} | {pod_states.get(pn)}', flush=True)
                _write_json(state_path, {'updated_at': int(time.time()), 'service_status': st,
                                         'instance': inst_now, 'pods': pod_states,
                                         'followers': {k: v['p'].pid for k, v in followed.items()},
                                         'hits': hits[-50:], 'escalations': escalations[-10:]})
                last_state = time.time()

            # ---- 状态变化驱动退出 ----
            if new_hits:
                exit_reason = 'HIT'
            elif escalations and not exit_reason:
                exit_reason = 'ESCALATE'
            if prev_instance and inst_now and inst_now != prev_instance:
                exit_reason = exit_reason or 'INSTANCE_REBUILT'
            if prev_live and (prev_live - set(live)):
                exit_reason = exit_reason or 'POD_DISAPPEARED'
            if st in ('FAILED', 'STOPPED', 'DELETING'):
                exit_reason = f'SERVICE_{st}'
            if st == 'RUNNING' and a.exit_on_running:
                exit_reason = exit_reason or 'SERVICE_RUNNING'
            prev_status, prev_instance, prev_live = st, inst_now or prev_instance, set(live)
            if exit_reason:
                break
            time.sleep(a.poll)
    finally:
        summary = {
            'exit_reason': exit_reason or 'MAX_SECONDS',
            'service_status': prev_status,
            'instance': prev_instance,
            'duration_s': int(time.time() - started),
            'pods': {pn: {'state': state_of(pn, prev_live), 'role': followed[pn]['role'] if pn in followed else ''}
                     for pn in prev_live},
            'hits': hits,
            'escalations': escalations,
            'killed_stale': killed,
        }
        sp = os.path.join(out, f'summary-{time.strftime("%Y%m%d%H%M%S")}.json')
        _write_json(sp, summary)
        stop_all()
        save_identity()
        print('=== SUMMARY ===', flush=True)
        print(json.dumps(summary, ensure_ascii=False, indent=1), flush=True)
        print(f'[summary] {sp}', flush=True)


if __name__ == '__main__':
    main()
