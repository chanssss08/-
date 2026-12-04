# M100 P3.7 — 五大联赛 / 三时段加权评分一致性与不确定性验收

日期：2026-11-18。紧接 P3.6；**主分支已提交代码变更，尚未在当前 main 重跑所有原始来源历史案例**。

## 修复背景

P3.6 检查了 3,657 场、3 个模型、3 个时段和 5 个联赛的真实结果标签守恒，也验证了每层 proper score 的有限性、数学边界与原始/联合差值。不过先前一个伪造报告仍可能同时具备合法的分母及标签，**却给某个联赛写入错误的 Brier 评分、预测平均值，或为总体汇总写入不符合加权算术的均值**，而 P3.4/P3.6 不能阻止其通过。

P3.7 在数据来源验收中增加跨层汇总：同一候选模型的每一项评分及事件平均预测概率，都必须满足「联赛加权→赛季总计加权→总体」；只允许原程序将数值四舍五入到8位小数产生的误差 4e-8。全程只做验收，绝不为了匹配数据修改历史预测。

## 已提交的修改

- 新增 `scripts/m100_p37_aggregate_reliability.py`，检查 8 类进球联合事件对应的 Brier 及4分类 Brier/log-loss 的跨层加权均值；同样检查原始/联合两个版本的事件平均预测概率。
- 读取每个时段的 `paired_calendar_day_uncertainty`，要求 200 次抽样、固定种子、真实的按日配对标志、仅描述性而非独立前瞻显著性标志；置信区间上下限必须有限、按序且在合法损失差值界内。
- 在 `scripts/m100_p36_receipt_integrity.py` 最后挂入 P3.7 验证，继而由 `scripts/m100_p34_source_replay_gate.py` 现有真实子进程离线验收自动执行。任一指标不一致，产生具体 `p37_...` 阻断原因，不得写入成功结论。
- 新增 `tests/test_m100_p37_aggregate_reliability.py` 10项测试；扩展 P3.6 伪源测试样本以包含真实报告 schema 的按日抽样记录；P3.4集成测试新增2项畸形报告拦截。

## 实际验证边界

本次隔离 **Python 3.13.5** 环境运行了新增 P3.7 文件对应的 **10/10 项合成测试（通过），并对脚本与测试执行 compileall（通过）**。本地实测的两个文件与 GitHub 已提交文件的 Git blob SHA 均匹配：

- `scripts/m100_p37_aggregate_reliability.py`: `34db3445d5ce3dbede2fabb8be699b4db7253871`
- `tests/test_m100_p37_aggregate_reliability.py`: `d405060428ea28190eb6ba4de6f91c6749feb7ee`

P3.6/P3.4 的**新增集成测试已提交但尚未在完整私有仓库运行**；历史独立 PR149 Windows 45-gzip、14,635行、3,657例 P2.9 来源回放通过的证据仍有效，但不能冒充当前 main 的 P3.1 重新运行。之前的 50 场前瞻登记仅 34 场有可用原始冻结预测，剩余16场不允许后补。

## 后续本地验收（不用 GitHub Actions）

在完整 Windows 仓库和原始文件可用时运行，报告名不得覆盖旧数据：

```powershell
python -m unittest discover -s tests -p "test_m100_p37_*.py" -v
python -m unittest discover -s tests -p "test_m100_p36_*.py" -v
python -m unittest discover -s tests -p "test_m100_p34_*.py" -v
python scripts/run_offline_acceptance.py --p31-full-replay --output data/matches/m100_p37_full_acceptance_NEW.json --p31-output data/matches/m100_p37_p31_source_NEW.json
```

当前代码验证的仅是回放报告的守恒与一致性，并不验证原始比赛数据在开球前的可访问性，不是提升比赛方向准确率的证据。生产参数、首发功能、赔率来源政策均未改变；维持 `production_ready=False` / `selection_recommendation=NO_CALL`，不将 M100 标记为已冻结。

下一实际优先级：当前 main 原始 P3.1 完整来源回放、真实源时间门禁、独立前瞻未看样本的评分对账。无原始证据则保持阻断，不以合成测试替代。
