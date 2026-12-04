# M100 P3.0 — 赛后差错驱动：单边大比分与大小球/BTTS同矩阵风险审计

日期：2026-11-17。本文记录的是**已在GitHub实际添加的研究模型诊断层**，而不是8场比赛后直接调高大球概率，也不是任何实盘投注许可。

## 触发原因：欧国联2026-11-16八场复盘

固定原始复盘文件 `data/matches/reviews/m100_chat_postmatch_2026_11_16_001_008_verified.json` 已与欧足联赛果核对，新的只读派生审计保存在 `data/matches/reviews/m100_p30_2026_11_16_goal_shape_postmatch_audit.json`。8场中：

| 观察条件 | 真实场次 |
| --- | ---: |
| 总进球至少3球（大2.5） | 6/8 |
| 双方均进球（BTTS Yes） | 2/8 |
| 大2.5、同时BTTS No | **4/8** |
| 单边进3球以上且另一队零进球 | **4/8** |
| 单边进5球以上且另一队零进球 | 1/8 |

四个典型比分是冰岛3-0卢森堡、瑞士4-0苏格兰、德国5-0荷兰、北马其顿0-3斯洛文尼亚。这说明`总进球多`**不能**简化成`双方都会进球`，也不能机械把比分限制在2-1、2-2。

以上只是已发生比赛的**样本事实**。8场不足以估计新参数、声称某种比分尾部普遍偏低，或训练所谓“自动修复”权重。

## 真正新增的研究算法

新增 `m100_goal_shape_risk.py` 中 `profile_goal_shape(matrix)`，**只接受原本预测得到的非负、有限、概率和为1的比分矩阵**，拒绝形状不完整/非有限/负概率/质量不守恒。

从同一比分矩阵直接累加，输出：

- over2.5 / over3.5 / over4.5 / 总6+、BTTS yes；
- over2.5 + BTTS yes 与 over2.5 + BTTS no 的**严格互斥分割**，并报告大2.5条件下BTTS yes/no比率；
- 单边3+ / 单边5+、主队3+ / 客队3+、任何一队3+；
- 主队净胜3+ / 客队净胜3+；
- 3-0 / 0-3 / 4-0 / 0-4 / 5-0 / 0-5的对应单格概率。

所有概率来自同一比分分布，**不会**从盘口价格、后验赛果、第三方机构预测结论或首发名单中额外推导概率。计算不重新拟合赛季权重，也不修改任何既有胜平负、大小球、比分或亚洲盘的概率。

`m100_engine.analyze` 新增 `goal_shape_risk_audit`：只有完整研究来源/比赛身份/截图门禁允许输出`RESEARCH_ANALYZED`时，才对**真正选中的**比分矩阵（包括可能已选的Dixon-Coles研究版本）计算这一风险。缺少有效赛前来源或截图匹配失败时返回`NOT_AVAILABLE_RESEARCH_BLOCKED`，不泄漏比分概率。

`engine.health()['research_goal_shape_diagnostics']`明确标记非生产、非自动重训和未经独立前瞻验证。

## 已实际执行的测试与尚未完成的验收

本阶段在隔离Python环境**真实执行**了 `python -m unittest test_m100_goal_shape_risk -v`，10个自包含数学测试通过（拆分正确、5-0高进球且BTTS否、1-1可BTTS且不大球、零进球、无效矩阵失败关闭、输入不变、研究禁用上线）。

仓库新增对应 `tests/test_m100_p30_goal_shape_risk.py`、`tests/test_m100_p30_goal_shape_integration.py` 以及 `tests/test_m100_p30_goal_shape_health.py`。**本回合没有在完整私有仓库中运行集成测试/全量原始数据Python回放/Windows实机测试**；不能把隔离的10个测试说成全仓集成验收通过。

下一步仍需在完整Windows仓库运行：

```powershell
python -m unittest discover -s tests -p "test_m100_p30_goal_shape*.py" -v
python -m unittest discover -s tests -p "test_m100_p29_*.py" -v
```

然后在PR #149的独立验收工具通过后执行P2.9 45源体/14,635行/3,657场全量同源多市场历史回放。任何过去旧比赛中不可验证的数据源采集时点不能冒充已证明的真实赛前输入；真正模型升级（概率重训练）必须依赖独立留出数据，并重新验证大/小、BTTS、1X2和亚洲盘的全局一致性。

永久限制：`NO_CALL`，`production_ready=False`，无首发功能，不使用截图赔率，不利用第三方机构预测结论，不依赖GitHub Actions或付费Runner。
