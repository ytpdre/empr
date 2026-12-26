#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯 Python 软件渲染：把 bind / raw(直替) / empr(重基) 三种姿态下的
蒙皮顶点与骨架线画成 PNG 网格图，用于肉眼判断“动作是否与模型脱离”。
不依赖浏览器与 GPU。
"""
import sys, os, math
import numpy as np
from PIL import Image, ImageDraw
import glbana as G
import lbscheck as L

# ---- 状态覆盖 ----
def build_ov(sk, tracks, tq, mode):
    ov = {}
    if mode == 'bind':
        return ov
    for nm, d in tracks.items():
        ni = sk.name2node.get(nm)
        if ni is None:
            continue
        bt, br, bs = sk.local_of(ni)
        t_ = bt.copy(); s_ = bs.copy(); r_ = br.copy()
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
            t_ = (bt + (t_ - t0)) if (par < 0 or par not in sk.joints) else bt.copy()
            r0i = G.qnorm(r0) * np.array([-1, -1, -1, 1.0])
            r_ = G.qnorm(G.qmul(br, G.qmul(r0i, G.qnorm(r_))))
        ov[ni] = (t_, G.qnorm(r_), s_)
    return ov


def world_joints(sk, ov):
    return np.array([sk.world(ni, ov)[:3, 3] for ni in sk.joints], dtype=np.float64)


def skinned_pts(prims, M, maxpts=20000):
    P, J, W = prims
    out = L.lbs(P, J, W, M)
    if out.shape[0] > maxpts:
        sel = np.random.RandomState(0).choice(out.shape[0], maxpts, replace=False)
        out = out[sel]
    return out


class View:
    def __init__(self, bbox, W, H, pad=0.10):
        self.W, self.H = W, H
        mn, mx = bbox[0], bbox[1]
        self.cx = (mn + mx) / 2.0
        self.sc = (1.0 - pad) * min(W / max(mx[0] - mn[0], 1e-6),
                                     H / max(mx[2] - mn[2], 1e-6))

    def __call__(self, p):
        u = self.W / 2.0 + (p[0] - self.cx[0]) * self.sc
        v = self.H / 2.0 - (p[2] - self.cx[2]) * self.sc
        return u, v


def draw_cell(img, drw, pts, J, sk, view, label, col_pt, col_bone):
    xy = np.array([view(p) for p in pts])
    for x, y in xy:
        if -50 < x < img.width + 50 and -50 < y < img.height + 50:
            drw.point((x, y), fill=col_pt)
    # 骨架线
    ji = {ni: i for i, ni in enumerate(sk.joints)}
    for ni in sk.joints:
        p = sk.node_parent[ni]
        if p in ji:
            a = view(J[ji[ni]]); b = view(J[ji[p]])
            drw.line([a, b], fill=col_bone, width=2)
    for j in J:
        x, y = view(j)
        if -50 < x < img.width + 50 and -50 < y < img.height + 50:
            drw.ellipse([x - 2, y - 2, x + 2, y + 2], fill=col_bone)
    drw.text((6, 6), label, fill=(255, 255, 255))


def main(mesh_path, anim_path, out_png, frames=(0.02, 0.25, 0.5, 0.75)):
    js, binc = G.load_glb(mesh_path)
    sk = G.Skel(js, binc)
    skin = js['skins'][0]
    ibm = G.acc_read(js, binc, skin['inverseBindMatrices']).astype(np.float64).reshape(-1, 4, 4)
    ibm = np.transpose(ibm, (0, 2, 1))
    prims_all = L.collect_lbs(js, binc)
    combined = (np.concatenate([p[1] for p in prims_all]),
                np.concatenate([p[2] for p in prims_all]),
                np.concatenate([np.array(p[3], dtype=np.float64) for p in prims_all]))

    ajs, tracks, n2ni, npar, anim = G.load_tracks(anim_path)
    # 重建被塌缩的时间轴（PSA->glTF 常见：input 全为 1.0）
    FPS = 30.0
    for nm, d in tracks.items():
        for prop in ('rotation', 'translation', 'scale'):
            if prop not in d: continue
            t, v = d[prop]
            mono = len(t) > 1 and t[-1] > 1e-4 and np.all(np.diff(t) > 0)
            if not mono:
                d[prop] = (np.arange(len(t), dtype=np.float32) / FPS, v)
    tl = [tracks[n]['rotation'][0] for n in tracks if 'rotation' in tracks[n]]
    dur = float(max(t[-1] for t in tl))

    bindM = L.skin_mats(sk, None, ibm)
    bindP = skinned_pts(combined, bindM)
    bbox = (bindP.min(0), bindP.max(0))

    modes = ['bind', 'raw', 'empr']
    times = [0.0] + [dur * f for f in frames]
    cols = len(times)
    CW, CH = 340, 420
    img = Image.new('RGB', (CW * cols, CH * len(modes)), (18, 20, 24))
    drw = ImageDraw.Draw(img)
    view = View(bbox, CW, CH)

    stats = {}
    for r, mode in enumerate(modes):
        for c, tq in enumerate(times):
            sub_y = r * CH
            drw.rectangle([0, sub_y, img.width, sub_y + CH], outline=(40, 46, 54))
            ov = build_ov(sk, tracks, tq, mode)
            M = L.skin_mats(sk, ov, ibm)
            pts = skinned_pts(combined, M)
            J = world_joints(sk, ov)
            cell = Image.new('RGB', (CW, CH), (18, 20, 24))
            cdrw = ImageDraw.Draw(cell)
            draw_cell(cell, cdrw, pts, J, sk, view,
                      '%s t=%.2fs' % (mode, tq),
                      (120, 170, 255), (255, 210, 60))
            img.paste(cell, (c * CW, sub_y))
            bp = bindP
            st = {
                'size': np.round(pts.max(0) - pts.min(0), 1).tolist(),
                'inflate': float(np.prod(pts.max(0) - pts.min(0)) /
                                 max(np.prod(bp.max(0) - bp.min(0)), 1e-9)),
                'out_of_bindbox': float(np.mean(np.any(pts > bbox[1] + 0.5, 1) |
                                                np.any(pts < bbox[0] - 0.5, 1))),
            }
            stats['%s@%.2f' % (mode, tq)] = st

    img.save(out_png)
    print('save', out_png, 'dur=%.3f' % dur, 'verts=%d' % combined[0].shape[0])
    for k, v in stats.items():
        print('  %-14s size=%s inflate=%.2f out=%.3f' % (k, v['size'], v['inflate'], v['out_of_bindbox']))


if __name__ == '__main__':
    m, a, o = sys.argv[1], sys.argv[2], sys.argv[3]
    main(m, a, o)
