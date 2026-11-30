#!/usr/bin/env python3
"""Huawei Cloud DeH (Dedicated Host) read-only query entry.

Usage: .venv/bin/python3 scripts/huawei_deh.py <subcommand> -h

Only List/Show operations are registered here; creating, updating or
releasing a dedicated host stays out of this skill (write path).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _common import run

REGISTRY = {
    'list_dedicated_hosts': {
        'method': 'list_dedicated_hosts',
        'req': 'ListDedicatedHostsRequest',
        'list': True,
        'action': '查询专属主机列表（含总数，支持按名称/ID/状态/可用区/规格/标签过滤）',
        'resp': ['dedicated_hosts'],
        # DeH 响应里 id/status 的实际字段名是 dedicated_host_id/state，
        # 默认列仍统一显示 id,name,status。
        'default_fields': [['id', 'dedicated_host_id'], ['name', 'name'], ['status', 'state']],
        'map': {
            'id': 'dedicated_host_id',
            'name': 'name',
            'status': 'state',
            'availability_zone': 'availability_zone',
            'flavor': 'flavor',
            'host_type': 'host_type',
            'instance_uuid': 'instance_uuid',
            'tenant': 'tenant',
            'released_at': 'released_at',
            'changes_since': 'changes_since',
        },
        'args': [
            {'opts': ['--name'], 'type': 'str', 'help': '专属主机名称'},
            {'opts': ['--id'], 'type': 'str', 'help': '专属主机ID（精确匹配）'},
            {'opts': ['--status'], 'type': 'str', 'choices': ['available', 'fault', 'released'],
             'help': '专属主机状态：available（可用）/ fault（故障）/ released（已释放）'},
            {'opts': ['--tag'], 'type': 'str', 'action': 'append',
             'help': '专属主机标签过滤，格式 key=value；可重复使用多个 --tag'},
            {'opts': ['--availability_zone'], 'type': 'str', 'help': '专属主机所属可用区，如 cn-north-4a'},
            {'opts': ['--flavor'], 'type': 'str', 'help': '专属主机规格ID，如 deh.physical.s3.large'},
            {'opts': ['--host_type'], 'type': 'str', 'help': '专属主机类型，如 s3'},
            {'opts': ['--instance_uuid'], 'type': 'str', 'help': '按专属主机上的云服务器ID过滤'},
            {'opts': ['--tenant'], 'type': 'str', 'help': '租户ID；仅管理员可指定，all 表示全部租户'},
        ],
    },
    'show_dedicated_host': {
        'method': 'show_dedicated_host',
        'req': 'ShowDedicatedHostRequest',
        'list': False,
        'action': '查询专属主机详情（规格、vCPU/内存总量与可用量、可用区、云服务器列表）',
        'resp': ['dedicated_host'],
        'map': {'dedicated_host_id': 'dedicated_host_id'},
        'args': [
            {'opts': ['--dedicated_host_id'], 'type': 'str', 'required': True,
             'help': '专属主机ID，可通过 list_dedicated_hosts 子命令获取'},
        ],
    },
}


if __name__ == "__main__":
    sys.exit(run("deh", REGISTRY))