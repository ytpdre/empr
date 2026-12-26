#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线对比：mesh bind 骨架 vs 动画轨道，量化“骨骼与动作不契合”。
测试多种姿态合成假设，用父子骨长稳定性 + bind 偏差挑最优。
"""
import json, struct, sys, os
import numpy as np

def load_glb(path):
    d = open(path, 'rb').read()
    magic, ver, total = struct.unpack_from('<III', d, 0)
    assert magic == 0x46546C67, 'not glb'
    off = 12
    js = None; binc = None
    while off < total:
        clen, ctype = struct.unpack_from('<II', d, off)
        body = d[off+8:off+8+clen]
        if ctype == 0x4E4F534A: js = json.loads(body.decode('utf-8'))
        elif ctype == 0x004E4942: binc = body
        off += 8 + clen
    return js, binc

CT = {5120:('b',1),5121:('B',1),5122:('h',2),5123:('H',2),5125:('I',4),5126:('f',4)}
NC = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}

def acc_read(js, binc, idx):
    a = js['accessors'][idx]
    n = a['count']; comps = NC[a['type']]
    fmt, sz = CT[a['componentType']]
    bv = js['bufferViews'][a['bufferView']]
    base = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
    stride = bv.get('byteStride') or comps*sz
    out = np.zeros((n, comps), dtype=np.float32)
    for i in range(n):
        o = base + i*stride
        out[i] = struct.unpack_from('<%d%s' % (comps, fmt), binc, o)
    return out

def qmul(a, b):
    ax,ay,az,aw = a; bx,by,bz,bw = b
    return np.array([aw*bx+ax*bw+ay*bz-az*by,
                     aw*by-ax*bz+ay*bw+az*bx,
                     aw*bz+ax*by-ay*bx+az*bw,
                     aw*bw-ax*bx-ay*by-az*bz], dtype=np.float64)

def qnorm(q):
    l = np.linalg.norm(q)
    return q/l if l > 1e-9 else np.array([0,0,0,1.0])

def qmat(q):
    x,y,z,w = qnorm(q)
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]], dtype=np.float64)

def trs(t, r, s):
    M = np.eye(4)
    M[:3,:3] = qmat(r) * s[None,:]
    M[:3,3] = t
    return M

class Skel:
    def __init__(self, js, binc):
        self.js = js
        self.names = []
        self.parent = []
        self.local = []
        nodes = js['nodes']
        # skin joints 顺序
        skin = (js.get('skins') or [None])[0]
        self.joints = skin['joints'] if skin else []
        self.name2node = {}
        for i, nd in enumerate(nodes):
            nm = nd.get('name', 'node%d' % i)
            self.name2node.setdefault(nm, i)
        idx2joint = {}
        for j, ni in enumerate(self.joints): idx2joint[ni] = j
        # 节点树父子
        self.node_parent = [-1]*len(nodes)
        for i, nd in enumerate(nodes):
            for c in nd.get('children', []):
                self.node_parent[c] = i
        self.nodes = nodes

    def chain(self, ni):
        p = []
        while ni >= 0:
            p.append(ni); ni = self.node_parent[ni]
        return list(reversed(p))

    def world(self, ni, ov=None):
        """ov: node_idx -> (t,r,s) 覆盖"""
        M = np.eye(4)
        for k in self.chain(ni):
            nd = self.nodes[k]
            if ov and k in ov:
                t, r, s = ov[k]
            elif 'matrix' in nd:
                M = M @ np.array(nd['matrix'], dtype=np.float64).reshape(4,4).T
                continue
            else:
                t = np.array(nd.get('translation', [0,0,0]), dtype=np.float64)
                r = np.array(nd.get('rotation', [0,0,0,1]), dtype=np.float64)
                s = np.array(nd.get('scale', [1,1,1]), dtype=np.float64)
            M = M @ trs(t, r, s)
        return M

    def local_of(self, ni):
        nd = self.nodes[ni]
        return (np.array(nd.get('translation', [0,0,0]), dtype=np.float64),
                np.array(nd.get('rotation', [0,0,0,1]), dtype=np.float64),
                np.array(nd.get('scale', [1,1,1]), dtype=np.float64))

def bind_stats(sk):
    """bind 骨架父子世界距离"""
    dist = {}
    for j, ni in enumerate(sk.joints):
        p = sk.node_parent[ni]
        if p >= 0:
            pa = sk.world(ni)[:3,3]; pb = sk.world(p)[:3,3]
            dist[j] = (np.linalg.norm(pa-pb), p, ni)
    return dist

def load_tracks(anim_path):
    js, binc = load_glb(anim_path)
    nodes = js['nodes']
    name2node = {}
    for i, nd in enumerate(nodes):
        name2node.setdefault(nd.get('name', 'node%d' % i), i)
    anim = js['animations'][0]
    tracks = {}   # name -> {'rot':(times, quats), 'tran':(...), 'scale':(...)}
    for ch in anim['channels']:
        s = anim['samplers'][ch['sampler']]
        tgt = ch['target']
        ni = tgt['node']; path = tgt['path']
        nm = nodes[ni].get('name', 'node%d' % ni)
        t = acc_read(js, binc, s['input']).reshape(-1)
        v = acc_read(js, binc, s['output'])
        d = tracks.setdefault(nm, {})
        d[path] = (t, v)
    # 节点父关系（动画文件内）
    npar = [-1]*len(nodes)
    for i, nd in enumerate(nodes):
        for c in nd.get('children', []): npar[c] = i
    return js, tracks, name2node, npar, anim

def sample(track, tq):
    t, v = track
    if tq <= t[0]: return v[0]
    if tq >= t[-1]: return v[-1]
    i = int(np.searchsorted(t, tq) - 1)
    i = max(0, min(i, len(t)-2))
    a = (tq - t[i]) / max(1e-9, (t[i+1]-t[i]))
    return v[i]*(1-a) + v[i+1]*a

def eval_hyp(sk, tracks, name2node, hyp, frames, qflip=None):
    """返回 (中位骨长相对误差, 最大误差, 平均关节世界位移)"""
    bind = bind_stats(sk)
    errs = []; disps = []
    for tq in frames:
        ov = {}
        for nm, d in tracks.items():
            ni = sk.name2node.get(nm)
            if ni is None: continue
            bt, br, bs = sk.local_of(ni)
            t_, r_, s_ = bt.copy(), br.copy(), bs.copy()
            if 'translation' in d: t_ = sample(d['translation'], tq).astype(np.float64)
            if 'scale' in d: s_ = sample(d['scale'], tq).astype(np.float64)
            if 'rotation' in d:
                q = sample(d['rotation'], tq).astype(np.float64)
                if qflip: q = qflip(q)
                r_ = q
            r_, t_ = hyp(sk, ni, r_, t_, br, bt)
            ov[ni] = (t_, qnorm(r_), s_)
        for j, (d0, p, ni) in bind.items():
            if ni not in ov and p not in ov: continue
            pa = sk.world(ni, ov)[:3,3]; pb = sk.world(p, ov)[:3,3]
            d1 = np.linalg.norm(pa-pb)
            if d0 > 1e-4:
                errs.append(abs(d1-d0)/d0)
            disps.append(np.linalg.norm(sk.world(ni, ov)[:3,3] - sk.world(ni)[:3,3]))
    errs = np.array(errs) if errs else np.zeros(1)
    return float(np.median(errs)), float(errs.max()), float(np.mean(disps))

# 假设集合
def h_local(sk, ni, r, t, br, bt): return r, t
def h_bind_mul(sk, ni, r, t, br, bt): return qnorm(qmul(br, r)), t
def h_mul_bind(sk, ni, r, t, br, bt): return qnorm(qmul(r, br)), t
def h_conj_bind(sk, ni, r, t, br, bt):
    inv = br*np.array([-1,-1,-1,1.0])
    return qnorm(qmul(qmul(br, r), inv)), t
def h_world_to_local(sk, ni, r, t, br, bt):
    p = sk.node_parent[ni]
    if p < 0: return r, t
    pw = qnorm(sk.world(p).astype(np.float64)[:3,:3])  # not quaternion; fallback
    return r, t

HYPS = {'local(直替)': h_local, 'bind*key': h_bind_mul, 'key*bind': h_mul_bind,
        'bind*key*bind^-1': h_conj_bind}
FLIPS = {'无': None,
         '共轭xy(-x,-y,z)': lambda q: np.array([-q[0],-q[1],q[2],q[3]]),
         '共轭xz(x,-y,-z)': lambda q: np.array([q[0],-q[1],-q[2],q[3]]),
         '逆(-x,-y,-z)': lambda q: np.array([-q[0],-q[1],-q[2],q[3]]),
         'wxyz重排': lambda q: np.array([q[1],q[2],q[3],q[0]])}

def main(mesh_path, anim_path):
    js, binc = load_glb(mesh_path)
    sk = Skel(js, binc)
    print('== mesh', os.path.basename(mesh_path), 'nodes', len(js['nodes']), 'joints', len(sk.joints))
    dup = len(sk.name2node) != len(js['nodes'])
    print('   重名节点:', 'YES' if dup else 'no', '唯一名', len(sk.name2node))
    ajs, tracks, name2node, npar, anim = load_tracks(anim_path)
    print('== anim', os.path.basename(anim_path), 'channels', len(anim['channels']), 'track nodes', len(tracks))
    matched = [n for n in tracks if n in sk.name2node]
    print('   轨道名命中骨架: %d/%d' % (len(matched), len(tracks)))
    missing = [n for n in tracks if n not in sk.name2node][:5]
    if missing: print('   未命中示例:', missing)
    # 骨架侧有但动画缺失的关节
    jn = [sk.nodes[ni].get('name') for ni in sk.joints]
    no_rot = [n for n in jn if n not in tracks or 'rotation' not in tracks.get(n, {})]
    no_tr = [n for n in jn if n not in tracks or 'translation' not in tracks.get(n, {})]
    print('   关节无旋转轨道 %d/%d, 无平移轨道 %d/%d' % (len(no_rot), len(jn), len(no_tr), len(jn)))
    # 时间轴
    tl = [tracks[n]['rotation'][0] for n in tracks if 'rotation' in tracks[n]]
    if tl:
        t0 = min(float(t[0]) for t in tl); t1 = max(float(t[-1]) for t in tl)
        print('   时间范围 %.4f..%.4f  时长 %.4f  唯一时间点数(max) %d' % (t0, t1, t1-t0, max(len(t) for t in tl)))
    frames = np.linspace(t0, t1, 9)
    rows = []
    for hn, h in HYPS.items():
        for fn, f in FLIPS.items():
            med, mx, disp = eval_hyp(sk, tracks, name2node, h, frames, f)
            rows.append((med, mx, disp, hn, fn))
    rows.sort()
    print('   骨长相对误差(中位/最大) 与平均关节位移 —— 越小越好')
    for med, mx, disp, hn, fn in rows[:8]:
        print('   %-18s %-16s med=%.4f max=%.4f disp=%.3f' % (hn, fn, med, mx, disp))
    return rows

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])