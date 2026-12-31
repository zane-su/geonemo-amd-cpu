<h1 align="center">
  <img src="https://repository-images.githubusercontent.com/1518127213/182574f4-4f9b-4538-907c-72e18ca47c0d" alt="GeoNeMo AMD CPU" width="800">
</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp; | &nbsp;
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="#cpu-适配">CPU 适配</a> ·
  <a href="#maritime-船舶检测">船舶检测</a> ·
  <a href="#部署与集成">部署与集成</a>
</p>

在 AMD CPU 上运行 [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo)，检索卫星影像、检测船舶，无需安装 CUDA 或 ROCm。

我们在搭载 AMD Ryzen AI Max+ 395 的 Linux 工作站上复现了这两个官方示例。如需 Pi Agent 和可视化任务中心，请参阅 [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/README.zh-CN.md)。

**文档** &nbsp; [安装指南](docs/zh-CN/setup.md) · [架构与源码](docs/zh-CN/architecture.md) · [测试结果](docs/zh-CN/validation.md)

## 港区相似切片检索

我们用 Clay v1.5 对长滩港附近的 910 张 Sentinel-2 切片编码，再用左上角的船舶影像检索相似切片。查询图拍摄于 2026 年 10 月 4 日，排名第一的切片来自 10 月 14 日。FAISS 和 GeoNeMo 在线服务返回的[前 14 张切片及其顺序](docs/zh-CN/validation.md#港区相似切片检索)均与官方示例一致。

![Clay 检索报告，左上角为查询图，其余 14 张港区切片按相似度从高到低排列](docs/screenshots/clay-retrieval-zh.png)

*截图来自本机定制的 GKB 报告。切片下方依次标出观测日期、位置和匹配分数。分数越接近 0，两张图越相似。*

## CPU 适配

项目沿用 GeoNeMo 的 REST、MCP、地理知识库（GKB）和原版 Console。影像处理与模型推理都在 CPU 上执行，Radeon 8060S 可以留给本地语言模型。

| 处理步骤 | 上游实现 | CPU 实现 |
|---|---|---|
| 解码、坐标转换与重采样 | [cuGeo](docs/zh-CN/architecture.md#cuda-相关操作如何在-cpu-上运行) | [Rasterio、GDAL、pyproj](geo/sentinel.py) 和 [NumPy](geo/kernels.py) |
| 切片编码 | Clay v1.5 GPU 推理 | [PyTorch FP32](geo/embed.py)，复用上游编码器 |
| 离线向量检索 | cuVS | [FAISS](geo/table.py) 精确检索 |
| 整景船舶检测 | Maritime 远程 GPU 任务 | [本地执行器](geo/maritime/jobs.py)调用 [CircleNet](geo/maritime/s1.py) 或 [AllenAI 检测器](geo/maritime/s2.py) |

GDAL 负责原来由 nvJPEG2000 完成的影像解码。离线检索使用 FAISS 的 `IndexFlatL2`，在线检索使用 [Milvus CPU FLAT](geo/publish.py)。向量数达到 1,024 条时，上游配置会[切换索引类型](docs/zh-CN/architecture.md#cuda-相关操作如何在-cpu-上运行)。

## 快速开始

需要 Pi Agent 和任务中心时，请将基础平台 `v0.1.0` 与 [GeoNeMo Extensions & Apps v0.1.0](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) 配套安装。两者使用同一版 [NVIDIA GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81)。

这个例子在本地检索洛杉矶港和长滩港的五景 Sentinel-2 影像，无需启动数据库或 Web 服务。

使用 Ubuntu 24.04 x86-64 的普通用户账号，准备好 Python 3.12、Bash、Git、curl、flock 和 sha256sum。首次运行会下载约 8.17 GB 的影像和模型权重，软件依赖另计。

```bash
git clone --branch v0.1.0 https://github.com/zane-su/geonemo-amd-cpu.git
cd geonemo-amd-cpu
bash scripts/bootstrap.sh cpu
bash scripts/produce.sh --full
```

脚本先将影像切成 128 × 128 像素的图块，再用 Clay 编码。查询图取自 2026 年 10 月 4 日的 `r7296 c9472`。排除查询图本身后，程序打印 14 条匹配结果。测试机上的前三条如下。

```text
1 2026-10-14 r7040 c9472 -0.0355845
2 2026-10-24 r7296 c9344 -0.0597222
3 2026-10-14 r7040 c9344 -0.0613763
```

每行依次为排名、日期、行号、列号和分数。完整结果保存在 `local/geo/artifacts/offline.json`。

## Maritime 船舶检测

Maritime 在 Sentinel-1 雷达影像和 Sentinel-2 光学影像上定位船舶。对 10 月 24 日的 Sentinel-2 整景影像，[离线推理和 MCP 任务](docs/zh-CN/validation.md#maritime-船舶检测)都得到 **304 个候选**，其中 [93 个位于洛杉矶港和长滩港附近](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/zh-CN/validation.md#4-maritime-与三项案例)。

![Maritime 船舶复核页，左侧显示港区候选分布，右侧放大选中的 000162 号候选](docs/screenshots/maritime-port.png)

*[Maritime 复核页](https://github.com/zane-su/geonemo-extensions-apps/blob/v0.1.0/geoext/maritime/review.html)来自扩展项目。左图黄圈选中的 000162 号候选位于 10 月 4 日查询图覆盖的海域，右图显示该候选在 10 月 24 日影像中的局部细节。*

## 部署与集成

- [启动 GeoNeMo 服务](docs/zh-CN/setup.md#2-启动-geonemo-服务)，导入向量并通过 REST 或 MCP 检索。开发环境默认关闭 REST 认证，请仅监听 `127.0.0.1`。
- [运行 Maritime](docs/zh-CN/setup.md#3-运行-maritime-船舶检测)，准备整景产品和检测权重，导出船舶候选的位置与分数。
- 安装 [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/README.zh-CN.md)，用 Pi Agent 调用模型，在任务中心查看分割掩膜和船舶叠图。

## 许可

Contains modified Copernicus Sentinel data (2026).

原创代码采用 [MIT](LICENSE)。两份改编自 NVIDIA 的推理文件沿用 [Apache-2.0](LICENSES/Apache-2.0.txt)。详见[第三方来源](docs/zh-CN/THIRD_PARTY.md)和[版权声明](NOTICE)。

[常见问题](docs/zh-CN/setup.md#常见问题) · [报告问题](https://github.com/zane-su/geonemo-amd-cpu/issues) · [贡献指南](docs/zh-CN/CONTRIBUTING.md) · [安全说明](docs/zh-CN/SECURITY.md)
