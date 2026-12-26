#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 ytpdre/usmap-dump 的 tools/gltf/psa2gltf.py 打时间轴补丁并通过 Contents API 提交。"""
import os, base64, json, urllib.request

REPO = 'ytpdre/usmap-dump'
PATH = 'tools/gltf/psa2gltf.py'
TOK = os.environ['GITHUB_TOKEN']
API = 'https://api.github.com/repos/%s/contents/%s' % (REPO, PATH)

OLD = """        times = [f[1] for f in frames]
        if max(times) <= 0:
            rate = info.get('rate') or 30.0
            times = [f[0]/rate for f in frames]
        # 时间必须单调递增
        mono = all(times[i] <= times[i+1] for i in range(len(times)-1))
        if not mono:
            rate = info.get('rate') or 30.0
            times = [f[0]/rate for f in frames]
"""

NEW = """        times = [f[1] for f in frames]
        # 时间轴一律以「帧序号 / AnimRate」为准：ActorX PSA 的 KeyTime 字段在
        # 本项目中恒为常量（全 1.0），直接采信会让整段动画塌缩到同一时刻，
        # 播放器表现为动作与模型完全脱离。仅在 KeyTime 与帧序号推导时长吻合时保留。
        rate = info.get('rate') or 30.0
        try:
            rate = float(rate)
        except Exception:
            rate = 30.0
        if not (rate > 0):
            rate = 30.0
        ideal = (len(frames) - 1) / rate if len(frames) > 1 else 0.0
        mono = len(times) > 1 and all(times[i] < times[i + 1] for i in range(len(times) - 1))
        uniq = len(set(round(t, 6) for t in times))
        bad_time = (not mono) or uniq <= 1 or max(times) <= 1e-6
        if not bad_time and ideal > 1e-6:
            bad_time = abs(max(times) - ideal) > 0.25 * ideal
        if bad_time:
            times = [f[0] / rate for f in frames]
"""


def req(url, data=None, method=None):
    r = urllib.request.Request(url, data=data, method=method,
                               headers={'Authorization': 'Bearer ' + TOK,
                                        'Accept': 'application/vnd.github+json',
                                        'Content-Type': 'application/json',
                                        'User-Agent': 'marvis'})
    return urllib.request.urlopen(r, timeout=180).read()


def main():
    info = json.loads(req(API))
    src = base64.b64decode(info['content']).decode('utf-8')
    if NEW.split('\n')[1] in src:
        print('already patched'); return
    if OLD not in src:
        print('PATTERN NOT FOUND'); print(src[src.find('times = [f[1]'):][:600]); return
    out = src.replace(OLD, NEW, 1)
    body = json.dumps({'message': 'fix(psa2gltf): rebuild animation timeline from frame index / AnimRate',
                       'content': base64.b64encode(out.encode('utf-8')).decode('ascii'),
                       'sha': info['sha']}).encode()
    r = json.loads(req(API, body, 'PUT'))
    print('patched', r['commit']['sha'][:12])


if __name__ == '__main__':
    main()
