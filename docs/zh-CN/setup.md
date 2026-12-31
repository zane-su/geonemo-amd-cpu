# 安装与运行

[English](../setup.md) | **简体中文**

[首页](../../README.zh-CN.md) · [快速开始](../../README.zh-CN.md#快速开始) · [架构](architecture.md) · [测试结果](validation.md) · [安全说明](SECURITY.md)

从仓库根目录运行命令。脚本在 `geonemo/` 检出 NVIDIA 源码，把依赖、数据和日志放在 `local/geo/`。两个目录都在 Git 忽略列表中。请使用普通用户和默认启用断言的 Python，入口会检查这两项。

| 要做的事 | 步骤 | 环境 |
|---|---|---|
| 检查源码 | 0 | Python 3.12、Bash |
| 在本机找相似切片 | 0 至 1 | Ubuntu 24.04 x86_64、系统 Python 3.12、Git、curl、flock、sha256sum |
| 用 REST 或 MCP 检索 | 0 至 2 | 再准备 systemd 用户会话、bubblewrap、dpkg-deb、用户和网络命名空间 |
| 在网页中查看结果 | 第 2 步中的可选 Console | tar、xz。安装器会准备 Node |
| 跑整景船舶检测 | 第 3 步 | 离线检测需要 `services` 环境。通过 MCP 提交时还需完成第 2 步初始化 |

选一个支持硬链接和 Unix 套接字的短路径，例如 `~/src/geonemo-amd-cpu`。测试机使用 Ryzen AI Max+ 395、128 GB 统一内存和 Python 3.12.3。测试时 `local/geo/` 约占 34 GiB。考虑到构建、缓存和整景临时文件，建议预留 60 GiB。

## 配套版本

| 基础平台 | 扩展与任务中心 | NVIDIA GeoNeMo |
|---|---|---|
| [`geonemo-amd-cpu v0.1.0`](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) | [`geonemo-extensions-apps v0.1.0`](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) | [`d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) |

只做 CPU 检索和船舶检测时，安装基础平台即可。

## 0. 检查源码

这三条命令只读取本地文件。

```bash
bash scripts/check.sh basic
python3 -B geoctl.py --help
python3 -B maritimectl.py --help
```

计划启动服务时，先运行 `python3 -B geoctl.py doctor`。此时几个组件显示 `not installed` 很正常，主要看 systemd 用户会话和回环网络检查能否通过。

## 1. 生成切片并检索

```bash
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --smoke
bash scripts/produce.sh --full
```

安装器校验 uv、GeoNeMo 和 Clay 的版本，按 [CPU 依赖清单](../../geo/cpu.lock)安装 PyTorch、GDAL、Rasterio 和 FAISS。[下载来源](THIRD_PARTY.md)列出了代码、权重和影像的固定版本。

- `--smoke` 先检查 16 张切片的编码。它和完整运行共用五景的 90 个输入文件及 Clay 权重，初次下载约 8.17 GB，另计软件依赖。
- `--full` 是默认模式。它编码 910 张切片，写出 15 个 Parquet 分片，并在 `local/geo/artifacts/offline.json` 中列出排除查询图后的 14 个结果。后续导入 Milvus 需要这一步。
- 重复运行会复用已有结果。更改影像、模型或编码程序后，请在新工作目录生成一套完整文件，便于对照两次输出。

## 2. 启动 GeoNeMo 服务

```bash
bash scripts/bootstrap.sh services
bash scripts/check.sh services
python3 -B geoctl.py doctor
```

安装器按上游 `uv.lock` 准备 Python 依赖和 Skill，解包 PostgreSQL、PostGIS、umoci 和 Milvus。想用原版 Console 时，在初始化前执行下面这条命令。构建使用 Node 22.22.0 和上游 npm 锁文件。

```bash
bash scripts/bootstrap.sh console
```

`init` 会启动专用数据库，运行上游迁移，导入向量，登记三条开发样例记录，并写入 GKB 示例文档及引用。完成后服务继续运行。

```bash
python3 -B geoctl.py init
python3 -B geoctl.py status
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
curl --fail --silent --show-error http://127.0.0.1:18102/v1/health/ready
```

| 服务 | 本机地址 | 用途 |
|---|---|---|
| Toolkit | `http://127.0.0.1:18102/v1` | REST、服务发现与健康状态 |
| HTTP MCP | `http://127.0.0.1:18202/mcp` | `default` 项目的 8 个只读工具。[客户端示例](../../geo/live.py) |
| 参考 Console | `http://127.0.0.1:13101/` | 浏览上游界面和 GKB |
| PostgreSQL | `local/geo/run/pg/.s.PGSQL.55434` | Unix 套接字。安装器自动生成凭据 |
| Milvus | 独立回环网络 | 由检索服务访问 |

HTTP MCP 提供 `catalog_list_collections`、`catalog_search`、`catalog_get_record`、`retrieval_list_corpora`、`retrieval_list_artifacts`、`retrieval_contracts`、`retrieval_search` 和 `gkb_get_artifact`。验证程序另用本机 stdio 接口写入报告。REST 在开发配置中关闭了身份认证，请将服务保留在受信任的单用户主机上。

初始化后用 `stop` 和 `start` 管理服务。新装 Console 后也可以用 `start` 启动。每个用户的服务名和端口固定，同一时间运行一个实例。

```bash
python3 -B geoctl.py stop
python3 -B geoctl.py start
python3 -B geoctl.py verify
```

## 3. 运行 Maritime 船舶检测

### 准备模型和整景数据

`prepare` 安装两个检测器与报告渲染器，补齐五景 Sentinel-2 的波段，再取一景 Sentinel-1。[产品清单](../../geo/maritime/locks/scenes.json)列出了六个记录号。只做离线检测时，可以跳过向量生成和 `init`，先运行 `bash scripts/bootstrap.sh services`。

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
bash scripts/check.sh maritime
python3 -B maritimectl.py pixels
bash scripts/check.sh s1-tile
python3 -B maritimectl.py offline s2-20261024
```

`pixels` 用固定版 rslearn 检查 S2 预处理。`s1-tile` 读取雷达 GRD 产品，标定后检查一个双极化切块，需要几 GiB 临时空间。`offline` 执行整景检测。要换成雷达整景，运行 `python3 -B maritimectl.py offline s1-20261020`。

### 通过 MCP 提交

先确认第 2 步的服务正在运行。`enable` 会切换本实例的 API 配置，并将六个 SAFE 产品登记到 Catalog。`run` 通过 MCP 提交任务，用 SDK 核对结果。已有同一产品和模型的离线输出时，还会比较两次推理。

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py status s2-20261024
```

- 想先提交、稍后查看，可分别运行 `start <记录号>` 和 `watch <记录号>`。
- 同一产品与 `--trial` 组合会复用任务。`run` 会用相同请求键提交两次，检查返回的任务号是否一致。需要重新计算时追加 `--trial v2`。
- 连接其他 MCP 客户端时，把 `python3 -B maritimectl.py mcp` 配成 stdio 服务。它提供 Maritime 集合查询、两种传感器的检测、任务状态、结果、取消和报告功能。

### 导出结果与停机

执行过 `verify --full` 和上述船舶检查后，可以导出测试摘要。仅验证基础服务时省略 `--maritime`。请等所有检测结束后再运行 `disable` 恢复基础配置。

```bash
python3 -B scripts/collect_validation.py --maritime > local/geo/artifacts/summary.json
python3 -B maritimectl.py disable
python3 -B geoctl.py stop
```

## 常见问题

| 情况 | 处理方式 |
|---|---|
| 已有完整缓存 | 运行 `CPU_OFFLINE=1 bash scripts/produce.sh --full`。Maritime 可用 `prepare --offline`。先确认源码、依赖、影像和模型齐全 |
| 上游版本或工作树发生变化 | 对照[版本清单](../../geo/locks/sources.sh)，另建目录检出所需提交，保留原目录中的改动 |
| 下载中断、摘要不符或软件源下架旧包 | 检查来源和文件长度。用 SHA-256 匹配的缓存文件恢复，或单独更新版本并重新测试 |
| `systemctl --user` 或 `bwrap` 不可用 | 检查登录会话和用户命名空间。离线检索可单独运行 |
| 套接字路径过长或端口冲突 | 在短路径下安装，确认 18102、18202 和 13101 端口空闲 |
| `ready=true` 但显示 `degraded` | 查看失败的探针。测试机上 12 项必需服务均就绪，只有可选的 Phoenix 未启用 |
| 看不到船舶工具 | 运行 `python3 -B maritimectl.py health`，确认客户端已连接 Maritime 的 stdio 服务 |
| 想查输入或运行日志 | `local/geo/artifacts/` 保存汇总数据，`local/geo/maritime/evidence/` 保存检测记录。每项作业在 `local/geo/maritime/runs/`，服务日志在 `local/geo/logs/` |

要把检测结果叠加到影像上，可在同一台机器安装 [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/setup.md)。
