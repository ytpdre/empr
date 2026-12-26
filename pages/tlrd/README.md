# TLRD · UE5EA 七模型 v6 页面（纯叠加）

本目录为新增叠加内容，**不含任何删除或覆盖动作**，既有 `README.md` / `index.html` / `manifest.json` / `packs.json` / `atomgit.json` / `empr-bridge.user.js` / `docs/research` 全部保持原样。

## 内容

| 文件 | 说明 |
| --- | --- |
| `index.html` | 七模型查看器（three.js r160，清单驱动，单文件直取 GLB） |
| `tlrd.json` | 7 个 GLB 的清单：字节数、SHA256、5 个下载源（AtomGit / fxxk / jsdelivr / gh-proxy / GitHub） |
| `tlrd-bridge.user.js` | 油猴跨域桥：提供 `GM_xmlhttpRequest` Range 取流，页面检测到即分段并发直取 |
| `preview/` | 14 张正反预览（来自 v6 预览包） |
| `SHA256SUMS.txt` / `slot-mapping.csv` | v6 原始校验与槽位映射 |

## 上线位置

- GitHub Pages：`https://ytpdre.github.io/empr/docs/tlrd/`
  - 复用既有 `pages.yml` 里的 `cp -r docs _site/` 规则自动带上，**无需改动任何既有 workflow**
  - 同一规则保证线上产物始终是「既有全部文件 + tlrd」，不会删除已有页面
- AtomGit 镜像：`https://atomgit.com/aztcd/motion/tree/main/pages/tlrd`

## GLB 来源（release 直读，不入 git）

tag：`ue5ea-models-all7-textured-v6-20261222`

- `https://atomgit.com/aztcd/motion/releases/download/ue5ea-models-all7-textured-v6-20261222/<NAME>.glb`
- `https://github.fxxk.dedyn.io/https://github.com/ytpdre/usmap-dump/releases/download/ue5ea-models-all7-textured-v6-20261222/<NAME>.glb`
- `https://gh.jsdelivr.fyi/…`、`https://gh-proxy.com/…`（同上拼接）
- `https://github.com/ytpdre/usmap-dump/releases/download/ue5ea-models-all7-textured-v6-20261222/<NAME>.glb`

7 个 GLB 全部内嵌贴图（无外部 uri），合计 78,518,940 B。

## 用法

1. 打开页面，左栏点模型即可直取渲染；`?m=HARUNA` 可指定首个加载项。
2. 想要最快速度：安装 `tlrd-bridge.user.js`（Tampermonkey / Violentmonkey），页面右下角会显示「桥已就绪」，此后走 4 MB × 4 并发分段取流。
3. 未装桥时按 AtomGit → 镜像 → 直链顺序回退，浏览器原生 fetch 能成功的源会直接用。