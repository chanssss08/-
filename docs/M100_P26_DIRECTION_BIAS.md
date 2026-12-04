# M100 / P2.6 — 1X2 方向偏差、平局与信号间隔审计（研究版）

2026-11-16。此阶段响应历史对话中反复反馈的“主胜方向过密、平局漏判、大小球和盘口结论须一致”。**当前增加的是可验证的诊断与复盘路径，不是已经证明准确率改善的权重重训。**

## 已实际编写的内容

- `scripts/m100_p26_direction_bias_audit.py`：在 P2.5 的五大联赛、三个赛季阶段、三种既定研究模型的**相同赛果和完整 1X2 概率向量**上，统计逐类平均概率、实际发生频率、最高方向选择频率、Top1 命中率、1X2 Log Loss 和 Brier。
- 对每个分期及联赛计算固定的最高概率与第二概率差值区间：`[0,.08)`、`[.08,.20)`、`[.20,1.01)`。少于 30 场的分组只披露样本数，不得报告不可靠的命中率。
- 针对后两期分别检查“主胜概率高估超过 5 个百分点”“平局概率低估超过 5 个百分点”“主胜首选占比相比实际主胜率高超过 10 个百分点”。须两期均触发才显示 `persistent`，**这不是参数更新指令**。
- 计算结果与 P2.5 在每个分期/候选模型的 1X2 Log Loss、Brier、胜平负命中率逐项对账，误差大于 `2e-8` 即阻断；对账源自 P2.5 同一比分矩阵数据。不会从单独的 1X2 比值反过来改写原本进球比分矩阵，不会造成大小球与胜平负重新重复计权。
- `scripts/m100_p22_three_model_full_archive_replay.py` 新增显式 `include_p26_direction_bias` 选项，必须同时启用 P2.5/P2.3，原始数据的 45 个 source body / 14,635 条校验门槛沿用，不允许跳过。
- `scripts/m100_p25_full_archive_chronological_replay.py` 新增 CLI 开关 `--include-p26-bias`，增加 P2.6 与 P2.5 的 fixture ID 哈希、样本量及指标对账，并坚持失败不写输出、不覆盖旧报告。
- 新增两组 Python 回归测试：`tests/test_m100_p26_direction_bias_audit.py` 和 `tests/test_m100_p26_full_archive_direction_replay.py`；Windows 离线验收脚本原本用 `test_*.py` 自动发现新测试，不需要 GitHub Actions。

## 离线运行方式（Windows / Python 标准库）

从完整仓库根目录运行：

```powershell
python -m unittest discover -s tests -p "test_m100_p26_*.py" -v
python scripts/m100_p25_full_archive_chronological_replay.py --data-root data/matches --output data/matches/m100_p26_direction_bias_replay_new.json --include-p26-bias
python scripts/run_offline_acceptance.py --output offline_acceptance_p26_new.json
```

**执行状态：** 新 P2.6 算法在开发会话中完成 Python 编译检查，7 项针对性测试在本地隔离依赖桩环境中通过；这**不等于**完整私有仓库 14 项新增测试、45 源文件 Python 全量回放、Windows 实机离线验收已经通过。尚未重新获取完整原始 source body 做本轮真实 P2.6 重播，也不能给出新的全样本方向准确率。不得将 2026-11 的近几场竞彩复盘混入历史训练样本后再宣称提升。

**永久限制：** 不恢复首发依赖、不使用截图赔率数值、不引用外部预测结论、不要求购买 CI Runner/Actions、不擅自改正式权重、不自动冻结 M100。发布门禁 `NO_CALL`、`production_ready=false`，直到原始输入时点、赛前预测冻结、同样本跨时间段回测、主胜/平局/客胜和大小球/亚盘共同评分、独立 Windows 验收都有可信证据。
