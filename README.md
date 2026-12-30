# GeoNeMo AMD CPU

[English](README.en.md) · [安装指南](docs/setup.md) · [架构与源码](docs/architecture.md) · [测试结果](docs/validation.md)

在 CPU 上运行 [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo) 的卫星影像检索和船舶检测，无需 CUDA 或 ROCm。

我们在搭载 AMD Ryzen AI Max+ 395 的 Linux 工作站上复现了两个示例。

- **[Clay 影像检索](docs/validation.md#港区相似切片检索)**　从 910 张 Sentinel-2 切片中检索相似影像。FAISS 和 GeoNeMo 在线服务返回的前 14 张切片及其顺序均与官方示例一致。
- **[Maritime 船舶检测](docs/validation.md#maritime-船舶检测)**　在 Sentinel-1 雷达影像和 Sentinel-2 光学影像中定位船舶。我们用离线脚本和 MCP 分别处理同一景光学影像，两次都检出 304 个船舶候选。

## CPU 适配

项目沿用 GeoNeMo 的 REST、MCP、地理知识库（GKB）和原版 Console。影像处理与模型推理都在 CPU 上执行，Radeon 8060S 可以留给本地语言模型。

| 处理步骤 | 上游实现 | CPU 实现 |
|---|---|---|
| 影像解码、坐标转换与重采样 | cuGeo、nvJPEG2000 | [Rasterio、GDAL、pyproj](geo/sentinel.py) 和 [NumPy](geo/kernels.py) |
| 切片编码 | Clay v1.5 GPU 推理 | [PyTorch FP32](geo/embed.py)，复用上游 `ClayEncoder` |
| 离线向量检索 | cuVS | [FAISS `IndexFlatL2`](geo/table.py) 精确检索 |
| 整景船舶检测 | Maritime 远程 GPU 任务 | [本地执行器](geo/maritime/jobs.py)调用 [CircleNet](geo/maritime/s1.py) 或 [AllenAI 检测器](geo/maritime/s2.py) |

在线检索使用 [Milvus CPU FLAT](geo/publish.py)。向量数达到 1,024 条时，上游配置会[切换索引类型](docs/architecture.md#cuda-相关操作如何在-cpu-上运行)。

## 快速开始

这个例子在本地检索洛杉矶港和长滩港的五景 Sentinel-2 影像，无需启动数据库或 Web 服务。

使用 Ubuntu 24.04 x86-64 的普通用户账号，准备好 Python 3.12、Bash、Git、curl、flock 和 sha256sum。首次运行会下载约 8.17 GB 的影像和模型权重，软件依赖另计。

```bash
git clone https://github.com/swooshzq1012/geonemo-amd-cpu.git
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

每行依次为排名、日期、行号、列号和分数。分数越接近 0，切片越相似。完整结果保存在 `local/geo/artifacts/offline.json`。

## 部署与集成

- [启动 GeoNeMo 服务](docs/setup.md#2-启动-geonemo-服务)，导入向量并通过 REST 或 MCP 检索。开发环境默认关闭 REST 认证，请仅监听 `127.0.0.1`。
- [运行 Maritime](docs/setup.md#3-运行-maritime-船舶检测)，准备整景产品和检测权重，导出船舶候选的位置与分数。
- 安装 [GeoNeMo Extensions & Apps](https://github.com/swooshzq1012/geonemo-extensions-apps)，用 Pi Agent 调用模型，在任务中心查看分割掩膜和船舶叠图。

## 许可

原创代码采用 [MIT](LICENSE)。两份改编自 NVIDIA 的推理文件沿用 [Apache-2.0](LICENSES/Apache-2.0.txt)。详见[第三方来源](THIRD_PARTY.md)和[版权声明](NOTICE)。

[常见问题](docs/setup.md#常见问题) · [报告问题](https://github.com/swooshzq1012/geonemo-amd-cpu/issues) · [贡献指南](CONTRIBUTING.md) · [安全说明](SECURITY.md)
