#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全量审计：对每对 mesh/anim GLB 量化“动画是否与绑定姿态契合”。
输出 audit_all.tsv 与汇总统计。
"""
import os, sys, glob, json
import numpy as np
import glbana as G
import lbscheck as L

FPS = 30.0
SAMPLE_V = 2200
FRAMES = 5


def acc_fast(js, binc, idx):
    a = js['accessors'][idx]
    n = a['count']; comps = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
    fmt, sz = {'5120': ('i1', 1), '5121': ('u1', 1), '5122': ('i2', 2),
               '5123': ('u2', 2), '5125': ('u4', 4), '5126': ('f4', 4)}[str(a['componentType'])]
    bv = js['bufferViews'][a['bufferView']]
    base = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or comps * sz
    if stride == comps * sz:
        arr = np.frombuffer(binc, dtype=np.dtype('<' + fmt), count=n * comps, offset=base)
        return arr.reshape(n, comps).astype(np.float64)
    out = np.zeros((n, comps), dtype=np.float64)
    for i in range(n):
        out[i] = np.frombuffer(binc, dtype=np.dtype('<' + fmt), count=comps, offset=base + i * stride)
    return out


def load_pair(mesh_path, anim_path):
    js, binc = G.load_glb(mesh_path)
    sk = G.Skel(js, binc)
    skin = js['skins'][0]
    ibm = acc_fast(js, binc, skin['inverseBindMatrices']).reshape(-1, 4, 4)
    ibm = np.transpose(ibm, (0, 2, 1))
    P, J, W = [], [], []
    for nd in js['nodes']:
        if 'mesh' in nd and 'skin' in nd:
            for pr in js['meshes'][nd['mesh']]['primitives']:
                at = pr['attributes']
                if 'JOINTS_0' not in at:
                    continue
                P.append(acc_fast(js, binc, at['POSITION']))
                J.append(acc_fast(js, binc, at['JOINTS_0']).astype(np.int64))
                W.append(acc_fast(js, binc, at['WEIGHTS_0']))
    if not P:
        raise RuntimeError('no skinned primitive')
    P = np.concatenate(P); J = np.concatenate(J); W = np.concatenate(W)
    if P.shape[0] > SAMPLE_V:
        sel = np.random.RandomState(1).choice(P.shape[0], SAMPLE_V, replace=False)
        P, J, W = P[sel], J[sel], W[sel]
    ajs, tracks, n2n, npar, anim = G.load_tracks(anim_path)
    return sk, ibm, (P, J, W), tracks


def retime_all(tracks):
    n = 0
    for nm, d in tracks.items():
        for prop in ('rotation', 'translation', 'scale'):
            if prop not in d:
                continue
            t, v = d[prop]
            mono = len(t) > 1 and t[-1] > 1e-4 and bool(np.all(np.diff(t) > 0))
            if not mono:
                d[prop] = (np.arange(len(t), dtype=np.float64) / FPS, v); n += 1
    return n


def build_ov(sk, tracks, tq, mode):
    ov = {}
    if mode == 'bind':
        return ov
    for nm, d in tracks.items():
        ni = sk.name2node.get(nm)
        if ni is None:
            continue
        bt, br, bs = sk.local_of(ni)
        t_ = bt.copy(); r_ = br.copy(); s_ = bs.copy()
        if 'translation' in d:
            t_ = G.sample(d['translation'], tq).astype(np.float64)
        if 'scale' in d:
            s_ = G.sample(d['scale'], tq).astype(np.float64)
        if 'rotation' in d:
            r_ = G.sample(d['rotation'], tq).astype(np.float64)
        if mode == 'empr':
            t0 = G.sample(d['translation'], 0.0).astype(np.float64) if 'translation' in d else bt
            r0 = G.sample(d['rotation'], 0.0).astype(np.float64) if 'rotation' in d else br
            par = sk.node_parent[ni]
            if par < 0 or par not in sk.joints:
                t_ = bt + (t_ - t0)   # 根骨保留 root motion
            else:
                t_ = bt.copy()        # 其余骨骼只用绑定平移
            r0i = G.qnorm(r0) * np.array([-1, -1, -1, 1.0])
            r_ = G.qnorm(G.qmul(br, G.qmul(r0i, G.qnorm(r_))))
        ov[ni] = (t_, G.qnorm(r_), s_)
    return ov


def bone_err(sk, ov, bindlen):
    e = []
    for j, (ref, p, ni) in bindlen.items():
        if ref < 1e-4:
            continue
        pa = sk.world(ni, ov)[:3, 3]; pb = sk.world(p, ov)[:3, 3]
        e.append(abs(np.linalg.norm(pa - pb) - ref) / ref)
    if not e:
        return 0.0, 0.0
    a = np.array(e)
    return float(a.max()), float(np.median(a))


def audit(mesh_path, anim_path):
    sk, ibm, prims, tracks = load_pair(mesh_path, anim_path)
    nfix = retime_all(tracks)
    tl = [tracks[n]['rotation'][0] for n in tracks if 'rotation' in tracks[n]]
    dur = max(float(t[-1]) for t in tl) if tl else 0.0
    bindM = L.skin_mats(sk, None, ibm)
    bindP = L.lbs(*prims, bindM)
    bb0 = bindP.max(0) - bindP.min(0)
    c0 = (bindP.max(0) + bindP.min(0)) / 2
    vol0 = max(float(np.prod(bb0)), 1e-9)
    bindlen = {}
    for j, ni in enumerate(sk.joints):
        p = sk.node_parent[ni]
        if p < 0:
            continue
        d = np.linalg.norm(sk.world(ni)[:3, 3] - sk.world(p)[:3, 3])
        bindlen[j] = (d, p, ni)
    joined = sum(1 for n in tracks if n in sk.name2node)
    res = {'joints': len(sk.joints), 'tracks': len(tracks), 'hit': joined,
           'frames': int(len(tl[0])) if tl else 0, 'dur': round(dur, 3), 'timefix': nfix}
    for mode in ('raw', 'empr'):
        outs = []; errs = []; inff = []; disp = []
        for f in np.linspace(0.02, 0.98, FRAMES):
            tq = dur * f
            ov = build_ov(sk, tracks, tq, mode)
            P = L.lbs(*prims, L.skin_mats(sk, ov, ibm))
            bb = P.max(0) - P.min(0)
            inff.append(float(np.prod(bb)) / vol0)
            outs.append(float(np.mean(np.any(P > bindP.max(0) + 1e-6, 1) |
                                      np.any(P < bindP.min(0) - 1e-6, 1))))
            disp.append(float(np.linalg.norm((P.max(0) + P.min(0)) / 2 - c0) / max(np.linalg.norm(bb0), 1e-9)))
            em, ed = bone_err(sk, ov, bindlen)
            errs.append((em, ed))
        res[mode + '_inflate'] = round(float(np.median(inff)), 3)
        res[mode + '_out'] = round(float(np.median(outs)), 3)
        res[mode + '_shift'] = round(float(np.median(disp)), 3)
        res[mode + '_boneerr'] = round(float(np.median([x[0] for x in errs])), 4)
        res[mode + '_bonemed'] = round(float(np.median([x[1] for x in errs])), 4)
    return res


def main(d, out_tsv):
    rows = []
    anims = sorted(glob.glob(os.path.join(d, '*_Anim.glb')))
    for i, ap in enumerate(anims):
        stem = os.path.basename(ap).replace('_Anim.glb', '')
        tail = stem.split('__')[-1]
        base = tail
        mps = [m for m in glob.glob(os.path.join(d, '*' + tail + '.glb'))
               if not m.endswith('_Anim.glb')]
        if not mps:
            print('  MISS mesh', base, flush=True); continue
        try:
            r = audit(mps[0], ap)
        except Exception as e:
            print('  ERR %s %s' % (base, str(e)[:80]), flush=True)
            continue
        r['name'] = base
        rows.append(r)
        if (i + 1) % 10 == 0:
            print('  ...%d/%d' % (i + 1, len(anims)), flush=True)
    keys = ['name', 'joints', 'tracks', 'hit', 'frames', 'dur', 'timefix',
            'raw_inflate', 'raw_out', 'raw_shift', 'raw_boneerr', 'raw_bonemed',
            'empr_inflate', 'empr_out', 'empr_shift', 'empr_boneerr', 'empr_bonemed']
    with open(out_tsv, 'w') as f:
        f.write('\t'.join(keys) + '\n')
        for r in rows:
            f.write('\t'.join(str(r.get(k, '')) for k in keys) + '\n')
    import statistics as st
    n = len(rows)
    print('== pairs=%d' % n)
    print('  时间轴需重建的对数: %d (%.0f%%)' % (sum(1 for r in rows if r['timefix'] > 0), 100.0 * sum(1 for r in rows if r['timefix'] > 0) / max(n, 1)))
    for mode in ('raw', 'empr'):
        out = [r[mode + '_out'] for r in rows]
        inf = [r[mode + '_inflate'] for r in rows]
        sh = [r[mode + '_shift'] for r in rows]
        be = [r[mode + '_boneerr'] for r in rows]
        print('  %-5s 出框率 med=%.3f 严重(>0.5)=%d  inflate med=%.2f 偏离>0.2 =%d  骨长err med=%.4f >0.1=%d'
              % (mode, st.median(out), sum(1 for x in out if x > 0.5), st.median(inf),
                 sum(1 for x in sh if x > 0.2), st.median(be), sum(1 for x in be if x > 0.1)))
    return rows


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
