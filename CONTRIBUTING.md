# 参与开发

项目目标是在固定上游版本上清楚地说明和验证 CPU 替换点。新增功能时请列出对应上游模块、输入输出、使用的 CPU 库、可复查的结果和未覆盖的条件。

## 本地检查

```bash
bash scripts/check.sh basic
# 以下检查分别需要 CPU、Services 或 Maritime 环境
bash scripts/check.sh cpu
bash scripts/check.sh services
bash scripts/check.sh maritime
```

如已安装 Ruff，可运行 `ruff check .` 和 `ruff format --check .`。配置见 [ruff.toml](ruff.toml)。耗时的实景检查与单元测试分开，命令见[复现说明](docs/setup.md)。

## 修改上游版本或执行路径

1. 先检查官方接口、输入模式、工具范围和许可声明。将上游源码放在独立检出目录，避免在上游工作树中混入本仓变更。
2. 更新相应版本、文件长度和摘要。说明重新获取或生成的方式。对选定的栅格算子保留独立参照，对检索同时比较排序和分数。
3. 在新的运行目录验证。修改生产器后需要重新生成快照，禁止把旧的测量结果当作新版本结果。对变更的传感器说明是预处理、单块还是整景测试。
4. 更新[架构对照](docs/architecture.md)、[验收记录](docs/validation.md)及相关来源。提交前检查暂存清单。`python3 -B scripts/check_release.py` 可检查当前 Git 索引或解压目录的发布边界。

## 保持仓库独立

- 可复用的 CPU 执行、服务注册、数据契约和回归检查放在这里。新增模型 Pack、Agent 交互、任务中心业务页及专题报告在扩展项目中处理。
- 仅提交有权提供的源码、锁文件、说明及必要的测试摘要。不要提交 `local/`、检出的 `geonemo/`、权重、影像、服务快照、个人网络参数或访问凭据。
- 原创贡献使用 [MIT](LICENSE)。修改改编文件请保留文件头和上游声明，补充主要改动。更多信息见[来源清单](THIRD_PARTY.md)。
