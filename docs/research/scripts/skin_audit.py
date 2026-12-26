#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""蒙皮数据自洽性审计：joint 索引越界 / 权重归一 / IBM 与骨架一致性 / 多 skin。"""
import os, sys, glob, json
import numpy as np
import glbana as G


def acc_fast(js, binc, idx):
    a = js['accessors'][idx]
    n = a['count']; comps = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}[a['type']]
    fmt, sz = {'5120': ('i1', 1), '5121': ('u1', 1), '5122': ('i2', 2),
               '5123': ('u2', 2), '5125': ('u4', 4), '5126': ('f4', 4)}[str(a['componentType'])]
    bv = js['bufferViews'][a['bufferView']]
    base = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or comps * sz
    if stride == comps * sz:
        return np.frombuffer(binc, dtype=np.dtype('<' + fmt), count=n * comps,
                             offset=base).reshape(n, comps).astype(np.float64)
    out = np.zeros((n, comps))
    for i in range(n):
        out[i] = np.frombuffer(binc, dtype=np.dtype('<' + fmt), count=comps, offset=base + i * stride)
    return out


def check(path):
    js, binc = G.load_glb(path)
    sk = G.Skel(js, binc)
    nj = len(sk.joints)
    r = {'name': os.path.basename(path)}
    r['skins'] = len(js.get('skins', []))
    r['nodes'] = len(js['nodes'])
    r['joints'] = nj
    r['meshnodes'] = sum(1 for n in js['nodes'] if 'mesh' in n and 'skin' in n)
    jmax = -1; wsum_bad = 0; verts = 0; dup = 0
    names = [n.get('name', '') for n in js['nodes']]
    seen = {}
    for i, nm in enumerate(names):
        if nm in seen and 'mesh' not in js['nodes'][i]:
            dup += 1
        seen[nm] = i
    for nd in js['nodes']:
        if 'mesh' not in nd or 'skin' not in nd:
            continue
        for pr in js['meshes'][nd['mesh']]['primitives']:
            at = pr['attributes']
            if 'JOINTS_0' not in at:
                continue
            J = acc_fast(js, binc, at['JOINTS_0'])
            Wt = acc_fast(js, binc, at['WEIGHTS_0'])
            jmax = max(jmax, int(J.max()))
            s = Wt.sum(1)
            wsum_bad += int(np.sum(np.abs(s - 1.0) > 0.02))
            verts += J.shape[0]
    r['jmax'] = jmax
    r['oob'] = int(jmax >= nj) if nj else 2
    r['wbad'] = wsum_bad
    r['verts'] = verts
    r['dupname'] = dup
    # IBM vs 骨架世界矩阵
    skin = js['skins'][0]
    ibm = acc_fast(js, binc, skin['inverseBindMatrices']).reshape(-1, 4, 4)
    ibm_t = np.transpose(ibm, (0, 2, 1))
    devs = []
    for k, ni in enumerate(skin['joints']):
        w = sk.world(ni)
        try:
            m = w @ ibm_t[k]
            devs.append(float(np.abs(m - np.eye(4)).max()))
        except Exception:
            pass
    r['ibmdev'] = round(float(np.median(devs)), 5) if devs else -1
    r['ibmmax'] = round(float(np.max(devs)), 4) if devs else -1
    r['skinjoints_eq_skel'] = int(len(skin['joints']) == nj)
    return r


def main(d, out):
    rows = []
    for p in sorted(glob.glob(os.path.join(d, '*.glb'))):
        if p.endswith('_Anim.glb'):
            continue
        try:
            rows.append(check(p))
        except Exception as e:
            print('ERR', os.path.basename(p), str(e)[:70], flush=True)
    keys = ['name', 'skins', 'nodes', 'joints', 'meshnodes', 'jmax', 'oob', 'wbad',
            'verts', 'dupname', 'ibmdev', 'ibmmax', 'skinjoints_eq_skel']
    with open(out, 'w') as f:
        f.write('\t'.join(keys) + '\n')
        for r in rows:
            f.write('\t'.join(str(r.get(k, '')) for k in keys) + '\n')
    n = len(rows)
    print('meshes=%d' % n)
    print('JOINTS_0 越界(oob=1): %d' % sum(1 for r in rows if r['oob'] == 1))
    print('权重和偏离>0.02 的网格: %d (顶点合计 %d)' % (sum(1 for r in rows if r['wbad'] > 0),
                                                sum(r['wbad'] for r in rows)))
    print('IBM 中位偏差>0.001: %d' % sum(1 for r in rows if r['ibmdev'] > 0.001))
    print('skin.joints != 骨架 joints: %d' % sum(1 for r in rows if not r['skinjoints_eq_skel']))
    print('多 skin: %d, 非骨骼重名节点: %d' % (sum(1 for r in rows if r['skins'] > 1),
                                         sum(1 for r in rows if r['dupname'] > 0)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
