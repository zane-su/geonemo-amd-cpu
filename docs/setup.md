# 本机复现指南

[项目首页](../README.md) · [架构对照](architecture.md) · [预期结果](validation.md) · [使用边界](../SECURITY.md)

所有命令在仓库根目录执行。使用普通用户，保持系统 Python 的默认断言检查。不要使用 `sudo`、`python -O` 或修改已有生产环境。脚本在当前目录创建 `geonemo/` 和 `local/geo/`，两者都已加入忽略列表。

## 选择运行范围

| 目标 | 需要的步骤 | 要准备的资源 |
|---|---|---|
| 查看代码和检查锁文件 | 0 | Python 3.12、Bash，无需下载影像或模型 |
| 影像 → 向量 → 本地检索 | 0、1 | Ubuntu 24.04 x86_64，系统 Python 3.12、Git、curl、flock、sha256sum。无需数据库或 GPU |
| 从官方接口查询 | 0、1、2 | 加上 systemd 用户会话、bubblewrap、dpkg-deb、可用的用户与网络命名空间 |
| 上游参考 Console | 在第 2 步启动前可选构建 | tar、xz。Node 安装在本仓私有目录 |
| Maritime CPU | 先装 `services`，再执行 3。仅离线推理可省略 `init` 和五景向量生产 | 两个独立模型环境、完整 SAFE 产品、临时磁盘与 CPU 内存。在线接口验收还需要第 2 步 |

本机验证配置为 Ryzen AI Max+ 395、128 GB 统一内存、Ubuntu 24.04.5、Python 3.12.3。安装目录应支持硬链接和 Unix 套接字。建议使用较短、无空格的目录名，例如 `~/src/geonemo-amd-cpu`。完整测试副本的 `local/geo/` 约 34 GiB，构建、缓存和整景临时文件会增加占用。建议准备至少 60 GiB 空闲空间，不能把这个数视为所有运行方式的最低要求。

## 0. 零下载自检

```bash
bash scripts/check.sh basic
python3 -B geoctl.py --help
python3 -B maritimectl.py --help
```

基础测试读取项目锁文件、测试子进程配置和权限、检查脚本语法及 CLI。若只需要 CPU 离线产表，可直接继续。准备运行在线服务时，建议先检查本机支持情况。

```bash
python3 -B geoctl.py doctor
```

此时 CPU、Services 和 Console 可显示 `not installed`。重点看 systemd 用户会话与回环命名空间是否可用。实际安装前可查阅[固定来源](../THIRD_PARTY.md)。首次按需访问 GitHub、Hugging Face、PyPI、PyTorch 及公开数据或软件分发源。

## 1. Sentinel-2 与 Clay

```bash
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --smoke
bash scripts/produce.sh --full
```

- 安装器验证 uv、NVIDIA GeoNeMo 和 Clay 源码版本，通过 [CPU 依赖锁](../geo/cpu.lock) 安装只含 CPU 的 PyTorch、GDAL/Rasterio、FAISS 等。
- `--smoke` 减少编码数量，仍需五景的 90 个选定文件和完整 Clay 权重。两者合计约 8.17 GB，不含依赖。它会校验源数据、准备切片并检查前 16 片的编码。
- `--full` 是默认模式，完成五景编码、产表和离线查询。生成的 `local/geo/artifacts/offline.json` 中应有 910 行、14 个非自身命中。只运行 `--smoke` 不会产生可在线导入的完整表。
- 已验证的输入与输出可重用。测算耗时时需区分重新编码和读取已有结果。输入、模型或代码改变时用独立目录建立新快照，不要把不同配方的分片混在一起。

## 2. 复用官方 Toolkit、GKB、MCP 和参考 Console

```bash
bash scripts/bootstrap.sh services
bash scripts/check.sh services
python3 -B geoctl.py doctor
```

安装器使用上游 `uv.lock` 与公共 Skills 生成脚本，解包已锁定的 PostgreSQL、PostGIS、umoci 和 Milvus 资源。安装过程不启动数据库。可选的上游 Console 通过 Node 22.22.0 和上游 npm 锁文件构建，不含自定义任务中心。无图形界面的服务器可跳过下面这条命令。

```bash
bash scripts/bootstrap.sh console
```

第一次初始化会建立本仓私有数据库、运行上游迁移、导入 910 条向量，写入三条官方开发样例目录记录、示例 GKB 文档与引用。不要指向已有数据库。命令完成后服务保持运行。

```bash
python3 -B geoctl.py init
python3 -B geoctl.py status
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
curl --fail --silent --show-error http://127.0.0.1:18102/v1/health/ready
```

| 服务 | 本机入口 | 用途 |
|---|---|---|
| Toolkit | `http://127.0.0.1:18102/v1` | REST、发现与健康状态 |
| HTTP MCP | `http://127.0.0.1:18202/mcp` | `default` 项目，8 个只读工具。可参考 [MCP 客户端示例](../geo/live.py) |
| 参考 Console | `http://127.0.0.1:13101/` | 可选，查看上游 Console 与 GKB。Agent 编排未开启 |
| PostgreSQL | `local/geo/run/pg/.s.PGSQL.55434` | 仅 Unix 套接字，数据库凭据自动生成 |
| Milvus | 独立回环命名空间 | 由检索服务连接，宿主机无公开向量端口 |

默认 HTTP MCP 范围包括 `catalog_list_collections`、`catalog_search`、`catalog_get_record`、`retrieval_list_corpora`、`retrieval_list_artifacts`、`retrieval_contracts`、`retrieval_search`、`gkb_get_artifact`。范围限定在指定集合和数据集。验收程序通过单独的本地 stdio 范围写入报告。**仅 MCP 这个范围是只读的，整个 REST 服务没有开启生产身份认证。** 只在受信任的单用户主机上运行。

以后可用下面的命令停止或恢复，不必重新导入数据。若后补 Console，请在构建后执行 `start`。同一用户下固定的服务名和端口只供一个本仓实例使用。

```bash
python3 -B geoctl.py stop
python3 -B geoctl.py start
python3 -B geoctl.py verify
```

## 3. 可选的 Maritime CPU 执行器

**准备与离线测试**　`prepare` 安装 S1、S2 和报告渲染依赖，验证模型、补足五景 S2 完整产品并另取一景 S1。目录及传感器固定为[六个记录](../geo/maritime/locks/scenes.json)。仅有前面 90 个选择性文件无法直接作整景检测。

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
bash scripts/check.sh maritime
python3 -B maritimectl.py pixels
bash scripts/check.sh s1-tile
python3 -B maritimectl.py offline s2-20261024
```

`pixels` 对比官方 S2 预处理参考输入，首次另取固定版 rslearn 项目。`s1-tile` 读取真实 GRD 产品，标定和归一化后只对一块做模型前向检查，需要数 GiB 临时空间。`offline` 运行所选整景的检测。若需要复算 S1 整景可执行 `python3 -B maritimectl.py offline s1-20261020`，运行和内存开销明显更大。

**在线验证**　先完成第 2 步。`enable` 仅切换本仓 API 的 Maritime 运行配置，并登记六个 SAFE 产品。`run` 用官方 MCP 发起任务，用 SDK 交叉核对。程序会以同一幂等键提交两次并检查任务 ID 相同。先完成同一来源和模型的 `offline` 才能独立比对结果。

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py status s2-20261024
```

`start <记录>` 只提交，`watch <记录>` 继续等待和核对。相同记录和 `--trial` 会复用同一运行，若要重新推理可指定新键，例如 `--trial v2`。`python3 -B maritimectl.py mcp` 是给 stdio 客户端的独立入口，不是交互式命令行。它支持限定集合的目录查询、两种检测、状态、结果、取消和报告，不会给默认 HTTP MCP 增加写权限。

运行 `verify --full` 与上述可选检查后，可导出经过字段筛选的本地摘要。基础服务单独使用时省略 `--maritime`。摘要含处理器型号和软件版本，分享前请自行审阅。

```bash
python3 -B scripts/collect_validation.py --maritime > local/geo/artifacts/summary.json
python3 -B maritimectl.py disable
python3 -B geoctl.py stop
```

`disable` 恢复基础服务配置。存在活动检测任务时，请先查询状态，等待终态后再关闭。停机保留本仓数据。

## 缓存与错误排查

| 情况 | 处理方式 |
|---|---|
| 已有完整本地缓存 | 在单条命令前加 `CPU_OFFLINE=1`，例如 `CPU_OFFLINE=1 bash scripts/produce.sh --full`。Maritime 另支持 `prepare --offline`。必须预先具备对应源码、依赖缓存、文件和模型，仓库压缩包本身不能离线安装全部依赖 |
| 上游 Git 版本不同或跟踪文件已改动 | 安装器会停止并保留目录。换用空目录，核对[版本锁](../geo/locks/sources.sh)。不要覆盖个人工作树 |
| 下载中断、文件摘要不符或 Ubuntu 镜像移除旧版本 | 核对源站、镜像和文件长度。使用匹配 SHA-256 的原包或在新目录审查并更新锁文件，重新跑验收。不要跳过摘要核验 |
| `systemctl --user` 或 `bwrap` 不可用 | 检查登录会话及系统对用户命名空间的支持。离线 CPU 检索可独立运行，无需放宽整机隔离配置 |
| 套接字路径过长或端口冲突 | 在短路径重新安装，确认 18102、18202、13101 空闲。不要把运行中的虚拟环境与数据库目录直接移动到新位置 |
| 健康状态显示 `degraded` | 同时查看 HTTP 状态、`ready`、12 项基础探针与失败项。此次只有可选的 Phoenix 失败，其他失败需独立排查 |
| 查不到检测工具 | 先检查 `maritimectl.py health`。默认 HTTP MCP 只读。Maritime 位于单独的 stdio MCP 范围 |
| 定位输出和日志 | 核验 JSON 位于 `local/geo/artifacts/`，检测证据在 `local/geo/maritime/evidence/`，作业目录在 `local/geo/maritime/runs/`，服务日志在 `local/geo/logs/`。切勿整体提交 `local/` |
