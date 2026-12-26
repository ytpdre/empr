#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按帧索引做 LBS，量化不同姿态合成假设下的网格畸变（克苏鲁程度）。
指标：skinned bbox 相对 bind bbox 的各轴膨胀比、顶点离群比例、骨长误差。
"""
import json, struct, sys, os
import numpy as np
import glbana as G

def collect_lbs(js, binc):
    meshes = []
    for nd in js['nodes']:
        if 'mesh' in nd and 'skin' in nd:
            meshes.append((nd, js['meshes'][nd['mesh']]))
    out = []
    for nd, me in meshes:
        for pr in me['primitives']:
            at = pr['attributes']
            if 'JOINTS_0' not in at or 'WEIGHTS_0' not in at: continue
            P = G.acc_read(js, binc, at['POSITION']).astype(np.float64)
            J = G.acc_read(js, binc, at['JOINTS_0']).astype(np.int64)
            W = G.acc_read(js, binc, at['WEIGHTS_0']).astype(np.float64)
            out.append((nd, P, J, W))
    return out

def skin_mats(sk, ov, ibm):
    mats = []
    for j, ni in enumerate(sk.joints):
        W = sk.world(ni, ov)
        mats.append(W @ ibm[j])
    return np.array(mats)

def lbs(P, J, W, M):
    res = np.zeros_like(P)
    for k in range(J.shape[1]):
        w = W[:, k:k+1]; j = J[:, k]
        mm = M[j]                       # (n,4,4)
        ph = np.concatenate([P, np.ones((P.shape[0],1))], 1)[:, :, None]  # n,4,1
        res += w * (mm @ ph)[:, :3, 0]
    return res

def run(mesh_path, anim_path, mesh_name):
    js, binc = G.load_glb(mesh_path)
    sk = G.Skel(js, binc)
    skin = js['skins'][0]
    ibm = G.acc_read(js, binc, skin['inverseBindMatrices']).astype(np.float64).reshape(-1,4,4)
    ibm = np.transpose(ibm, (0,2,1))     # column-major -> row-major
    prims = collect_lbs(js, binc)
    ajs, tracks, name2node, npar, anim = G.load_tracks(anim_path)
    nframes = min(min(d[p][1].shape[0] for p in d) for d in tracks.values())
    bindM = skin_mats(sk, None, ibm)
    P0 = np.concatenate([lbs(P, J, W, bindM) for _, P, J, W in prims])
    bb0 = P0.max(0) - P0.min(0)
    diag0 = np.linalg.norm(bb0)
    print('== %s  frames=%d  verts=%d  bind bbox=%s' % (mesh_name, nframes, P0.shape[0], np.round(bb0,1)))

    hyps = {'local': G.h_local, 'bind*key': G.h_bind_mul, 'key*bind': G.h_mul_bind, 'bind*k*bind^-1': G.h_conj_bind}
    flips = {'none': None,
             'conj_xy': lambda q: np.array([-q[0],-q[1],q[2],q[3]]),
             'inv_xyz': lambda q: np.array([-q[0],-q[1],-q[2],q[3]]),
             'wxyz': lambda q: np.array([q[1],q[2],q[3],q[0]])}
    rows = []
    for hn, h in hyps.items():
        for fn, f in flips.items():
            stat = []
            for fi in (0, nframes//4, nframes//2, 3*nframes//4, nframes-1):
                ov = {}
                for nm, d in tracks.items():
                    ni = sk.name2node.get(nm)
                    if ni is None: continue
                    bt, br, bs = sk.local_of(ni)
                    t_, r_, s_ = bt.copy(), br.copy(), bs.copy()
                    if 'translation' in d: t_ = d['translation'][1][fi].astype(np.float64)
                    if 'scale' in d: s_ = d['scale'][1][fi].astype(np.float64)
                    if 'rotation' in d:
                        q = d['rotation'][1][fi].astype(np.float64)
                        if f: q = f(q)
                        r_ = q
                    r_, t_ = h(sk, ni, r_, t_, br, bt)
                    ov[ni] = (t_, G.qnorm(r_), s_)
                M = skin_mats(sk, ov, ibm)
                Pa = np.concatenate([lbs(P, J, W, M) for _, P, J, W in prims])
                bb = Pa.max(0) - Pa.min(0)
                ratio = np.linalg.norm(bb) / diag0
                # 相邻顶点边长度异常（畸变）
                c = Pa.mean(0)
                rad = np.linalg.norm(Pa - c, axis=1)
                stat.append((ratio, float(np.nanmax(rad)/max(1e-6, np.median(rad)))))
            ratios = [s[0] for s in stat]; spikes = [s[1] for s in stat]
            rows.append((max(ratios), float(np.median(ratios)), max(spikes), hn, fn))
    rows.sort()
    print('   bbox膨胀(max/median)  径向尖刺(max)   假设')
    for r in rows:
        print('   %-8.3f %-8.3f %-8.2f  %s + %s' % r)
    return rows

if __name__ == '__main__':
    run(sys.argv[1], sys.argv[2], os.path.basename(sys.argv[1]))