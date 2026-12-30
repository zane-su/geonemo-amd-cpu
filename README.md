# GeoNeMo AMD CPU

**在 AMD Ryzen AI Max+ 395 上，用 CPU 运行 NVIDIA GeoNeMo 的 Sentinel-2 相似切片检索和可选 Maritime 船舶检测。** 保留官方 Toolkit、GKB、REST、MCP 与参考 Console，让上层应用继续使用原有接口。

[架构与源码对照](docs/architecture.md) · [安装与复现](docs/setup.md) · [实测记录](docs/validation.md) · [验收 JSON](validation/ryzen-ai-max-395.json) · [English](README.en.md)

独立社区适配，基于 [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/)。验证平台为 Ubuntu 24.04 x86_64、Ryzen AI Max+ 395 和 128 GB 统一内存。本仓的地理计算与模型推理使用 CPU，运行时无需独立 NVIDIA GPU、ROCm 或本地大语言模型。

## 我们改了哪里

| 组件 | 保留的上游实现 | 本仓编写或改编的部分 |
|---|---|---|
| 影像处理 | Sentinel-2 SAFE 结构、元数据解析与官方样例范围 | 用 [Rasterio、GDAL、pyproj](geo/sentinel.py) 和 [NumPy](geo/kernels.py) 完成原来依赖 cuGeo、nvJPEG2000 的选定操作 |
| 特征编码 | Clay v1.5 模型、权重、上游 `ClayEncoder` 和波段约定 | [CPU FP32 批处理](geo/embed.py)、输入检查、结果缓存和向量校验 |
| 向量检索 | 官方 Embedding Retrieval、数据集导入和 Milvus 服务 | [PyArrow 产表与 FAISS 离线精确检索](geo/table.py) 承接样例中的 cuVS 路径。[在线查询](geo/publish.py) 使用 Milvus CPU FLAT |
| 平台服务 | REST `/v1`、MCP、Skills、GKB、Catalog、数据库迁移与原版 Console | [用户级启动与隔离](geo/runtime.py)、[私有服务配置](geo/settings.py)、[接口验收](geo/verify.py) |
| Maritime 可选模块 | 上游任务控制器、输入输出模型、传感器预处理、结果存储与接口 | [本地任务执行](geo/maritime/jobs.py)，以及按上游代码改编的 [S1 CircleNet](geo/maritime/s1.py) 和 [S2 AllenAI](geo/maritime/s2.py) CPU 推理 |

[完整对照表](docs/architecture.md) 按 NVIDIA 的五个架构层次列出上游源码、适配点和未覆盖能力。上游代码按固定提交单独取得，保留其工作树。此仓不包含上游源码镜像、模型权重、原始影像、数据库或访问凭据。

## 从哪里开始

仅检查发布内容时，无需联网或安装依赖。

```bash
bash scripts/check.sh basic
```

运行五景离线检索需要下载依赖、约 3.01 GB 的选定影像文件和约 5.16 GB 的 Clay 权重。使用普通用户在仓库根目录执行。

```bash
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --full
```

查看 `local/geo/artifacts/offline.json`。如需通过官方接口检索，继续执行以下命令。在线模式需要 systemd 用户会话和 bubblewrap。

```bash
python3 -B geoctl.py doctor
bash scripts/bootstrap.sh services
bash scripts/check.sh services
# 如需原版网页，在 init 前额外执行 bash scripts/bootstrap.sh console
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
```

本机 REST 为 `http://127.0.0.1:18102/v1`，只读 MCP 为 `http://127.0.0.1:18202/mcp`，可选的 Console 为 `http://127.0.0.1:13101/`。停止服务使用 `python3 -B geoctl.py stop`。开发配置关闭了 REST 认证，请勿直接对局域网或公网开放。参见[安全边界](SECURITY.md)。

Maritime 模型和完整 SAFE 产品按需获取。执行步骤、磁盘预算、缓存重放与故障排查见[复现指南](docs/setup.md)。

## 已验证的结果

| 检查项 | Ryzen AI Max+ 395 实测 |
|---|---|
| 五景 Sentinel-2 L2A | 910 张切片，1,024 维归一化向量，15 个 Parquet 分片 |
| Clay CPU FP32 | 8 线程、批量 8，编码用时 187.204 秒 |
| 相似切片查询 | 上游示例、离线 FAISS 与 HTTP MCP 的前 14 条完全同序，最大分数差约 3.82 × 10⁻⁹ |
| 可选 Maritime S2 | 一景 10,980 × 10,980 影像，两次独立推理均得到 304 个候选。REST、MCP 与本机结果一致 |
| 可选 Maritime S1 | 真实 GRD 经标定后，对一个 2,048 × 2,048 双极化切块完成 CPU 前向验证 |

**适用范围**　当前锁定官方五景检索输入和六个 Maritime 产品。上游配置生成器仅在少于 1,024 行时选择本仓验证的 CPU FLAT 路径。离线检索和在线服务的结果一致性不代表 GPU 数值等价或检测精度。接口就绪时，可选 Phoenix 未部署会使聚合健康状态显示 `degraded`。验证使用已缓存的公开输入，详情见[实测记录](docs/validation.md)。

## 仓库结构

| 路径 | 职责 |
|---|---|
| [`geo/`](geo/) | 栅格、Clay、PyArrow、FAISS、服务配置、进程管理和验收 |
| [`geo/maritime/`](geo/maritime/) | 可选的 S1 / S2 CPU 作业适配和接口校验 |
| [`geo/locks/`](geo/locks/) 与 [`geo/maritime/locks/`](geo/maritime/locks/) | 源码、公开输入、依赖与校验信息 |
| [`scripts/`](scripts/) | 分阶段安装、产表、自检与验收摘要导出 |
| [`geoctl.py`](geoctl.py) 与 [`maritimectl.py`](maritimectl.py) | 基础服务与检测适配的独立管理入口 |
| [`tests/`](tests/) · [`validation/`](validation/) | 回归测试和经筛选的本机验证数据 |

本项目聚焦平台适配。新增遥感模型 Pack、质量筛选、Pi 与 Qwen 接入、定制任务中心和多源分析应用由独立扩展项目承接。它们不是运行本仓示例的前置条件。

## 许可和贡献

原创代码采用 [MIT](LICENSE)。两份 NVIDIA 改编文件保留 [Apache-2.0](LICENSES/Apache-2.0.txt) 和原版权声明。详见 [NOTICE](NOTICE)、[第三方来源](THIRD_PARTY.md) 和[贡献说明](CONTRIBUTING.md)。本项目由社区独立维护，与 NVIDIA 或 AMD 无官方隶属关系。
