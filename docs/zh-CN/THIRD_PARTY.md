# 第三方组件与许可

[English](../../THIRD_PARTY.md) | **简体中文**

[原创代码许可](../../LICENSE) · [版权声明](../../NOTICE) · [上游许可清单](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md) · [架构对照](architecture.md)

## 源码包中的文件

| 范围 | 来源与处理 |
|---|---|
| 安装脚本、配置、栅格算法、CPU 批处理、向量导出、服务集成、测试与文档 | 原创部分采用 [MIT](../../LICENSE)，依赖保留各自的许可 |
| [`geo/maritime/s1.py`](../../geo/maritime/s1.py) | 改编自 NVIDIA [`runtime_inference.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_inference.py)，参照 [S1 参考实现](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s1_reference.py)。改动涉及权重校验、CPU 加载、同步和 FP32 切块执行 |
| [`geo/maritime/s2.py`](../../geo/maritime/s2.py) | 改编自 NVIDIA [`runtime_s2_model.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s2_model.py)，改用 CPU 执行 FP32 推理 |
| [`LICENSES/Apache-2.0.txt`](../../LICENSES/Apache-2.0.txt) 和 [`LICENSES/NVIDIA-NOTICE.txt`](../../LICENSES/NVIDIA-NOTICE.txt) | 上游 Apache-2.0 许可和 NVIDIA 版权声明适用于上述两份改编文件，文件头记录了改动 |
| 锁文件、公开样本清单、校验摘要及测试结果 | 记录下载位置、版本、文件校验值和测试条件。模型、数据与软件分别适用原始许可 |

[README 截图](../screenshots)来自本机的 GeoNeMo GKB 定制报告和 [Maritime 复核页](https://github.com/zane-su/geonemo-extensions-apps/blob/v0.1.0/geoext/maritime/review.html)。画面包含经过处理的 Sentinel-2 真彩色切片和检测标记。Contains modified Copernicus Sentinel data (2026).

## 模型权重与标注

[上游的检查点清单](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/licensing/third-party-provenance.md#model-checkpoints)列出了三个文件及其哈希。安装器在本地获取权重。

| 模型 | 本项目使用的权重 | 许可依据 |
|---|---|---|
| Clay v1.5 | Sentinel-2 切片编码器 | [Clay 模型卡](https://huggingface.co/made-with-clay/Clay/blob/70200ebcccdf67bf2a0cb9984c77ddee26c10ed2/README.md)列为 Apache-2.0 |
| CircleNet B5 fold 0 | xView3 1.0 的 S1 权重，本地转成 SafeTensors | NVIDIA 按[原作者发布的版本](https://github.com/BloodAxe/xView3-The-First-Place-Solution/tree/c0cb66bffaf7f02a42710d5251e716b3e78511b8)标注为 MIT，版权归 Eugene Khvedchenya |
| Ai2 Sentinel-2 船舶检测器 | rslearn 的 S2 检查点 | [Ai2 许可说明](https://github.com/allenai/rslearn_projects/blob/3da8944d69adb33db34b9bd8a30c361cefcc18ce/README.md)将权重和代码列为 Apache-2.0，标注列为 CC BY 4.0 |

扩展模型和样本集另见[扩展仓许可表](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/THIRD_PARTY.md)。

## 安装时获取的组件

| 组件 | 固定来源和使用方式 |
|---|---|
| NVIDIA GeoNeMo | [`d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/)，使用上游 [许可清单](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md)、[依赖锁](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/uv.lock)与 [Skills 生成器](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/ci/prepare-public-skills.sh)。Console 构建保留原许可、NOTICE 和第三方声明 |
| Clay | [模型代码 `f14e698`](https://github.com/Clay-foundation/model/tree/f14e698f3c237cabf8d28dec669a362d66625381) 与 [Clay v1.5 权重 `70200eb`](https://huggingface.co/made-with-clay/Clay/tree/70200ebcccdf67bf2a0cb9984c77ddee26c10ed2/v1.5)，版本和检查点 SHA-256 见 [`sources.sh`](../../geo/locks/sources.sh) |
| Sentinel-1 检测 | [xView3 CircleNet](https://github.com/BloodAxe/xView3-The-First-Place-Solution/tree/c0cb66bffaf7f02a42710d5251e716b3e78511b8)、[公开权重](https://github.com/BloodAxe/xView3-The-First-Place-Solution/releases/tag/1.0)、[pytorch-toolbelt](https://github.com/BloodAxe/pytorch-toolbelt/tree/e52fbed6cca16151423c4ae396256308696dfc8f) 与[上游转换程序](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/scripts/convert-s1-checkpoint.py)。原始权重和转换产物均留在本地 |
| Sentinel-2 检测 | [AllenAI rslearn_projects](https://github.com/allenai/rslearn_projects/tree/3da8944d69adb33db34b9bd8a30c361cefcc18ce/rslp/sentinel2_vessels)、[NVIDIA 的来源记录](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/vendor/allenai_s2/NOTICE.md)。权重来源见[安装器](../../geo/maritime/install.py)和[上游模型配置](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_profiles.py) |
| Sentinel 数据 | 使用 Copernicus Sentinel 数据（2026）。S2 来自 [Google Cloud 公共数据](https://cloud.google.com/storage/docs/public-datasets/sentinel-2)，S1 来自 [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-grd)。见 [五景清单](../../geo/locks/sentinel-inputs.json)、[整景清单](../../geo/maritime/locks/scenes.json) 和 [Copernicus 数据条款](https://dataspace.copernicus.eu/terms-and-conditions)。S1 临时访问参数仅在获取过程中使用 |
| 栅格与数值库 | [GDAL](https://gdal.org/)、[Rasterio](https://github.com/rasterio/rasterio)、[pyproj](https://github.com/pyproj4/pyproj)、[NumPy](https://numpy.org/)、[PyTorch](https://pytorch.org/)、[Arrow](https://arrow.apache.org/)、[FAISS](https://github.com/facebookresearch/faiss)。参见 [CPU 依赖和文件摘要](../../geo/cpu.lock)和 [Maritime 版本锁](../../geo/maritime/locks) |
| 数据库和运行工具 | [PostgreSQL](https://www.postgresql.org/)、[PostGIS](https://postgis.net/)、[umoci](https://github.com/opencontainers/umoci) 使用带摘要的 Ubuntu 软件包。[Milvus](https://github.com/milvus-io/milvus) 2.6.25 以 [OCI 摘要](../../geo/milvus_image.py) 固定。安装脚本见 [uv](../../scripts/uv.sh)、[Node](../../scripts/console.sh) 和 [软件包清单](../../geo/locks/postgres.json) |
| 上游测试输入 | 插值检查读取上游摄取模块自带的 [GDAL 参考样例说明](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/tests/data/README.md)。S2 像素测试调用[官方 Maritime 目录](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime)中的对照程序 |

分发影像、模型、软件包、镜像或构建好的 Console 时，请按上表核对相应版本的许可和署名要求。
