# 上游来源与许可边界

[原创代码许可](LICENSE) · [版权声明](NOTICE) · [上游许可清单](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md) · [架构对照](docs/architecture.md)

## 仓内直接提供的文件

| 范围 | 来源与处理 |
|---|---|
| 自行编写的安装、配置、栅格算法、CPU 批处理、产表、服务绑定、验收与文档 | 本项目贡献者按 [MIT](LICENSE) 提供，使用的第三方依赖继续遵循原有条款 |
| [`geo/maritime/s1.py`](geo/maritime/s1.py) | 改编自 NVIDIA [`runtime_inference.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_inference.py)，参照 [S1 参考实现](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s1_reference.py)。改动涉及权重校验、CPU 加载、同步和 FP32 切块执行 |
| [`geo/maritime/s2.py`](geo/maritime/s2.py) | 改编自 NVIDIA [`runtime_s2_model.py`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_s2_model.py)，改为本机 FP32 和 CPU 执行 |
| [`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt) 和 [`LICENSES/NVIDIA-NOTICE.txt`](LICENSES/NVIDIA-NOTICE.txt) | 保留上游 Apache-2.0 文本和 NVIDIA 版权声明。两份改编文件保留原许可和文件头 |
| 锁文件、公开样本清单、校验摘要及测试结果 | 说明取数来源、版本和本机复现条件。项目没有将这些清单指向的模型、产品或其他软件重新许可 |

## 安装时单独取得的组件

| 组件 | 固定来源和使用方式 |
|---|---|
| NVIDIA GeoNeMo | [`d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/)，使用上游 [许可清单](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/LICENSING.md)、[依赖锁](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/uv.lock)与 [Skills 生成器](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/ci/prepare-public-skills.sh)。Console 构建保留原许可、NOTICE 和第三方声明 |
| Clay | [模型代码 `f14e698`](https://github.com/Clay-foundation/model/tree/f14e698f3c237cabf8d28dec669a362d66625381) 与 [Clay v1.5 权重 `70200eb`](https://huggingface.co/made-with-clay/Clay/tree/70200ebcccdf67bf2a0cb9984c77ddee26c10ed2/v1.5)，版本和检查点 SHA-256 见 [`sources.sh`](geo/locks/sources.sh) |
| Sentinel-1 检测 | [xView3 CircleNet](https://github.com/BloodAxe/xView3-The-First-Place-Solution/tree/c0cb66bffaf7f02a42710d5251e716b3e78511b8)、[公开权重](https://github.com/BloodAxe/xView3-The-First-Place-Solution/releases/tag/1.0)、[pytorch-toolbelt](https://github.com/BloodAxe/pytorch-toolbelt/tree/e52fbed6cca16151423c4ae396256308696dfc8f) 与[上游转换程序](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/scripts/convert-s1-checkpoint.py)。原始权重和转换产物均留在本地 |
| Sentinel-2 检测 | [AllenAI rslearn_projects](https://github.com/allenai/rslearn_projects/tree/3da8944d69adb33db34b9bd8a30c361cefcc18ce/rslp/sentinel2_vessels)、[NVIDIA 的来源记录](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/vendor/allenai_s2/NOTICE.md)。权重来源见[安装器](geo/maritime/install.py)和[上游模型配置](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_profiles.py) |
| Sentinel 数据 | 使用 Copernicus Sentinel 数据（2026）。S2 来自 [Google Cloud 公共数据](https://cloud.google.com/storage/docs/public-datasets/sentinel-2)，S1 来自 [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/sentinel-1-grd)。见 [五景清单](geo/locks/sentinel-inputs.json)、[整景清单](geo/maritime/locks/scenes.json) 和 [Copernicus 数据条款](https://dataspace.copernicus.eu/terms-and-conditions)。S1 临时访问参数仅在获取过程中使用 |
| 栅格与数值库 | [GDAL](https://gdal.org/)、[Rasterio](https://github.com/rasterio/rasterio)、[pyproj](https://github.com/pyproj4/pyproj)、[NumPy](https://numpy.org/)、[PyTorch](https://pytorch.org/)、[Arrow](https://arrow.apache.org/)、[FAISS](https://github.com/facebookresearch/faiss)。参见 [CPU 哈希锁](geo/cpu.lock)和 [Maritime 版本锁](geo/maritime/locks/) |
| 数据库和运行工具 | [PostgreSQL](https://www.postgresql.org/)、[PostGIS](https://postgis.net/)、[umoci](https://github.com/opencontainers/umoci) 使用带摘要的 Ubuntu 软件包。[Milvus](https://github.com/milvus-io/milvus) 2.6.25 以 [OCI 摘要](geo/milvus_image.py) 固定。另见 [uv](scripts/uv.sh)、[Node](scripts/console.sh) 和 [软件包清单](geo/locks/postgres.json) |
| 上游测试输入 | 插值检查读取上游摄取模块自带的 [GDAL 参考样例说明](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/tests/data/README.md)。S2 像素测试调用[官方 Maritime 目录](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime)中的对照程序。未将参考数据或程序复制进仓库 |

本仓只发布适配代码、获取方法和验证资料。运行前请核对各个来源的当前条款。若另行发布模型、影像、软件包、镜像或构建好的 Console，需要单独核对相应的分发要求。
