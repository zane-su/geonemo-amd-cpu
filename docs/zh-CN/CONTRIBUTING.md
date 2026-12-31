# 贡献指南

[English](../../CONTRIBUTING.md) | **简体中文**

欢迎提交可复现的 CPU 适配和测试。处理性能或数值问题时，最有用的材料是一个小输入、对应的上游实现，以及两边输出的差别。

## 选择项目

- 影像读取、Clay 编码、向量检索、平台服务和 Maritime 执行器在这里维护。
- 新模型、样本质量、Pi 和任务页面请提交到 [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/README.zh-CN.md)。
- 报告问题请用 [Issues](https://github.com/zane-su/geonemo-amd-cpu/issues)。涉及密钥、用户数据或权限的问题请先看[安全说明](SECURITY.md)。

## 测试改动

```bash
bash scripts/check.sh basic
# 装好对应组件后，选择受影响的测试
bash scripts/check.sh cpu
bash scripts/check.sh services
bash scripts/check.sh maritime
```

实景测试和资源需求见[安装指南](setup.md)。已安装 Ruff 时，可按 [ruff.toml](../../ruff.toml) 运行 `ruff check .` 和 `ruff format --check .`。

## 提交前

1. 在变更说明中列出涉及的上游模块、CPU 库、输入、预期结果和实测值。改动检测器时，注明测了预处理、单个切块还是整景。
2. 升级依赖时，更新来源、版本、文件长度和摘要。改动编码或分片程序时，在独立目录重新生成数据。栅格处理应保留独立参照，检索同时比较排名和分数。
3. 同步更新[架构](architecture.md)、[测试记录](validation.md)与[组件来源](THIRD_PARTY.md)。运行 `git diff --cached --check` 和 `python3 -B scripts/check_release.py` 核对暂存文件。
4. 检查提交范围。模型、原始影像、数据库、网络配置和凭据留在本机，`local/` 和 `geonemo/` 已列入忽略清单。

更新 README 截图时，先检查画面中有无个人信息、任务编号、路径或凭据。将审核过的 PNG 放入 `docs/screenshots/`，在仓库根目录运行 `LC_ALL=C sha256sum docs/screenshots/*.png > docs/screenshots.sha256`，再检查暂存内容。

原创贡献采用 [MIT](../../LICENSE)。修改上游改编文件时，请保留文件头和上游声明，并说明主要改动。
