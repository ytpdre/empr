# empr 研究档案（docs/research）

本目录归档 2026-12-21 ~ 2026-12-26 期间围绕「UE5EA《Emilia's PLAYROOM》资产导出 → GLB → 浏览器查看」这条链路的研究产物，重点是 2026-12-26 轮次的**「模型与动作脱离（克苏鲁畸变）」根因定位与修复**。

## 一、先说明档案边界（重要）

关于「是否有以前全部思考过程的文字」，如实交代：

| 内容 | 是否在本仓库/可取回 |
| --- | --- |
| 我的内部推理过程（逐字的思考草稿） | **没有**。推理过程不落盘，不进入任何持久化存储，无法导出、无法重建 |
| 我对用户说的话、子 Agent 的回复 | 有，按会话存储，可按时间窗/关键词检索导出 |
| 我调用过的每个工具的参数与返回结果 | 有，同样在会话记录里，可按工具名/关键词检索 |
| 分析脚本、审计数据、渲染图、结论文档 | 有，就是本目录这批文件 |
| 当时整理过的思考记录 | 部分有，见 `ytpdre/usmap-dump` 的 `docs/emilia-playroom/THINKING-LOG.md`、`TECHNICAL-REPORT.md`、`FAILURE-ANALYSIS.md`、`STATUS-20261223.md` |

所以本目录交付的是「**结论 + 证据 + 代码 + 数据**」，不是逐字思考流。这是一个可复现的档案：任何人都能拿这些脚本对同一批 GLB 重跑，得到同样数字。

## 二、本目录内容

| 文件 | 说明 |
| --- | --- |
| `模型与动作脱离根因修复报告.md` | 主报告：根因、量化证据、修复公式、落地改动、遗留项 |
| `审计_修复前_raw.tsv` | 119 组网格+动画逐项量化（修复前）：关节数、轨道命中、帧数、骨长误差、体积膨胀、出框率 |
| `审计_修复后_rebase.tsv` | 同上，套用修复公式后 |
| `审计_网格蒙皮自洽性.tsv` | 118 个网格的蒙皮自洽性：JOINTS_0 越界、权重和、IBM 偏差、skin 一致性、重名节点 |
| `修复对照_ASHI-TWIN.png` | 三行对照（绑定 / 修复前 / 修复后）× 5 帧，最严重样本 |
| `修复对照_DAY3FAST.png` | 同上，另一角色 |
| `glbana.py` | GLB 解析基础库：accessor（含 byteStride）、骨架世界矩阵、四元数运算与采样 |
| `lbscheck.py` | 线性混合蒙皮（LBS）实现，用于按帧求变形后顶点与包围盒 |
| `audit.py` | 单对网格+动画的契合度审计（早期版本） |
| `audit_all.py` | 全量审计：时间轴重建、绑定重基、骨长/膨胀/出框统计 |
| `skin_audit.py` | 网格蒙皮自洽性批量检查 |
| `exp_tshift.py` | 三种平移重基策略（A 全量加法 / B 全绑定 / C 仅根骨）对比实验 |
| `render_diag.py` | 纯 Python + NumPy + Pillow 软件渲染，输出绑定/修复前/修复后三行网格与骨架线 |
| `gh_patch_timeline.py` | 给 `usmap-dump` 的 `tools/gltf/psa2gltf.py` 打时间轴补丁（通过 Contents API） |

## 三、核心结论（三行版）

1. 网格、蒙皮、骨架数据全部自洽（118/118），**不是模型坏、也不是 Blender/UE5 参数错**。
2. 缺陷在自研导出层：① 动画时间轴被 PSA 的常量 KeyTime 拖成全 1.0，时长恒 0；② 动画通道是绝对局部变换，播放时直接覆盖节点，未做首帧增量 + 绑定姿态重基 → 骨骼被拉长约 2 倍、体积膨胀 4~15 倍。
3. 修复公式：旋转全骨重基，平移仅根骨重基（其余只用绑定平移），时间轴按「帧序号 / AnimRate」重建。结果：119/119 骨长误差归零。

## 四、如何复现

```bash
# 1. 取数据（AtomGit 分片镜像，约 7.5MB/s，全量 1058.6MB）
#    base = https://atomgit.com/aztcd/motion/releases/download/empr/
#    packs.json 给出每个 GLB 的 off/len，按 Range 读取即可

# 2. 蒙皮自洽性
python3 skin_audit.py <glb目录> skin_audit.tsv

# 3. 修复前后全量对比
python3 audit_all.py <glb目录> audit.tsv      # empr 模式对应修复后策略

# 4. 出对照图
python3 render_diag.py <mesh.glb> <anim.glb> out.png
```

依赖：Python 3 + numpy + Pillow。不需要 Blender、不需要 dotnet、不需要 GPU。

## 五、相关仓库

| 仓库 | 角色 |
| --- | --- |
| `ytpdre/empr` | 浏览器查看器（含重基修复），GitHub Pages 线上 |
| `ytpdre/usmap-dump` | 导出与转换源码（`tools/gltf/psk2gltf.py`、`psa2gltf.py`）、Actions workflow、技术文档 |
| `aztcd/motion`（AtomGit） | 全量 GLB 分片镜像（tag `empr`，6 分片，1053497448B） |

## 六、遗留

- `psa2gltf.py` 的时间轴补丁已提交（commit `3e8baad1`），但需触发一次 `emilia-gltf-v4` 重导出，磁盘上的动画 GLB 才会带上正确时间轴；查看器侧已运行时修正。
- 导出侧仍未做 UE Z-up → glTF Y-up 转换，GLB 导入 Blender 会躺倒（不影响绑定契合度）。
