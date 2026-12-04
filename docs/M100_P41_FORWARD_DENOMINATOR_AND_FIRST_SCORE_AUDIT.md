# M100 P4.1 — 修复前瞻样本分母错误并核算原始冻结预测（2026-11-19）

## 本阶段已经完成的真实工作

本阶段不是“再增加一套预测规则”，而是**实际重新读取当前GitHub主分支四份档案**：

- `m100_forward_freeze_registry.json`：声明的所有冻结运行及其比赛清单；
- `m100_durable_frozen_forecasts_index.json`：找到原始冻结预测索引的比赛；
- `m100_forward_first_confirmed_scores.json`：已经配对到真实赛果的第一批原预测概率与赛后评分；
- `m100_forward_pending_lifecycle.json`：现有状态机中的已评分、待补数据比赛。

本回合通过接入GitHub工具的JavaScript，对**全部15份第一批研究结果**重新计算胜平负方向、三分类Brier、log-loss，并逐项核对原有记录数值与归属；发现 **0处数值冲突**。对全部50场登记、34份已有冻结索引、15份第一批评分的比赛ID、最早run、预报时钟与生命周期交叉核对，也发现 **0处关联冲突**。注意：没有在此轮解压或重检压缩的原始预测字节，也没有重新向ESPN请求比赛原始赛果。

## 真正的样本分母：50 / 34 / 15，不能只报告15场

| 层次 | 原始数量 | 精确含义 |
|---|---:|---|
| 前瞻登记全部唯一比赛 | 50 | 15个研究冻结运行去重后 |
| 具原始冻结预测**索引** | 34 | 其中16场缺失原始预测索引，绝不允许赛后补造 |
| 已配对第一份原预测与结果的内部研究案例 | 15 | 此外还有19场具冻结索引但缺这份首期赛后评分参考 |

现有生命周期报告的 `registered_distinct_fixtures=34` 是被**选择纳入生命周期**的34场，并非原冻结登记的全量50场。P4.1今后严格同时展示所有50场与已选34场，避免缩小分母造成虚高覆盖率。

研究配对覆盖率：**15/50 = 30%**，而不是只取 `15/34=44.1%` 后宣传“即将完成”。

## 已有15份原始三分类概率记录的实际评分（不具生产效力）

- 主方向 **7/15 = 46.67%**。
- 三分类Brier均值 **0.63517064**。
- log-loss均值 **1.05359415**。
- 均匀分配1/3—1/3—1/3仅是计算参照，Brier=0.66666667、log-loss=1.09861229；不是经过认证的博彩市场基准，也不能以微小的差异宣称未来预测有效。
- 分赛区第一批记录：英超3场1中；西甲2场1中；法甲2场1中；德甲4场1中；意甲4场3中。每组样本太小，不能据此提高意甲权重或删除德甲模型。

此研究子样本的赛果可得性本身有选择偏差，外部数据源身份与赛前时间戳未独立证明，**不能称为正式M100准确率或有效前瞻回测**。

## 实际代码与接入

1. 新增 `scripts/m100_p41_forward_evidence_gate.py`：
   - 以源 Git blob SHA 固定四份原报告；
   - 核对最早的原始冻结run归属，内部保存时钟必须早于开球，**但这不能代替外部独立时间认证**；
   - 再验三分类概率、比分方向、Brier、log-loss，兼容合法的6位小数概率舍入误差，**禁止改写原预测概率**；
   - 原始冻结缺失直接列出比赛ID，不能从赛后结果中重建；
   - 即使数学与索引校验全部通过，仍返回研究状态与生产 `NO_CALL`。
2. 修改 `scripts/run_offline_acceptance.py`，新增可选的 `--p41-forward-evidence` 和 `--p41-output`。在已有仓库测试与生产门禁检查通过后才运行P4.1，且不允许覆盖主报告或P3.1独立报告；P4.1失败则整体离线验收失败。P4.1技术校验通过**不会打开生产门禁**。
3. 新增 `tests/test_m100_p41_forward_evidence_gate.py` 11项合成样本测试；
4. 新增 `tests/test_m100_p41_offline_integration.py` 5项隔离驱动测试；
5. 新增 `data/matches/m100_p41_forward_50_34_15_coverage_reaudit_20261119.json`，保存本轮真实读取并复算的15场摘要、分母、精确缺失ID与来源SHA。

**实测边界**：GitHub代码、两套测试均已提交；本轮通过连接器实际运行的是JavaScript独立审计，而不是GitHub仓库完整Python测试。16项已提交的Python测试和全仓单测尚未实际运行，不宣称“15/15已通过”。

## Windows离线验收命令

从完整Windows仓库根目录运行，不启用GitHub Actions：

```powershell
python -m unittest discover -s tests -p "test_m100_p41_*.py" -v
python scripts/m100_p41_forward_evidence_gate.py --output data/matches/m100_p41_forward_WINDOWS_NEW.json
python scripts/run_offline_acceptance.py --p41-forward-evidence --p41-output data/matches/m100_p41_forward_DRIVER_NEW.json --p31-full-replay --output data/matches/m100_p41_parent_WINDOWS_NEW.json --p31-output data/matches/m100_p41_p31_original_WINDOWS_NEW.json
```

在P4.1数学与源身份一致性检查通过、P3.1原始gzip回放也通过之前，不能提高生产权重、替换模型或计算真实投注收益。最终M100冻结还需：历史原始供应商的开赛前时间认证、完整真实外部结果证据、预先声明且**未被使用过**的前瞻样本。

保持既定约束：不依赖首发、不使用截图赔率、不引用第三方预测结论、不依赖付费Actions。生产 `production_ready=False` / `selection_recommendation=NO_CALL`。
