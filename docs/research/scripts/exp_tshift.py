#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比三种平移重基策略对个别严重样本的修复效果。
A: T=Tb+(Tt-T0)       （线上 empr 现用）
B: T=Tb               （全部用绑定平移，仅取动画旋转）
C: T=Tb+(Tt-T0) 但仅对根骨生效，其余用绑定平移
"""
import os, sys, glob
import numpy as np
import glbana as G
import lbscheck as L
from audit_all import load_pair, retime_all, bone_err

FPS = 30.0
NODE_PARENT = {}


def build(sk, tracks, tq, mode):
    ov = {}
    for nm, d in tracks.items():
        ni = sk.name2node.get(nm)
        if ni is None:
            continue
        bt, br, bs = sk.local_of(ni)
        t_, r_, s_ = bt.copy(), br.copy(), bs.copy()
        if 'translation' in d:
            t_ = G.sample(d['translation'], tq).astype(np.float64)
        if 'rotation' in d:
            r_ = G.sample(d['rotation'], tq).astype(np.float64)
        t0 = G.sample(d['translation'], 0.0).astype(np.float64) if 'translation' in d else bt
        r0 = G.sample(d['rotation'], 0.0).astype(np.float64) if 'rotation' in d else br
        r0i = G.qnorm(r0) * np.array([-1, -1, -1, 1.0])
        r_ = G.qnorm(G.qmul(br, G.qmul(r0i, G.qnorm(r_))))
        is_root = sk.node_parent[ni] < 0 or sk.node_parent[ni] not in sk.joints
        if mode == 'A':
            t_ = bt + (t_ - t0)
        elif mode == 'B':
            t_ = bt.copy()
        else:
            t_ = (bt + (t_ - t0)) if is_root else bt.copy()
        ov[ni] = (t_, r_, s_)
    return ov


def run(mesh, anim):
    sk, ibm, prims, tracks = load_pair(mesh, anim)
    retime_all(tracks)
    tl = [tracks[n]['rotation'][0] for n in tracks if 'rotation' in tracks[n]]
    dur = max(float(t[-1]) for t in tl) if tl else 0.0
    bindp = L.lbs(*prims, L.skin_mats(sk, None, ibm))
    bb0 = bindp.max(0) - bindp.min(0); vol0 = max(float(np.prod(bb0)), 1e-9)
    bindlen = {}
    for j, ni in enumerate(sk.joints):
        p = sk.node_parent[ni]
        if p < 0:
            continue
        bindlen[j] = (np.linalg.norm(sk.world(ni)[:3, 3] - sk.world(p)[:3, 3]), p, ni)
    out = {}
    for mode in ('A', 'B', 'C'):
        es = []; inf = []
        for f in np.linspace(0.02, 0.98, 5):
            ov = build(sk, tracks, dur * f, mode)
            P = L.lbs(*prims, L.skin_mats(sk, ov, ibm))
            inf.append(float(np.prod(P.max(0) - P.min(0))) / vol0)
            es.append(bone_err(sk, ov, bindlen)[0])
        out[mode] = (round(float(np.median(es)), 4), round(float(np.median(inf)), 2))
    return out


if __name__ == '__main__':
    d = sys.argv[1]
    targets = sys.argv[2:]
    for t in targets:
        ap = glob.glob(os.path.join(d, '*' + t + '_Anim.glb'))
        mp = [m for m in glob.glob(os.path.join(d, '*' + t + '.glb')) if not m.endswith('_Anim.glb')]
        if not ap or not mp:
            print('skip', t); continue
        print('%-40s %s' % (t[:40], run(mp[0], ap[0])), flush=True)
