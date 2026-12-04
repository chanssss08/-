# M100 P3.9 — 巴甲四场复盘落地：分离赛果、大小球、单边大比分与亚洲盘结算

日期：2026-11-19。范围：研究层审计代码及先前巴甲001—004聊天预测的独立再核算；不更改生产预测引擎、实时权重、首发模块或盘口价格。

## 一、本阶段实际更新

1. `scripts/m100_p39_joint_market_replay.py`：从**同一份输入的赛前比分矩阵**计算并评分1X2、大小2.5、双方进球、0-0、总进球4+、单边3+、主队/客队净胜2+；对指定亚洲盘口采用完整的季度盘拆分结算（赢、赢半、走盘、输半、输），计算五类结算结果的Brier评分。矩阵缺失、非法概率、概率总和不为1、非0.25步进盘口、非法赛果或重复盘口均阻断，不会用赛后xG伪造赛前矩阵。
2. `scripts/m100_p39_chat_recap_recheck.py`：固定读取11月19日巴甲四场聊天赛后复盘JSON、校验Git blob SHA为`2ac19a41dce6019fa6585fa2248ae0c0c8dfa9db`，重新计算真实赛果、1X2主方向、明确大小球、参考比分和亚洲盘结算；发现篡改或声称存在已认证赛前预测记录均拒绝。
3. `tests/test_m100_p39_joint_market_replay.py`及`tests/test_m100_p39_chat_recap_recheck.py`：分别9项及6项回归测试，包含四场实际比分对应的半赢、半输、走盘、深盘输盘等数学边界及50组随机正规化合成比分矩阵。
4. `data/matches/m100_p39_brazil_four_match_independent_grade_20261119.json`：本轮直接重新读取GitHub上旧复盘档案并**独立以JavaScript核算四场**，已提交统计报告和源SHA。这个报告是*已有真实赛果与聊天文本的审计*，不宣称运行已冻结的概率模型。

## 二、实际复核得到的结论（旧比赛四场，不是独立前瞻测试）

| 比赛 | 最终比分 | 最后赛前主方向 | 主方向正确? | 明确大2.5? | 参考亚洲盘结算 |
|---|---|---|---|---|---|
| 001 科里蒂巴—桑托斯 | 0-1 | 客 | 是 | 否 | 桑托斯-0.25赢 |
| 002 弗拉门戈—巴拉纳竞技 | 2-1 | 主 | 是 | 是 | 弗拉门戈-1.5/-1.75均输 |
| 003 科林蒂安—博塔弗戈 | 4-0 | 主 | 是 | 无明确大/小二元判断（“2–3球”区间失败） | 科林蒂安-0.5赢 |
| 004 格雷米奥—巴伊亚 | 0-0 | 主略优、但措辞模糊且防平 | 否；防平覆盖 | 否 | 主平手走盘，主-0.25输半 |

精确统计：赛果主方向3/4、明确大2.5倾向1/3、参考比分1/4。004先前迭代曾以“平”优先，最后一轮文字模糊，不可事后任选有利版本；保留`ambiguous_primary_wording=1`。002主胜正确**不能**当作-1.5让胜成功。003不可为了提高大小球胜率，将模糊“2—3球”自动当成大2.5或小2.5。

## 三、数据边界及验收

- 此次真实计算并上传的，是针对已归档**聊天文字与赛果的后验方向审计**。聊天记录未包含能独立核验赛前存在的完整概率比分矩阵，故四场正式1X2、大小球及亚洲盘概率Brier样本数量均为**0**，不能声称新模型准确率提高。
- 测试已在隔离Python运行环境对本阶段算法等价实现真实执行：**15项通过**，`compileall`通过。已提交源码后**完整GitHub主分支全仓单测仍未重新运行**，所以不声称全仓已验证。GitHub未触发付费Actions。
- 正式M100的原始45份gzip、14,635行、3,657场在当前`main`上的P3.1全源回放仍需执行；旧Windows P2.9成功历史不等于新回放；50场登记中只有34场具原始冻结赛前预测，缺少的16场不可从赛后信息补造。

## 四、Windows单独验收入口

完整仓库根目录（不依赖GitHub Actions）：

```powershell
python -m unittest discover -s tests -p "test_m100_p39_*.py" -v
python scripts/m100_p39_chat_recap_recheck.py --output data/matches/m100_p39_chat_recheck_WINDOWS_NEW.json
python scripts/run_offline_acceptance.py --p31-full-replay --output data/matches/m100_p39_full_gate_WINDOWS_NEW.json --p31-output data/matches/m100_p39_original_p31_WINDOWS_NEW.json
```

同一份赛前冻结比分矩阵可以通过下列Python研究接口评分；**不能用现在算出的矩阵代替之前未保存的赛前预测**：

```python
from scripts.m100_p39_joint_market_replay import grade_joint_matrix
# original_grid: independently preserved pre-kickoff probability matrix (sum=1)
scores = grade_joint_matrix(original_grid, home_goals, away_goals,
    asian_lines=(("H", -0.25), ("H", -1.5)))
# returns 1X2, BTTS, O/U, 0-0, multi-goal tail and Asian settlement Brier.
```

所有阶段继续遵守：不依赖首发、不读取截图赔率、不采用第三方预测结论、不为了近期四场结果直接调权。生产仍为`production_ready=False`、`selection_recommendation=NO_CALL`；**M100尚未冻结**。
