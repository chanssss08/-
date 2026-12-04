# M100 P2.7 — 原始压缩包核验 + Python 全历史回放验收

2026-11-16。此阶段接续 **P2.6 五大联赛 1X2 方向偏差审计**，按照历史要求继续推进 **Windows 独立运行 + ChatGPT 在线维护**，不使用 GitHub Actions，不恢复首发依赖。

## 本次已实际完成的两项工作

**1. 在线仓库的原始文件核验（已执行）。** 经已连接的 GitHub 文件接口，在此会话内分别读取 45 个 `understat_source_archive/*.json.gz` 原始压缩文件，按其 base64 内容还原字节，逐文件重新计算 SHA-256 并对照提交的源清单，同时逐文件核对压缩大小。**45/45 文件哈希及字节大小一致，总压缩字节 3,668,108。** 该过程还对照仓库树、原始源清单与 xG 导入清单的源键、年份及计数；45 组元数据所声称的导入行数合计 14,635。完整证明报告：`data/matches/m100_p27_github_compressed_bytes_audit_20261116.json`。

这个步骤**未进行 gzip 解压重解析**，也没有逐条比较 14,635 行 JSONL 和原始 JSON 里的比分/xG；仓库中原有 P1.6 Python 原始字节门禁可以完成后者。原始 JSONL 的 Git blob 身份为 `5129d0b5e31e11bf983ac123f1440573b61849a0`、大小 6,321,404 字节，该身份由 GitHub 当前仓库树确认，**不是**本次新增的 JSONL 逐行重播结论。

**2. 真正的原始归档回放验收程序（代码已提交，待完整运行）。** 新增 `scripts/m100_p27_archive_acceptance.py`：

- 读取当前 JSONL 并按 Git blob 对象定义重新计算源文件 SHA-1（包含 `blob {size}\\0` 前缀），强制固定到前期 2026-11-12 回测所用的相同字节文件，不允许换数据源后继续报告同一结果。
- 调用 `run_original_source_verified(..., include_p23_tail_audit=True, include_p25_temporal_audit=True, include_p26_direction_bias=True)`。原链式调用包括 **45 个压缩源文件解压、压缩/未压缩 SHA-256、每场比分/进球和 xG 一致性审计**，以及同场次真实 Python 数学回放。不会用压缩包清单代替全量数据审计。
- 对照历史固定 3,854 场评估期结果，3,657 场同场次同样本比较，197 场历史不足排除；按五联赛逐项重算原始场次、有效样本、排除数量，并对照三个赛季段 1,673 / 1,693 / 291 场，不允许凭空减少遗漏的场次。
- 按三种预设候选模型对照历史独立 V8 算法计算的 1X2 Log Loss、Brier、最高方向正确率、比分 Log Loss、O/U 2.5、O/U 3.5、BTTS、6+球 Brier。差异超过预设绝对容差 `5e-5` 即拒绝通过；不允许把 2026-11 几场赛后复盘混入训练。
- 只要本地原始文件、历史样本或指标任何一项不一致，报告必须标为 `P27_ORIGINAL_ARCHIVE_REPLAY_BLOCKED`，返回非零退出码；输出报告使用仅创建模式，拒绝覆盖已经生成的报告。
- 增加 14 项合成回归测试，全部标明不构成真实历史数据复验。原有 `scripts/run_offline_acceptance.py` 会自动发现新增的测试，仍然没有加入任何 CI/GitHub Actions。

## Windows 与 Python 完整执行方式

在实际完整仓库根目录，依次执行：

```powershell
python -m unittest discover -s tests -p "test_m100_p27_*.py" -v

python scripts/m100_p27_archive_acceptance.py --data-root data/matches --output data/matches/m100_p27_original_source_replay_new.json

python scripts/run_offline_acceptance.py --output offline_acceptance_p27_new.json
```

报告中的以下值必须全部真实出现才能称为本轮 **P2.7 Python 原始回放验收通过**：`status=P27_ORIGINAL_45_BODY_14635_ROW_PYTHON_REPLAY_ACCEPTED_RESEARCH_ONLY`、45 原始压缩文件、14,635 导入行、3,657 同场次候选、5 联赛三时段样本全部对账、无指标超容差、`production_ready=false`。

## 不夸大已完成内容

截至这次变更，仅有 GitHub **45/45 压缩源文件**的实际 SHA-256 核验，以及全量 Python 回放程序与合成测试的代码提交。**没有从此会话运行完整私有仓库 Python 14,635 行原始重解压回放，也没有Windows实机测试结果。** 不得说新 3,657 场 Python 回测已通过，也没有证明真实未来赛前可获得的历史 xG，不能自动调整正式权重、声称提高准确率、投注盈利或解除 `NO_CALL` 门禁。

下一顺序是 P2.8 三方向校准验证，再审查盘口和总进球联合评分。历史固定约束继续生效：不用图片里的盘口数值、不引用第三方预测结论、不依赖首发、不使用付费 Runner/Actions。
