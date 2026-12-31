# AMD CPU 测试结果

[English](../validation.md) | **简体中文**

[项目首页](../../README.zh-CN.md) · [架构对照](architecture.md) · [复现命令](setup.md) · [完整数值摘要](../../validation/ryzen-ai-max-395.json)

在五景 Sentinel-2 影像上，FAISS 和 GeoNeMo 的 HTTP MCP 返回了与官方教程相同的前 14 张切片，顺序也一致。另一项测试用两种方式运行整景船舶检测，两次都得到 304 个候选。

**测试环境**　2026 年 12 月 30 日，Ryzen AI Max+ 395，128 GB 统一内存，Ubuntu 24.04.5 LTS，Python 3.12.3，上游 [GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/)。在独立目录重建了 Python 环境和数据库。源码、软件包、权重及影像来自已校验的本机缓存。

## 港区相似切片检索

按[NVIDIA 官方港区相似切片教程](https://nvidia.github.io/GeoNeMo/get-started/similar-chips.html)选取洛杉矶与长滩港附近的 Sentinel-2 L2A 影像，瓦片号为 `T11SLT`。查询点位于北纬 33.673°、西经 118.129°，落在 10 月 4 日的 `r7296 c9472` 切片。

排除查询图后，首位是 10 月 14 日的 `r7040 c9472`，得分约为 −0.0355845。按负平方 L2 距离排序，越接近零越相似。

| 日期 | 切片 | 前 14 条中的命中 |
|---|---:|---:|
| 2026-10-04 | 182 | 3 |
| 2026-10-09 | 182 | 0 |
| 2026-10-14 | 182 | 2 |
| 2026-10-19 | 182 | 4 |
| 2026-10-24 | 182 | 5 |
| **合计** | **910** | **14** |

| 步骤 | 检查方法 | 结果 |
|---|---|---|
| 影像 | 逐个验证 90 个 SAFE 文件的 SHA-256 | 3,007,251,776 字节 |
| 重采样 | Rasterio 1.5.2、GDAL 3.12.2。逐景比较 NumPy 与 GDAL 处理的六个 20 米波段 | 共 30 次比较，最大绝对差为 0 |
| 编码 | PyTorch 2.14.1+cpu、Clay v1.5、FP32、8 线程，每批 8 张。用 16 张切片比较单张与批量编码 | 最大差为 0。完整编码耗时 187.204 秒，含程序开销共 196.358 秒 |
| 向量 | 检查 910 条 1,024 维向量的 L2 范数，与原有五份 NPY 文件比对 | 五份文件的 SHA-256 全部吻合，最大范数偏差约 1.44 × 10⁻⁷ |
| 本地检索 | PyArrow 26.0.0 写入 15 个分片，用 NumPy float64 复算 FAISS 1.16.1 的全部距离 | 最大绝对差约 2.54 × 10⁻⁷。第 14 和第 15 名距离相差约 0.004485 |
| 接口检索 | Milvus FLAT 数据集 `s2-sample-amd`。对照官方脚本、FAISS 和 HTTP MCP | 共 910 条记录。前 14 名次序相同，离线与在线最大分数差约 3.82 × 10⁻⁹ |
| GKB 和目录 | 核对 15 个检索引用和 2 个合成记录引用，再测试重复写入、只读权限及无匹配查询 | 写入能去重，只读 MCP 拒绝写入。无匹配时返回空列表 |

云量查询使用上游的合成目录记录，验证的是检索条件和权限。真实影像的筛选结果见[扩展项目的水体实验](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/validation.md)。

## Maritime 船舶检测

Catalog 登记了六景完整产品，其中一景 Sentinel-1 包含 14 个文件，五景 Sentinel-2 各包含 95 个文件。下表只统计实际运行的 `s2-20261024`。

### Sentinel-2 整景

原图为 10,980 × 10,980 像素，共处理 576 个 512 × 512 切块。预处理另用三份上游样例对照，分别生成 4、1、1 个裁片，像素与元数据均一致。

| 运行方式 | 合并前候选 | 合并后候选 | worker 耗时 | 单进程峰值 RSS |
|---|---:|---:|---:|---:|
| 本地离线 | 376 | 304 | 360.970 秒 | 7.36 GiB |
| MCP 提交，REST 交叉读取 | 376 | 304 | 367.082 秒 | 7.41 GiB |

两次独立推理的候选内容、顺序和来源一致。MCP 使用相同请求键提交两次，返回同一任务号。每页最多 200 条，读完两页后与 REST 及作业记录逐条核对，未发现重复 ID。304 是合并后的模型候选数，尚无人工标注可计算检测精度。

### Sentinel-1 切块

对 `s1-20261020` 的 GRD 数据标定并归一化，从第 7,680 行、第 12,288 列开始取一个 2,048 × 2,048 的双极化切块。CPU 以 FP32 加载 1,016 个状态项，模型的五个输出张量均为有限值。另一次[两项目联测](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/validation.md)覆盖了 S1 整景合并、定位和网页叠图。

## 平台回归

| 检查 | 结果 |
|---|---|
| `bash scripts/check.sh basic` | 8 项通过，覆盖源码、配置和脚本 |
| `bash scripts/check.sh cpu` | 6 项通过，覆盖 GDAL 插值、缺测边界、归一化及排除自身 |
| `bash scripts/check.sh services` | 11 项通过，覆盖注册、接口、权限、路径和子进程环境 |
| `bash scripts/check.sh maritime` | 4 项通过，覆盖产品绑定、重复提交、版本和身份 |
| Console 和服务 | 原版 Console 构建成功。启用时有 10 个服务单元，停用后其余 9 个仍可运行 |
| 启停 | 重新初始化、启用和禁用 Maritime、停机重启、读取已完成任务均通过 |
| `/v1/health/ready` | HTTP 200，`ready=true`，12 个必需探针均就绪。聚合状态 `degraded` 来自可选的 Phoenix。启用 Maritime 后另有 4 个探针就绪 |

四组回归共 29 项。`bash scripts/check.sh s1-tile` 另用真实雷达切块检查推理。耗时取自本机单次运行，船舶任务计时来自执行进程的 `elapsed_seconds`，不含下载和排队。测试期间有其他进程共享 CPU 和内存。

## 导出自己的结果

按[复现步骤](setup.md)运行后，[`scripts/collect_validation.py`](../../scripts/collect_validation.py) 会核对编码程序、五景 NPY、服务状态和各项对照结果，导出汇总数据。

```bash
python3 -B scripts/collect_validation.py > local/geo/artifacts/base-summary.json
# 完成 S1 单块、S2 像素和两次 S2 整景推理后执行
python3 -B scripts/collect_validation.py --maritime > local/geo/artifacts/full-summary.json
```

对照[JSON 记录](../../validation/ryzen-ai-max-395.json)时，先看查询切片、观测日期、向量数和前 14 名顺序，再看数值误差。CPU、库版本和线程数会影响浮点末位，缓存命中情况也会影响计时。
