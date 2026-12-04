# M100 P2.5 — 三时期真实历史候选比较的时间隔离门禁

**日期：2026-11-14。性质：有代码的研究层升级；非正式上线、非重新训练。**

## 为什么不能直接继续加大小球/平局权重

11月13–14日聊天复盘的 002–011 场人工首选1X2命中6/10、明确大小盘口4/8；
它们不是M100真实冻结预测，不能当作重新训练目标。
P2.3 既有五大联赛3,657场同场档案还发现6+球概率高估：
xG模型预测9.52%，实际6.54%。看到冰岛0–5、荷兰7–0，
也不能全局增加大球权重，否则可能加重历史失真。

## 本次实际修改

新增 \`scripts/m100_p25_temporal_challenger_gate.py\`：

- 在五大联赛相同比赛、相同实际比分上只比较三个既定候选：
  \`baseline\`（xG）、\`goals_only\`（只用此前真实进球）、
  \`goals_xg_blend_50\`（两个均值固定50:50）。
- 严格用 **2024–25** 的1X2对数损失选候选（次序平局优先baseline），
  绝不使用后期成绩选择训练冠军；再固定候选核查
  **2025–26** 的验证期和 **2026–27截至10月31日** 的第三期。
- 输出各时期及五联赛1X2 log loss / Brier / 第一方向准确率、
  平局预测—实际偏差、O/U 2.5与3.5 Brier、6+ Brier，
  同时对原始baseline做同日配对区间审计。
- 缺失或重复比赛、年份越界、缺联赛/缺候选、概率总和不为1、
  进球尾部与比分矩阵不一致时失败；不允许用部分样本宣布成功。
- 只允许候选在后期两种1X2 proper score均优、按天配对
  的验证区间上界小于0，且各联赛误差无明显恶化时，
  标记“可继续未来验证”；**无论如何都不改正式权重或放开NO_CALL**。

\`scripts/m100_p22_three_model_full_archive_replay.py\` 新增选择性
\`include_p25_temporal_audit=True\`，必须同时开启P2.3同矩阵逐场输出。
\`scripts/m100_p25_full_archive_chronological_replay.py\` 必须先通过
**45份原始Understat源、14,635条历史数据** 的本地哈希/字段完整性门禁，
再用P2.3同场、同日期、同候选的1X2 log loss和Brier重算做交叉核对，
通过后才能保存新报告，原报告不覆盖。

## 已有档案的预先核对（并非新Python完整重跑）

从已保存在仓库的
\`data/matches/m100_p23_tail_reliability_v8_replay_20261112.json\`
读取同一批3,657场的分期汇总，P2.3原版V8算术镜像显示：

| 时间 | 场数 | xG原版1X2 log loss | 只用进球 | 固定50:50 |
|---|---:|---:|---:|---:|
| 2024–25（训练） | 1,673 | **0.99878166** | 1.01341319 | 1.00163286 |
| 2025–26（验证） | 1,693 | **1.01702388** | 1.02609690 | 1.01743527 |
| 2026–27（至10/31） | 291 | **0.99327953** | 1.01290370 | 0.99691373 |

这份现有分期研究摘要的训练冠军是 **baseline**，其他两个候选
在后两期的1X2对数损失仍没有整体超过baseline。
P2.5新Python真实源重跑**尚未执行**，以上不能冒充新的
前瞻校准成功或可上线改善证据。

即使只针对大小球，固定混合候选在部分历史样本O/U Brier
更好，也不能据此替换整套1X2模型，或把赔率收益当作实证。

## 验收方式（Windows离线，不用Actions/首发）

\`\`\`bat
python -m unittest discover -s tests -p "test_m100_p25_temporal_challenger_gate.py" -v
python -m unittest discover -s tests -p "test_m100_p25_full_archive_chronological_replay.py" -v
python scripts/m100_p25_full_archive_chronological_replay.py --data-root data/matches --output data/matches/m100_p25_python_source_verified.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p25_windows_acceptance.json
\`\`\`

本轮隔离测试（使用与现有P2.3验证器兼容的测试替身）11项通过，
并进行了Python语法编译检查；GitHub私有仓库全部回归测试、
新P2.5完整原始源重跑及Windows整体验收**未实际执行**。
已加入两份新测试文件与既有离线验收发现清单，任何跳过/缺失
均不能标记PASS。

## 阶段结论与下一门禁

新的时间隔离研究工具已准备就绪，且已锁定为研究输出。
当前P2.3已有真实分期数据暂不支持替换基础xG；
M100正式权重没有变，赛事类型如国际友谊赛/欧国联
**并不属于此五联赛历史审计的直接验证范围**。
必须获得新的带真实采集时间戳、赛前固定概率包和
无后验污染的前瞻队列，再把1X2、大小球和AH分开做
长样本校准/与市场基线比较。状态：
\`NO_CALL\`、\`production_ready=False\`、不宣称准确率提高。
