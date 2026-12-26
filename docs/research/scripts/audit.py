#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""骨骼-动作契合度审计：对一对 (mesh.glb, anim.glb) 计算可判别指标。"""
import json, struct, sys, os, math
import numpy as np
import glbana as G

def qangle(a, b):
    """两四元数间的旋转角差（度），忽略符号。"""
    a = G.qnorm(np.asarray(a, float)); b = G.qnorm(np.asarray(b, float))
    d = abs(float(np.dot(a, b)))
    d = min(1.0, d)
    return math.degrees(2*math.acos(d))

def audit(mesh_path, anim_path, verbose=False):
    js, binc = G.load_glb(mesh_path)
    sk = G.Skel(js, binc)
    ajs, tracks, n2n, npar, anim = G.load_tracks(anim_path)
    jn = [sk.nodes[ni].get('name') for ni in sk.joints]
    r = {'mesh': os.path.basename(mesh_path), 'anim': os.path.basename(anim_path),
         'joints': len(jn), 'dup_names': len(sk.name2node) != len(js['nodes'])}
    r['track_names'] = len(tracks)
    r['name_hit'] = sum(1 for n in tracks if n in sk.name2node)
    r['no_rot'] = sum(1 for n in jn if 'rotation' not in tracks.get(n, {}))
    r['no_tr'] = sum(1 for n in jn if 'translation' not in tracks.get(n, {}))
    # 时间轴
    lens = []; uniq = []
    for d in tracks.values():
        t = d['rotation'][0] if 'rotation' in d else d['translation'][0]
        lens.append(len(t)); uniq.append(len(np.unique(np.round(t, 6))))
    r['frames'] = int(np.median(lens)) if lens else 0
    r['time_uniq'] = int(max(uniq)) if uniq else 0
    ts = None
    for d in tracks.values():
        if 'rotation' in d: ts = d['rotation'][0]; break
    if ts is not None:
        r['t0'] = float(ts[0]); r['t1'] = float(ts[-1]); r['dur'] = r['t1'] - r['t0']
    # 首帧 vs bind
    adiff = []; ratio = []; sign_flips = 0; jitter = 0.0; big = 0
    for nm, d in tracks.items():
        ni = sk.name2node.get(nm)
        if ni is None: continue
        bt, br, bs = sk.local_of(ni)
        if 'rotation' in d:
            q = d['rotation'][1]
            adiff.append(qangle(q[0], br))
            # 符号翻转（帧间点积<0 次数）
            qq = q.astype(np.float64)
            qq = qq/np.maximum(1e-9, np.linalg.norm(qq, axis=1))[:, None]
            dots = np.sum(qq[:-1]*qq[1:], axis=1)
            sign_flips += int(np.sum(dots < 0))
            # 帧间角变化（度）最大值
            if len(qq) > 1:
                ang = np.degrees(2*np.arccos(np.clip(np.abs(dots), 0, 1)))
                jitter = max(jitter, float(np.max(ang)))
                big += int(np.sum(ang > 45))
        if 'translation' in d:
            kt = d['translation'][1][0].astype(np.float64)
            lb = np.linalg.norm(bt)
            if lb > 1e-3: ratio.append(float(np.linalg.norm(kt)/lb))
    adiff = np.array(adiff) if adiff else np.array([0.0])
    ratio = np.array(ratio) if ratio else np.array([1.0])
    r['rot_d0_med'] = float(np.median(adiff)); r['rot_d0_max'] = float(adiff.max())
    r['rot_d0_gt30'] = int(np.sum(adiff > 30))
    r['tr_ratio_med'] = float(np.median(ratio))
    r['tr_ratio_out'] = int(np.sum(np.abs(ratio-1) > 0.15))
    r['sign_flips'] = sign_flips; r['jitter_max'] = jitter; r['jumps_gt45'] = big
    return r

if __name__ == '__main__':
    r = audit(sys.argv[1], sys.argv[2])
    for k, v in r.items():
        print('%-14s %s' % (k, v))