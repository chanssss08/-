# M100 P3.5 — 恢复已验证的真实Python回放证据，并修复main的来源验收阻断

**日期：**2026-11-17。**范围：**只修真实P2.2/P2.3源校验和已核对测试问题；不改比赛预测、xG权重、大小球阈值或生产门禁。

## 一、纠正此前状态报告的遗漏

在独立Codex Windows验证分支 [PR #149](https://github.com/chanssss08/M99-6-Football--Analysis/pull/149) 上，**P2.9完整原始数据Python回放实际上已经成功运行**（并非从未运行）。该工作使用Windows Python **3.12.14**、从完整已核对源对象还原的快照；真实45个gzip源体、Understat **14,635**条JSONL行，**3,657**场同场次联合比分与五市场研究校验。该阶段没有使用GitHub Actions和付费runner。

本轮不仅查阅文字，还读取PR149 `validation/pr149_followup_20261116_evidence.json` 证据中 gzip+base64封装的原始子进程记录，独立解码确认：

| 证据 | 实际值 |
| --- | --- |
| `integrated-retry1.returncode.txt` | `0` |
| `retry-integrated-child-0.stdout.txt` | `1631\ndiscovery_errors: []` |
| `retry-integrated-children.json` | 四个子过程（测试发现、编译、完整单测、原始P29回放）返回码均 `0` |
| `retry-integrated-child-3.stdout.txt` | `P29_ORIGINAL_SOURCE_VERIFIED_FIVE_MARKETS_JOINT_RESEARCH_ONLY`，`production_ready:false`，`NO_CALL` |

PR149跟进报告记录 **1,631项单元测试全通过，0失败、0错误、0跳过**，原P29子进程返回0，并在研究意义上验收完整原始来源。同一份证据还保存第一次部分测试失败的报告；最终成功**不是**删除历史失败记录，而是纠正测试装配和P22遗漏字段并重新运行。主分支此前多次答复“原始3,657场Python回放从未执行”不准确；准确状态是**历史P29已在PR149验证快照实际运行成功，当前main与P3.1的新全回放并未分别重新运行**。

这并不证明原始历史xG源在各场比赛开球前实际可用，更不证明赛前博彩预测准确率/盈利或生产可用。

## 二、本阶段真实代码修复（main原有的阻断）

通过本轮查看最新main代码确认仍存在P2.2 `scorecards[candidate] = {}`：P2.3/P2.9原始同场次校验需要的 `matches` 未写入。PR149实际Windows回放的初次失败原因正是 `p22_p23_matched_candidate_denominator_mismatch`。

**已提交：**

- `scripts/m100_p22_three_model_full_archive_replay.py`：由已经识别为同场次的真实完成案例 `len(complete_cases)` 给3个预声明模型的 `scorecards[candidate]['matches']` 补充数据口径；不改变一项预测概率、历史赛果或评分公式。
- `scripts/m100_p23_reliability_tail_audit.py`：计算联赛指标前核对所有3个固定赛季期是否存在足够样本；缺期明确失败，不能把后续的联赛子群错误伪装成另一类问题。
- `tests/test_m100_p22_three_model_full_archive_replay.py`：对3个模型逐一断言分母等于真实匹配案例。
- 从真实Windows整仓测试通过的PR149复制**9份明确经审查的测试修复**：合成赛程避免同队同一开球时间重复比赛、亚洲盘口-1.25一球胜的半输结算、复盘中错误的陈旧字段断言、16场缺原始赛前预测的当前档案不可误称完整、补充合成六杯复盘缺失`match_count`而仍拒绝历史缺失原始文件、模型不同错误类型预期、Bootstrap测试参数去重、Windows文本模式CRLF原始字节SHA、P2.8合成测试使用合成期内正确分母。九个文件的Git Blob SHA已经逐一与PR149通过整仓测试时的文件验证完全一致。

这些源/测试是已被之前PR149 Windows验证覆盖的代码变更；本阶段**未将当前main新增P3.0-P3.4全部代码重新装入同一Windows快照运行**，不可声称当前主分支全仓也已成功。PR149仍为草稿，其后续P2.10-P2.12研究修改也**不与此次补丁一起合并**，以避免大量冲突和未经复验的改变。

## 三、独立核查当前main“50登记/34原始预测”缺口

直接读取main `data/matches/m100_forward_freeze_registry.json` 全部登记运行，去重后得**50场**，而 `data/matches/m100_durable_frozen_forecasts_index.json` 对应原始已冻结预测只有**34场**，缺口**16场**；这16场不能靠事后填值，也不能把34场结果外推为50场的整体正式准确率。上述独立源SHA和计数保存于 `validation/m100_p35_recovered_pr149_windows_p29_evidence_20261117.json`。

## 四、实际执行边界及下一项验收

**本回合真实验证**：解码核对PR149历史Windows进程返回码及P29成功状态；程序化读取当前main的50/34档案并检查16缺口；比对从PR149移植的九份测试文件与其历史通过版本的Git Blob SHA。P2.2/P2.3新修改与P3.0-P3.4共存的**当前main整仓测试及新P3.1 3,657场联合目标回放尚未执行**。

在可用完整GitHub/Windows源快照的环境，针对当前main重新执行：

```powershell
python scripts/run_offline_acceptance.py --p31-full-replay --output data/matches/m100_p35_main_acceptance_NEW.json --p31-output data/matches/m100_p35_main_p31_full_source_NEW.json
```

不能使用旧报告名覆盖旧数据；当前离线入口本身会阻断任一测试失败或源不一致。**P29历史完整回放成功不等于P31新四分类历史正确性已经通过**。生产继续`NO_CALL` / `production_ready=False`，依旧无首发、截图赔率或第三方预测结论，也无付费GitHub Actions。
