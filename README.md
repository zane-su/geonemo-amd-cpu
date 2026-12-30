# GeoNeMo AMD CPU

[English](README.en.md) · [安装指南](docs/setup.md) · [架构与源码](docs/architecture.md) · [测试结果](docs/validation.md)

在 AMD Ryzen AI Max+ 395 上用 CPU 跑 [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) 的两个遥感示例。用 **Clay** 从五景 Sentinel-2 影像中找相似切片，或用 **Maritime** 在整景光学和雷达影像中检测船舶。

这套实现保留了 GeoNeMo 的 REST、MCP、地理知识库（GKB）和参考 Console。影像处理、编码和检测都在 CPU 上运行，集成显卡可以留给本地语言模型。

## 先找一张相似的港区切片

示例覆盖洛杉矶港和长滩港。程序把五景影像切成 910 张大小为 128 × 128 像素的切片，用 Clay v1.5 编码，再从中找出与查询图最相似的 14 张。

在 Ubuntu 24.04 x86_64 上，以普通用户运行。需要系统 Python 3.12、Git、Bash、curl、flock 和 sha256sum。首次运行会下载约 3.01 GB 影像和 5.16 GB 权重，软件依赖另计。

```bash
git clone https://github.com/swooshzq1012/geonemo-amd-cpu.git
cd geonemo-amd-cpu
bash scripts/check.sh basic
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --full
```

只想检查源码时，运行到 `basic` 即可。完整排名保存在 `local/geo/artifacts/offline.json`。用下面的命令查看第一名。

```bash
python3 - <<'PY'
import json
from pathlib import Path

result = json.loads(Path("local/geo/artifacts/offline.json").read_text())
hit = result["matches"][0]
print(hit["date"], hit["chip"], round(hit["score"], 7))
PY
```

在[测试机](docs/validation.md)上，查询图是 2026 年 10 月 4 日的 `r7296 c9472`，第一名为 `2026-10-14 r7040 c9472 -0.0355845`。分数是欧氏距离平方的相反数，越接近零，两张切片越相似。FAISS、本机 MCP 和官方教程给出的前 14 名顺序一致。

## 接下来可以做什么

| 目标 | 入口 |
|---|---|
| 通过 REST 或 MCP 查询 | [启动 Toolkit 和 Milvus](docs/setup.md#2-启动-geonemo-服务)，把同一批向量导入 `s2-sample-amd` |
| 查看船舶候选的位置和数量 | [运行 Maritime](docs/setup.md#3-运行-maritime-船舶检测)。示例光学整景检出 304 个候选，每个候选都有坐标和检测分数 |
| 在网页中查看任务、分割结果或使用 Pi | 同机安装配套项目 [GeoNeMo Extensions & Apps](https://github.com/swooshzq1012/geonemo-extensions-apps) |
| 对照原始实现 | [架构图和源码对照](docs/architecture.md) · [完整测试数据](validation/ryzen-ai-max-395.json) |

## CPU 适配改了哪些部分

| 环节 | CPU 实现 |
|---|---|
| Sentinel-2 读取和重采样 | [Rasterio、GDAL 和 pyproj](geo/sentinel.py) 读取 JPEG2000 窗口并转换坐标。[NumPy](geo/kernels.py) 处理辐射校正和插值，覆盖示例使用的 cuGeo 与 nvJPEG2000 操作 |
| Clay 编码 | [PyTorch CPU FP32](geo/embed.py) 调用上游 `ClayEncoder`，每张切片生成一个 1,024 维向量 |
| 相似度检索 | [PyArrow](geo/table.py) 导出向量表，FAISS 在 CPU 上执行原示例中 cuVS 的精确近邻检索。[在线服务](geo/publish.py) 使用 Milvus CPU FLAT。当前配置适用于少于 1,024 条向量的示例库 |
| 整景船舶检测 | 官方控制器把任务交给[本地执行器](geo/maritime/jobs.py)。[CircleNet](geo/maritime/s1.py) 处理 Sentinel-1 雷达数据，[AllenAI](geo/maritime/s2.py) 处理 Sentinel-2 光学数据 |

## 使用与贡献

遇到安装问题可查阅[常见问题](docs/setup.md#常见问题)，或在 [Issues](https://github.com/swooshzq1012/geonemo-amd-cpu/issues) 中附上系统版本、运行命令和脱敏后的报错。开发环境的 REST 接口未启用身份认证，请保持回环监听。详见[安全说明](SECURITY.md)。

原创代码采用 [MIT](LICENSE)。两份由 NVIDIA 源码改编的推理文件沿用 [Apache-2.0](LICENSES/Apache-2.0.txt)。[版权声明](NOTICE) · [第三方来源](THIRD_PARTY.md) · [贡献指南](CONTRIBUTING.md)
