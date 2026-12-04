# M100 P3.1 — 同源历史比分结构可靠性审计

状态：**研究代码已编写，原始45份压缩来源与3,657场完整Python回放尚未运行；不是正式实盘权重升级**。

## 为什么改

11月16日8场复盘发现四场比赛出现“大2.5且BTTS否”（3-0、4-0、5-0、0-3）。P3.0增加了从同一比分矩阵提取此类事件的能力，但仅能输出概率，**没有验证这种概率在历史相同比赛上的可靠性**。

P3.1解决的是这一数据验收缺口：以固定原始来源/P2.9相同比赛为基础，量化**原始研究模型与只在2024–25训练了1X2截距的P2.9联合矩阵**，到底谁在单边大比分、大小球/双方进球交叉事件上有更好的真实评分，而不是靠赛后8场直接加大大球权重。

## 完整4分类分割（互斥且和为1）

- 大于2.5球且双方进球（Over & BTTS Yes）
- 大于2.5球但一方零封（Over & BTTS No）
- 小于2.5球但双方进球（Under & BTTS Yes，主要为1-1）
- 小于2.5球且至少一方没进球（Under & BTTS No）

另独立评估：单边3+/5+、主队净胜3+、客队净胜3+、大2.5与BTTS概率。

对每一场、同一候选模型的原始与P2.9联合校准比分矩阵分别评分；使用4类多项Brier、4类log-loss和8个二元事件Brier。真实比分只作为评估标签，**不会**用当天比分生成预测、拟合后验截距或重算历史赛前进球率。

## 代码与防错边界

- `scripts/m100_p31_goal_shape_reliability.py`：严格校验8个联合事件、4分类概率、真实比分、同案例/日期/联赛/模型/时段SHA、5个联赛×3时段全部分母；少于50个真实正例时标记稀有事件不稳定；200次固定随机种子、同日比赛成组的描述性配对Bootstrap。
- `scripts/m100_p29_joint_score_matrix.py`：新增默认关闭的 `include_p31_goal_shape`，且只从P2.9**同一对原始/联合961格比分矩阵**获取事件概率，不另造参数和比分。
- `scripts/m100_p22_three_model_full_archive_replay.py`：新增 `include_p31_goal_shape`，必须同时开启P2.3/P2.5/P2.6/P2.8/P2.9等原有同源门禁；默认完全关闭，旧研究输出不变。
- `scripts/m100_p31_full_archive_goal_shape_replay.py`：需要P2.7原始45 gzip、14,635行、SHA1/字节数、3,657历史同一场次V8镜像、P2.9五市场Brier全部一致；复核P3.1大2.5和BTTS Brier与P2.9原始市场评分一致，校验3候选×3历史期×5联赛相同分母。失败生成BLOCKED，绝不覆盖既有报告。
- 研究健康状态 `engine.health()['research_goal_shape_reliability']` 标明全量Python回放和完整仓库集成测试均未完成，生产继续关闭。

## 已实际执行与必须区分的测试

**本轮已在隔离Python 3.13 环境真实运行**16项P3.1纯数学/500场**合成**同场次可靠性测试和10项P3.0合成矩阵测试，26/26通过，三个相关文件的Python `compileall` 通过。该合成样本是人为构造的假日期和比赛，**绝非真实500场球赛**。在该假样本上，联合校准反而使四类Brier由0.6200变差到0.6350；这不是现实历史准确率，只是验证代码不会自动宣传校准提升。该执行记录见 `data/matches/m100_p31_pure_python_synthetic_audit_20261117.json`。

此外已提交P3.1原始来源门禁/文件不可覆盖/市场评分一致性的自动化测试源文件，**但没有在完整仓库运行**。

### 完整Windows原始数据验收

在同步完整私有仓库后，在根目录依次执行：

```powershell
python -m unittest discover -s tests -p "test_m100_p31_*.py" -v

python scripts/m100_p31_full_archive_goal_shape_replay.py --data-root data/matches --output data/matches/m100_p31_goal_shape_full_archive_NEW.json
```

仅当报告状态为 `P31_VERIFIED_45_BODY_GOAL_SHAPE_FOURCLASS_REPLAY_RESEARCH_ONLY` 且严格源/分母/Brier门禁全部通过时，才能称为**已执行历史研究回放**；即便通过也**不代表采集源在当时赛前已可用，更不等于独立未来胜率或可盈利**。

模型不会因为最近8场比分而提高主胜、大球、单边大胜概率；没有首发功能，没有截图赔率数据，没有GitHub Actions和付费Runner。正式门禁维持 `NO_CALL`、`production_ready=False`。下一步是获得完整Windows原始Python执行证据、查明可能的回放失败及历史市场评分，合格后再计划独立前瞻封样验证。


## P3.2 source integrity correction (2026-11-17)

The four-way Over/Under × BTTS partition alone is **not sufficient** to authenticate every goal-shape marginal. An internally inconsistent profile could previously pass four-class unit-mass checks while declaring a 99% chance of a 3+ goal winning margin and only a 70% chance of 3+ total goals. No valid score matrix can produce these probabilities.

The P3.2 invariant in `scripts/m100_p31_goal_shape_reliability.py` additionally requires:

```text
P(one_sided_3plus) <= P(home_wins_by_3plus) + P(away_wins_by_3plus) <= P(over_2_5)
```

The first inequality holds because every 3-0 / 0-3 / 5-0 / 0-5 is a 3+ margin win; the second because both teams cannot win by 3+ simultaneously, and every such win must have 3+ total goals. The sum **may be greater** than `P(one_sided_3plus)`: a 4-1 score has BTTS Yes and a 3-goal margin. Numerical tolerance is 2e-8, matching 9-decimal cached event projections. This is a **validation constraint**, not a new probability adjustment.

Four repository regression methods were added: false excessive 3+ margins, false zero large-margin despite one-sided blowouts, a valid 4-1-type margin scenario, and a corrupt profile inside the matched-fixture scoring cohort.

Actual isolated local Python 3.13.5 verification: on a manually reconstructed copy of the relevant P3.1 pure module, six focused test methods passed (reproduction/fix, 500 synthetic fixtures, valid 4-1 case, 250 independently generated Poisson score matrices, 75 random normalized score matrices); `compileall` also succeeded. The isolated copy was **not byte-identical to the full GitHub repository file**, and the 325 random matrices and 500 fixtures were **synthetic**, not original historical matches. Complete repository unit tests, 45 gzip source bodies, 14,635 xG rows, and 3,657 real-case Python replay remain unexecuted in this environment.

P3.2 retains `NO_CALL` and `production_ready=False`. Nothing changes the predictive score matrix, trained weights, official selections, or bookmaker quotes; there is still no source-time-attested future test.
