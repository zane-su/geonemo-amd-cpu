# GeoNeMo 的 CPU 适配

[English](../architecture.md) | **简体中文**

[项目首页](../../README.zh-CN.md) · [安装](setup.md) · [测试结果](validation.md) · [来源与许可](THIRD_PARTY.md)

从一幅港区影像出发，可以问两个不同的问题。找相似画面时，Clay 为每张切片生成向量，再按距离排序。找船舶时，Maritime 读取整景产品，运行检测器并合并相邻切块中的候选。两条流程共用 GeoNeMo 的服务接口，各有自己的输入、模型和输出。

```mermaid
flowchart TB
  subgraph IO["复用上游接口"]
    Console["参考 Console（可选）"] --> API["Toolkit REST /v1"]
    MCP["MCP 工具与 Skills"] --> API
    Client["类型化客户端"] --> API
  end
  subgraph Search["Sentinel-2 切片与编码"]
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
    Control --> Job["本地任务调度与 CPU 子进程"]
    Full["S1 / S2 完整 SAFE"] --> Job
    Job --> Det["CircleNet 或 AllenAI 检测器"]
    Det --> Result["上游结果契约与存储"]
    Result --> PG
  end
```

## 上游组件与本地实现

对照 [NVIDIA GeoNeMo `d7d7f93` 的架构定义](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md)。[上游在线文档](https://nvidia.github.io/GeoNeMo/architecture/index.html)跟随主分支更新，表中源码链接指向实际测试的版本。

| GeoNeMo 组件 | 使用的上游代码 | 本项目的工作 |
|---|---|---|
| Applications | [参考 Console](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/reference/application/console) 的 Next.js 应用 | [在本机构建和启动原版 Console](../../scripts/console.sh)，保留上游版权声明 |
| Toolkit | [核心服务](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/core.md)、[Knowledge](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/knowledge.md)、[GKB](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/gkb.md)、[工具](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/tools.md)、[Skills](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/skills.md)、SDK 和数据库迁移 | [配置访问范围](../../geo/settings.py)、[管理服务进程](../../geo/runtime.py)、[导入数据](../../geo/publish.py)、[核对服务查询](../../geo/verify.py) |
| Packs | [Sentinel 的 SAFE 解析](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/safe.py)、[ClayEncoder](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/clay_embed.py)、[Maritime](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/README.md) 的模型定义和后处理 | 在 CPU 上处理栅格、编码、检索，并为船舶检测提供本地执行器 |
| Agent orchestration | 上游将智能体编排列为[可选组件](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/orchestration.md) | 保留 MCP 入口。Pi 的工具选择和对话界面在[扩展项目](https://github.com/zane-su/geonemo-extensions-apps/blob/main/README.zh-CN.md)中实现 |
| Contracts | [REST、MCP 工具目录和类型化客户端](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/contracts)、船舶任务输入输出类型 | 使用这些类型校验数据、请求和检测结果，按工作目录配置本机地址和权限 |

## CUDA 相关操作如何在 CPU 上运行

| 原有操作 | 对应实现 | 适用范围 |
|---|---|---|
| [cuGeo Raster + nvJPEG2000](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/README.md) 读取 JPEG2000 并处理栅格 | [`geo/sentinel.py`](../../geo/sentinel.py) 用 Rasterio 按窗口读 JP2，GDAL 提供独立重采样参考。[`geo/kernels.py`](../../geo/kernels.py) 用 NumPy 实现辐射校正和双线性插值 | Sentinel-2 L2A 样例的 10 米、20 米波段 |
| cuGeo Proj 坐标转换 | pyproj 在 WGS84 和原始投影间转换研究区及切片中心，Rasterio 提供仿射变换 | 已配准的 L2A 网格 |
| GPU Actor 和混合精度 Clay 编码 | [`geo/embed.py`](../../geo/embed.py) 将成批的 CPU 张量交给上游 `ClayEncoder`。参数、DLPack 输入和结果都在 CPU | 运行摄取管线内的编码器，使用 `device="cpu"`、`impl="pytorch"`、`precision="fp32"`。上游另有独立的 [Clay Pack 服务](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/clay/part.py) |
| [CuPy 和 cuVS 暴力检索或 CAGRA 图索引](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/vectorstore/cuvs_store.py) | [`geo/table.py`](../../geo/table.py) 用 PyArrow 写表，FAISS `IndexFlatL2` 精确检索，NumPy float64 复算距离 | 一次生成的 910 条向量 |
| [Embedding Retrieval](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/retrieval.md) 和 [Milvus 后端](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/knowledge/embedding_retrieval/milvus.py) | [本地发布器](../../geo/publish.py) 调用[官方配置生成器](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/l1b-similarity/retrieval_config.py)，用官方 CLI 导入 Milvus，索引类型为 CPU FLAT | 当向量条数达到 1,024 时，上游配置生成器会改选 AISAQ。本例有 910 条向量，每条 1,024 维，使用 CPU FLAT |
| Maritime 远程 GPU 作业 | [本地注册模块](../../geo/maritime/part.py)把任务交给 [LocalJobs](../../geo/maritime/jobs.py)，由 [CPU 子进程](../../geo/maritime/worker.py)执行 | 双传感器开发配置，每项任务单独启动进程 |
| [官方运行环境](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/runtime.md)的服务部署 | [用户级 systemd](../../geo/runtime.py) 管理服务，[安装独立的 PostgreSQL 实例](../../geo/postgres_install.py)，在[回环网络](../../geo/network.py)中运行 Milvus 并[转发套接字](../../geo/bridge.py) | 本机直接解包 Milvus OCI 镜像。镜像内含 GPU 相关库，索引和查询使用 CPU |

在 Ryzen AI Max+ 395 上，NumPy 处理数组，PyArrow 生成向量表，PyTorch 在 CPU 上执行推理。Radeon 8060S 可以同时运行其他程序，与 CPU 共享内存。迁移其他 Pack 时，请先检查它是否直接调用 cuDF 或其他 CUDA-X 接口，这些调用需要单独适配。

## 从 SAFE 到相似切片

1. [读取输入](../../geo/fetch_safe.py)。按[官方示例的来源规则](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/similar-chips/fetch-scenes.py)获取每景 18 个文件，与[文件清单](../../geo/locks/sentinel-inputs.json)中的 SHA-256 逐个核对。产品解析与采集时刻沿用 `SafeProduct.from_dir` 和 `sensing_timestamp`。
2. 对齐波段。研究区为 `[-118.29, 33.63, -118.10, 33.78]`，依次读取 B02、B03、B04、B05、B06、B07、B08、B8A、B11、B12。按产品偏移和量化因子校正，缺测记为 0，有效值至少为 1。20 米波段多读一像素边界，以 9、3、3、1 的权重插值到 10 米。中心缺测时输出 0，其余缺测邻点不参与归一化。每景得到 182 张互不重叠的 128 × 128 切片。
3. 提取特征。Clay v1.5 读取光谱和时空信息。上游方法名仍是 `prepare_cuda_batch` 与 `encode_cuda_batch`。适配器检查 PyTorch 构建、模型参数和输出设备，每张切片生成一条归一化的 1,024 维 FP32 向量。
4. 共享向量表。15 个 Parquet 分片记录切片 ID、经纬度、行列、采集时间、产品和编码配置。离线检索用 FAISS 和 NumPy 交叉验证，服务端检索由 Milvus 执行。生成器所在目录名含 `l1b-similarity`，这里使用其中的配置逻辑处理 L2A 数据。
5. [核对排名](../../geo/verify.py)。排除查询图，对照[官方示例脚本](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/examples/similar_chips_tour.py)、FAISS 和只读 MCP 的前 14 名及分数。[GKB](../../geo/reports.py)保存 Markdown 报告和引用，PostgreSQL/PostGIS 提供目录、投影及元数据。

## Maritime 如何调度一次整景检测

1. [`profile.py`](../../geo/maritime/profile.py) 根据[上游 parts.yaml](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/deploy/development/parts.yaml)生成本机配置。`_LocalBinding` 调用[上游 register](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/part.py)，只替换运行时挂接函数和探针，保留上游路由、工具和数据类型。
2. [ManifestCollectionResolver](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/resolver.py) 解析产品。[ProductionVesselController](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/controller.py) 管理租约、状态和取消操作，使用 [Postgres 存储](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/postgres_store.py) 与 [VesselWorkerInput](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_contract.py)。本机调度器校验任务标识、启动子进程并读取状态。`local-cpu/…@sha256` 标识本地代码与依赖的版本。

任务按传感器选择一个检测器。

- Sentinel-1 使用 [`s1.py`](../../geo/maritime/s1.py)。沿用 GRD 辐射标定、VH/VV 归一化和地理定位。CircleNet 以 2,048 像素切块、1,536 像素步长推理。CUDA 同步的调整仅作用于本地处理函数。
- Sentinel-2 使用 [`s2.py`](../../geo/maritime/s2.py)。AllenAI / rslearn 九波段网络以 FP32 处理 512 × 512 切块，相邻切块重叠 51 像素。输入准备和后处理沿用上游代码。

官方控制器负责提交结果，服务提供状态、分页查询和报告。[`detect.py`](../../geo/maritime/detect.py) 用相同请求键验证重复提交，再比较 REST、MCP 和本机作业结果。

## 接入扩展项目

[GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/architecture.md) 在同一台机器上读取已校验的 GeoNeMo 源码、Python 环境、切片及选定的 SAFE 产品。它通过 REST、只读 HTTP MCP 和 Maritime stdio MCP 获取目录及任务结果，用切片 ID、记录号和任务号关联样本与叠图。

基础平台可单独运行。扩展项目管理样本版本、五个实验模型、Pi、专题报告和任务中心。两个项目各有独立的启动脚本和 Console。
