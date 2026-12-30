# 对照 NVIDIA GeoNeMo 的 AMD CPU 适配

[项目首页](../README.md) · [复现步骤](setup.md) · [验收结果](validation.md) · [来源与许可](../THIRD_PARTY.md)

**我们保留了 GeoNeMo 的工具和数据接口，自己实现了两条 CPU 执行路径。** 第一条从 Sentinel-2 L2A 影像生产切片向量，交回官方检索服务。第二条把 Maritime 的任务执行端接到本机 CPU，检测结果仍由官方控制器、存储和接口管理。两条路径可以分别使用。

基准版本是 NVIDIA GeoNeMo [`d7d7f93` 的架构定义](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md)。[在线架构页](https://nvidia.github.io/GeoNeMo/architecture/index.html) 会随主线变化。下文的“复用”指从固定上游版本直接加载或构建，“适配”指在接口处改换执行方式，“自研”指本项目自己编写的处理与集成代码。GDAL、PyTorch、FAISS 等底层库归各自的维护者。

## 1. 官方五个层次与本项目边界

| 官方层次 | 复用的上游部分 | AMD 适配与本仓边界 |
|---|---|---|
| Applications 应用 | [参考 Console](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/reference/application/console) 的原始 Next.js 页面及归属声明 | [本地构建脚本](../scripts/console.sh) 与启动配置，Console 可选。未包含自定义任务中心、独立监控栈和 Pi 页面 |
| Toolkit 工具平台 | [核心服务](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/core.md)、[Knowledge](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/knowledge.md)、[GKB](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/gkb.md)、[工具](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/tools.md)、[Skills](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/skills.md) 和 SDK | [配置与权限范围](../geo/settings.py)、[服务进程](../geo/runtime.py)、[数据发布](../geo/publish.py)、[在线回读](../geo/verify.py) 由本地实现。保留原业务逻辑和数据库迁移 |
| Packs 专业能力 | [Sentinel 的 SAFE 解析](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/safe.py)、[摄取管线内的 ClayEncoder](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/clay_embed.py)、[Maritime](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/README.md) 的注册、模型契约和后处理 | 在 Sentinel 摄取端换用 CPU 栅格、FP32 编码与离线精确检索。在 Maritime 更换任务执行端。独立 Clay 服务、Nemotron 及实验 Pack 均未部署 |
| Agent orchestration 智能体编排 | 官方定义为与 Toolkit 并列、具有独立 API 的[可选组件](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/orchestration.md) | 此仓无 Agent 依赖。Pi、Qwen、规划与交互属于另一个项目。保留标准 MCP 供客户端连接 |
| Contracts 接口契约 | [REST、MCP 工具目录和类型化客户端](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/contracts) 及 Maritime 的输入输出模型 | 按上游契约读写，设置独立 scope 和本地地址。没有另建一套地理 API，未承诺所有上游功能都可在 CPU 执行 |

服务运行环境跨越上表各层。下图中的实线按调用或数据传递方向绘制。FAISS 校验与在线服务使用同一批向量。

```mermaid
flowchart TB
  subgraph IO["复用上游接口"]
    Console["参考 Console（可选）"] --> API["Toolkit REST /v1"]
    MCP["MCP 工具与 Skills"] --> API
    Client["类型化客户端"] --> API
  end
  subgraph Search["本地 Sentinel-2 生产与校验"]
    SAFE["5 景 L2A 选定文件"] --> CPU["Rasterio / GDAL / pyproj / NumPy"]
    CPU --> Clay["上游 ClayEncoder · PyTorch CPU FP32"]
    Clay --> Table["PyArrow · Parquet 与 manifest"]
    Table --> Ref["FAISS + NumPy 离线校验"]
  end
  subgraph Know["上游 Knowledge 服务"]
    Table --> Import["官方注册与导入工具"]
    Import --> MV["Milvus · CPU FLAT"]
    API --> Retrieval["Embedding Retrieval"]
    Retrieval --> MV
    API --> GKB["GKB 文档和证据引用"]
    API --> Catalog["Catalog 与元数据"]
    GKB --> PG["PostgreSQL / PostGIS"]
    Catalog --> PG
  end
  subgraph Maritime["可选 Maritime CPU 执行"]
    API --> Control["上游船舶检测控制器"]
    Control --> Job["本地任务队列与 CPU 子进程"]
    Full["S1 / S2 完整 SAFE"] --> Job
    Job --> Det["CircleNet 或 AllenAI 检测器"]
    Det --> Result["上游结果契约与存储"]
    Result --> PG
  end
```

## 2. 到底替换了哪些 NVIDIA 路径

| 原路径及职责 | 这里的实现 | 适配范围 |
|---|---|---|
| [cuGeo Raster + nvJPEG2000](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/README.md) 读取 JPEG2000 并处理栅格 | [`geo/sentinel.py`](../geo/sentinel.py) 以 Rasterio 窗口读 JP2，调用 GDAL 作独立重采样参考。[`geo/kernels.py`](../geo/kernels.py) 实现辐射校正和带无效值的双线性插值 | 当前是固定 L2A 样例、10 m 和 20 m 波段的同网格处理。没有重写 cuGeo 的全部栅格算子 |
| cuGeo Proj 处理地理坐标 | pyproj 在 WGS84 与原始投影之间转换 AOI 和切片中心，沿用 Rasterio 的仿射变换 | 不含 L1B 正射校正、几何服务和通用多源配准 |
| CUDA 摄取、GPU Actor、混合精度 Clay | [`geo/embed.py`](../geo/embed.py) 在本地顺序执行，按批送入原 ClayEncoder。模型参数、DLPack 输入和结果均在 CPU | `device="cpu"`、`impl="pytorch"`、`precision="fp32"`。既没有用 HIP，也没有将独立的 [Clay Pack 服务](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/clay/part.py) 移植到 CPU |
| [CuPy 与 cuVS 的 brute-force / CAGRA](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/vectorstore/cuvs_store.py) 存储和检索切片 | [`geo/table.py`](../geo/table.py) 用 PyArrow 写向量、元数据与清单，FAISS `IndexFlatL2` 离线精确搜索，并用 NumPy float64 验证全部距离 | 固定快照，无增量写入、GPU 图索引或 cuVS API 兼容承诺 |
| 上游 [Embedding Retrieval](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/retrieval.md) 与 [Milvus 后端](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/knowledge/embedding_retrieval/milvus.py) | 服务端继续用 Milvus 和官方 CLI。[本地发布器](../geo/publish.py) 复用[官方配置生成器](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/l1b-similarity/retrieval_config.py) 并限制为 CPU FLAT | 示例 910 行，小于该生成器的 1,024 **行**阈值。达到阈值会请求 AISAQ，本仓明确拒绝这条路径。与每条向量的 1,024 **维**无关 |
| Maritime 平台作业、远程 GPU worker | [本地 binding](../geo/maritime/part.py)、[LocalJobs](../geo/maritime/jobs.py)、[worker](../geo/maritime/worker.py) 和两个 CPU 执行器 | 复用任务语义与返回结构。只在指定双传感器开发配置下激活，未接入 NeMo 平台调度、GPU 容器和 S2 常驻热 worker |
| [官方运行环境](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/runtime.md) 中的多服务部署 | [用户级 systemd](../geo/runtime.py)、[私有 PG 前缀](../geo/postgres_install.py)、[Milvus 命名空间](../geo/network.py) 和 [socket 转发](../geo/bridge.py) | 本机单用户回环服务。解包指定的 Milvus OCI 镜像，无需 Docker 守护进程。镜像仍带 GPU 相关运行库，实际索引与查询走 CPU |

**关于 cuDF、CUDA-X 和 ROCm**　这里用 NumPy 和 PyArrow 处理指定生产流程中的数组、字段和文件。没有实现 cuDF 兼容层或替换整个 CUDA-X 软件栈。“AMD”说明验证所用的主机。该仓使用 x86_64 CPU，无 ROCm、HIP、Vulkan 和 NPU 加速依赖。Radeon 8060S 可供其他进程使用，统一内存仍会共享。

## 3. 相似切片检索的衔接点

1. **确认输入。** [获取器](../geo/fetch_safe.py) 引用[官方示例的来源规则](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/similar-chips/fetch-scenes.py)，将五景各 18 个文件与[锁定清单](../geo/locks/sentinel-inputs.json)和 SHA-256 对照。复用 `SafeProduct.from_dir` 和 `sensing_timestamp`。
2. **构造张量。** 范围为 `[-118.29, 33.63, -118.10, 33.78]`。读取 B02、B03、B04、B05、B06、B07、B08、B8A、B11、B12。先按产品偏移和量化因子校正，缺测为零，有效值至少为 1。20 m 波段读取一像素外边界，以 9、3、3、1 的权重映射到 10 m，中心缺测时保持零，其余缺测邻点不参与归一化。每景 182 个 128 × 128 切片，无重叠。
3. **调用上游编码器。** 使用 Clay v1.5 权重及上游光谱与时空元数据逻辑。`prepare_cuda_batch` 和 `encode_cuda_batch` 是固定上游方法名，适配器传入 CPU 张量，并检查 PyTorch 构建、模型参数和输出设备。每片生成一条 1,024 维、L2 归一化的 FP32 向量。
4. **建立同源的两条检索通道。** 本地形成 15 个 Parquet 分片，记录切片 ID、经纬度、行列、采集时间、产品和编码配方。离线用 FAISS 与 NumPy 互检。在线用官方 CLI 导入 Milvus，经 REST 或 MCP 查询。配置生成器所在目录名含 `l1b-similarity`，这里仅复用配置逻辑，输入仍为 L2A。
5. **核对结果和证据。** [本地验收器](../geo/verify.py) 对照[官方示例脚本](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/examples/similar_chips_tour.py)、FAISS 和只读 MCP。排除查询片，按负平方 L2 从高到低取 14 个。报告和引用通过 [GKB](../geo/reports.py) 验证。GKB 的规范内容是 Markdown 等文档，PostgreSQL/PostGIS 提供目录、投影与元数据。向量检索由 Milvus 承担。

这条路径返回**与查询片相似的影像**。即使查询片上有船，14 个命中也不能当作 14 艘船。

## 4. Maritime 在哪里改，哪里保留

- **入口复用。** [`profile.py`](../geo/maritime/profile.py) 从[上游 parts.yaml](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/deploy/development/parts.yaml) 生成本地副本，仅替换 Maritime 注册模块。`_LocalBinding` 调用[上游 register](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/part.py)，替换运行时挂接函数和探针，保留原路由、工具、资源及模式定义。若上游结构变化则中止。
- **调度自研。** 保留 [ManifestCollectionResolver](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/resolver.py)、[ProductionVesselController](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/controller.py)、[Postgres 存储](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/postgres_store.py) 和 [VesselWorkerInput](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_contract.py)。上游控制器负责租约、任务状态、取消与结果提交。本地代码实现任务标识校验、子进程调度与状态读取。检查哈希后装载指定模型。`local-cpu/…@sha256` 标识本地执行代码和依赖版本，并非 NVIDIA 镜像摘要。
- **S1 改编。** [`s1.py`](../geo/maritime/s1.py) 复用官方 GRD 辐射标定、VH/VV 归一化、切块和地理定位。CircleNet 在 CPU 上按 2,048 像素切块、1,536 步长推理。只在局部同步 CPU 处理函数内处理硬编码的 CUDA 同步，不全局修改 PyTorch。
- **S2 改编。** [`s2.py`](../geo/maritime/s2.py) 使用 AllenAI / rslearn 的原九波段网络和权重，以 FP32 在 CPU 执行。复用官方模型输入准备和后处理。切块 512 × 512，重叠 51 像素。这里不使用 Clay 的十波段向量。
- **结果复用。** 上游验证器与存储处理候选和来源，原服务提供状态、结果分页与报告能力。[`detect.py`](../geo/maritime/detect.py) 是可移除的验收客户端，比较重复提交、分页、REST、MCP 与 worker 结果。它不承担 Agent 规划。

## 5. 两个项目之间的接口

本仓提供 Toolkit `/v1`、只读 HTTP MCP、可选 Maritime stdio MCP，以及上游 Skills。第二仓可通过集合名、记录 ID、数据集、切片 ID、任务 ID、GKB 引用和结果契约衔接。不要跨仓读取私有凭据、直接改写数据库或依赖某台主机的绝对路径。

| 第一仓保留 | 扩展与应用仓再整理 |
|---|---|
| 上游安装、CPU 生产、服务适配、原版 Console、Maritime CPU 执行和最小回归用例 | 新模型 Pack、样本管理与质控、Pi 与本地 LLM、定制任务中心、多源组合、实验展示及业务报告 |
| 示例检索和检测用于核验替换后的接口及数值 | 多场景检索、变化分析、水体分割、跨模态匹配和港区分析等应用 |
