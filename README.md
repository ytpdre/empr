# empr — Emilia's PLAYROOM 资产浏览器（修复版）

本仓库是 `ytpdre/usmap-dump` 的**修复版新站**，不覆盖、不改动旧仓库。旧站的 GLB 容器、`manifest.json`、快源链路全部沿用，本次只修两件事：

1. **角色畸变**：模型被拉成长条、顶点飞散。
2. **动画无效**：播放后骨架瞬移、动作缺失或模型整个散开。

线上地址：https://ytpdre.github.io/empr/

## 症状与根因

症状不用多描述，肉眼可见：静态 bind 姿态下模型是完整人形，一旦 `AnimationMixer.play()`，顶点按 LBS 被甩到远处，包围盒从 `77×154×179` 涨到 `320×341×456`。

根因不在 GLB 导出、不在贴图、不在快源，而在 **PSK 与 PSA 的局部空间定义不一致**：

- `tools/gltf/psk2gltf.py` 写入的是 **bind 姿态**下每个骨骼节点的局部 TRS（`Tb / Rb`）。
- `tools/gltf/psa2gltf.py` 把 PSA 的 ANIMKEYS **原样**写成动画通道，未做任何对齐。PSA 每条轨道的数值是**该骨骼在动画首帧的绝对局部值**，其静态基准（rest 基准）与 PSK 的 bind 局部 TRS 并不相同。

实测样本 `5day-SEI_EMI-TIGHTS-BL-m-003_mesh.glb`（96 骨骼 / 20 primitives / 2,963,860 wedge 顶点）+ `anim.glb`（192 通道 / 433 帧）：

| 指标 | 数值 |
| --- | --- |
| 骨骼数 | 96 |
| 动画通道 | 192（96 rotation + 96 translation） |
| 帧数 | 433 |
| 首帧与 bind 旋转偏差 >30° 的骨骼 | 23 条 |
| 需重基的骨骼 | 24 条 |
| 最大平移偏差 | 291.52 单位 |

典型错位骨骼：

| 骨骼 | 旋转偏差 | 平移偏差 |
| --- | --- | --- |
| `Bone02_(3)_1` | 156.7° | 268.92 |
| `Bone01_(1)` | 156.3° | 282.50 |
| `Bone02_(2)_1` | 155.4° | 291.52 |

bind 姿态本身是对的：`W @ IBM ≈ I`，所以问题只出在动画通道的基准上。

## 修法

把动画通道当作**相对首帧的增量**，叠加到网格的 bind 局部 TRS 上：

```
T(t) = Tb + (Tt - T0)
R(t) = Rb * (R0^-1 * Rt)
```

- `Tb / Rb`：bind 姿态下该骨骼节点的局部平移/旋转（由 PSK 决定）。
- `T0 / R0`：动画第 0 帧该骨骼的局部平移/旋转（PSA 自己的基准）。
- `Tt / Rt`：动画第 t 帧的原始值。

平移与旋转**必须同时重基**。只改平移、只改旋转、或只替换偏差超阈值的骨骼，实测都仍然飞散。

修复后 Python LBS 计算包围盒（单位与 GLB 一致）：

| 帧 | 包围盒 |
| --- | --- |
| 0 | 77×154×179（= bind） |
| 60 | 90×181×148 |
| 120 | 74×158×206 |
| 240 | 92×190×156 |
| 360 | 107×141×204 |
| 432 | 77×154×179（= bind） |

96 个关节中 92 个位移 > 2 单位，最大单关节位移 242.9，说明动作本身被完整保留，不是把动画压平。

## 仓库结构

```
index.html                  浏览器（前端修复：budget 内重基动画通道）
manifest.json               模型/动画清单（沿用旧站线上版本，127 meshes / 135 anims）
packs.json                  快源索引（指向 usmap-dump 的 Release 资产，不复制大文件）
tools/animfix.py            离线修复工具：任意 mesh+anim GLB → 修好的 animation GLB
.github/workflows/pages.yml GitHub Pages 部署
```

### 前端修复

`index.html` 在加载 GLB 后、播放动画前做三件事：

1. `emprCaptureBind(model)`：遍历骨架，记下每个骨骼节点的名字与 bind 局部 `position / quaternion`。
2. `emprAlignClip(clip, bind)`：按上面的公式改写 `position` 与 `quaternion` 轨道。
3. 再交给 `AnimationMixer.play()`，状态栏提示已按绑定姿态重对齐的轨道数。

快源逻辑与旧站一致：`packs.json` 给出容器 URL 与每个文件的 `off/len`，按 Range 请求 `gh-proxy.com` → `github.fxxk.dedyn.io` → `gh.jsdelivr.fyi`，校验 206、字节数与 glTF 魔数，全源失败回落 Pages 直连。Three.js 走 unpkg。

### 离线修复工具

```bash
python tools/animfix.py --mesh char.glb --anim anim.glb --out anim_fixed.glb
python tools/animfix.py --mesh char.glb --anim anim.glb --report
```

输出的是**仅含动画**的 GLB（generator 标记 `empr-animfix`），用于替换原动画文件，不改动网格本体。

## 与旧仓库的关系

- 旧站 `ytpdre/usmap-dump` 保持原样可用，本仓库不覆盖它。
- 大文件没有搬家：`packs.json` 仍指向旧仓库 Release 的 `usmap-glb.bin`，避免重复存储与二次上传。
- 本仓库只承载前端修复、离线工具与文档。
