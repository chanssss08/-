# M100 P4.0：同一比分矩阵的大小球四分之一盘校验（2026-11-19）

## 阶段目标与边界

本阶段承接 P3.9 的研究评分：完善原先对胜平负、大小2.5、双方进球及亚洲让球的联合审计，新增对大小球**整数/半球/四分之一球**盘口的独立、严格五类结算与概率评分；例如 2.75 与 3.25 两条盘口，不将大球偏好误当作整盘赢钱，也不重复加权 `1X2`、BTTS、大2.5和亚盘。

**重要：不是历史3,657场新回放，也没有更改正式模型权重。** 所有概率评分必须来自在开球前真正保留的同一比分矩阵。缺少冻结矩阵时只能审计已结束比赛对应盘口的数学结算，不能计算模型Brier、累计ROI或宣传预测准确率提升。

## 实际提交的功能

- `scripts/m100_p40_total_line_replay.py`
  - `settle_total(goals, side, line)`：严格0.25球最小单位，支持大小2.0、2.25、2.5、2.75、3.0、3.25、3.5等参考线，季度盘自动拆分两半；返回赢/赢半/走/输半/输。
  - `grade_total_lines(grid, home, away, total_lines=...)`：同一比分矩阵严格归一化，分别累加五类盘口结算概率、计算对应五类Brier；校验大小方向完全互补与单场单位概率守恒。
  - `grade_all_markets(...)`：不改变P3.9源预测，联合给出P3.9的胜平负、盘口净胜、0-0、单边3+与本阶段大小四分之一盘；标记跨市场指标相关，不允许把多个Brier直接求和作为独立优劣权重。
- `tests/test_m100_p40_total_line_replay.py`：10项数学与合成矩阵回归，包括对3总进球时大2.75赢半、小2.75输半、大3.25输半、小3.25赢半，0-0以及4-0边界、概率和为1与异常值拒绝。
- `tests/test_m100_p40_engine_parity.py`：2项跨实现兼容性测试，核对原有 `m100_engine.settlement_projection` 与新P4.0模块在多种盘口和随机比分矩阵上的每一种结算概率完全一致，避免仓库出现两套互相矛盾的大小球规则。
- `data/matches/m100_p40_brazil_quarter_total_settlement_20261119.json`：从已核实的11月19日巴甲001-004原赛果重新计算2.5、2.75、3.0、3.25示例盘口结算，记录来源原复盘SHA及边界，不把示例盘口视为真实交易、同一博彩公司报价或正式赛前推荐。

## 实际计算的真实比分对应盘口

| 编号 | 比分 | 大2.5 | 大2.75 | 大3.25 | 说明 |
|---|---|---|---|---|---|
| 001 | 0-1 | 输 | 输 | 未列 | 只有1球 |
| 002 | 2-1 | 赢 | 未列 | 输半 | 正好3球，小3.25赢半 |
| 003 | 4-0 | 赢 | 赢 | 未列 | 4球，但赛前没有大2.5明确主推 |
| 004 | 0-0 | 输 | 输 | 未列 | 小2.75赢 |

这只是结果结算，不是盘口回测盈利。

## 实测情况

在当前隔离 Python 环境，**P4.0新增源文件与两份测试文件字节SHA均与提交GitHub版本一致**，对 `m100_p40_total_line_replay.py` 实测10项，对旧引擎 `settlement_projection` 和 `backtest_asian_handicap.py` 的抽取同实现做兼容性2项，共 **12/12** 通过；`compileall`通过。

隔离测试对P3.9的评分入口和旧引擎依赖使用受控本地实现（非完整仓库、非全部源码运行）。GitHub上的兼容性测试源文件已提交，**但未在完整主分支执行**。它们不能替代真实历史数据入库、原始发布时间认证、完整仓库离线验收或独立前瞻测评。

源码/测试 Git blob SHA：
- `scripts/m100_p40_total_line_replay.py`: `07fee0fb972f5a042f71dd931e61ff6f3ca8fd84`
- `tests/test_m100_p40_total_line_replay.py`: `693d5f1d7d367556f0d81f8828eaa3a9b31b8282`
- `tests/test_m100_p40_engine_parity.py`: `afbc69fdb48c8998ec71829e28e0c224d46152a8`

## Windows完整仓库验证入口

```powershell
python -m unittest discover -s tests -p "test_m100_p40_*.py" -v
python scripts/run_offline_acceptance.py --p31-full-replay --output data/matches/m100_p40_main_acceptance_NEW.json --p31-output data/matches/m100_p40_original_p31_NEW.json
```

当前真正阻断后续校准的仍是：1）当前main的45 gzip→14,635行→3,657场完整源回放未重新运行，2）历史xG数据开赛前发布时间未获外部认证，3）前瞻冻结记录50场中缺16场不可事后补充。此阶段不会伪称完成M100冻结。

**生产：`production_ready=False`，`selection_recommendation=NO_CALL`。** 不恢复首发功能、不依据截图赔率采集数据、不以第三方机构的预测结论替代模型。
