# 五问审计 — memory-architecture-bias

- 日期：2026-12-04（PST）
- 基线 commit：`a71e65517820`（第 5 条打磨后本地 commit 见文末）
- 方法：所有数字当场跑；命令与输出原文在对应小节；未测量的写「未测量」。
- 机器：本机 CPU 跑，未用 GPU/网络；`python3 scripts/resource-guard.py --check` 先过（exit 0）。

## 0. 项目事实与 README 承诺探测

| README 承诺 | 实测 | 结论 |
|---|---|---|
| `python3 source/verify_p5.py` 报 `0 HIGH / 0 MEDIUM / 4 LOW` | 实跑 `TOTAL: 4 findings (HIGH=0, MEDIUM=0, LOW=4)` | 一致 |
| verify 无需安装依赖 | `source/verify_p5.py:58-62` 只 import `re/sys/collections/pathlib`；本机直接跑通 | 一致 |
| `python benchmarks/bench_reproduce.py` → PASS | 实跑 `RESULT: PASS (0.2s)`，6 项检查全 PASS | 一致（但见第 3 节 manifest 漂移） |
| 测试状态「16 passed, 1 failed」 | 改动前实跑 `1 failed, 16 passed in 1.20s` | 一致（失败项即 README 自述的 15 vs 18 既有不一致） |
| every evidence file carries SHA-256 in `evidence/evidence_manifest.json` | 36 个文件有哈希，但 22 个当前字节与冻结值不符 | **半真**：哈希在，但对不上；README:120 指向的 `benchmarks/README.md` 当时不存在 |
| 18-cell grid 与 `source/tests/test_reproduce_peer.py:58` 断言 15 | 两者都真实存在，README:146 自述为 known inconsistency，CI deselect | 一致（是设计债，不是回归） |

规模（`find ... -name '*.py' | xargs cat | wc -l`）：26 个 py 文件、5,206 行；其中 `source/` 3,629 行（含 tests 216）、`evidence/` 1,500、`benchmarks/` 144。

## 第 1 节 性能提升 100 倍

**基线（实测）**

```bash
$ /usr/bin/time -f 'WALL:%e RSS:%MKB' python3 source/verify_p5.py
WALL:0.19 RSS:14744KB
$ python3 -m cProfile -o /tmp/vp5.prof source/verify_p5.py
45538 function calls in 0.232 seconds
```

热点（`pstats` 按 cumtime）：

```
1  0.166  source/verify_p5.py:1084(main)
1  0.096  source/verify_p5.py:679(check_c7_citation_context)   # 修前行号
50 0.092  source/verify_p5.py:611(_c7_extract_sentence)
```

**瓶颈依据**：`_c7_extract_sentence` 每处理一条 `\cite` 都对 85,282 字符的 `main.tex` 全文跑一次 `[.!?](?:\s|\n)` 扫描。实测 50 次全文扫描 32.8 ms（`timeit`，单次 0.624 ms），占 0.232 s 的 14%。把 `ends` 提到 `check_c7_citation_context` 里算一次，理论上省这 32.8 ms。

**100 倍裁决：不采纳，达不到，且需求不成立。** 进程启动下限实测 `python3 -c pass` 为 0.05–0.06 s（3 次：0.05/0.06/0.06），已超过 0.232 s/100 = 2.3 ms 的 20 倍；即使把重算降到 0，上限也只有约 1.16×（0.232→0.199 s）。这个项目的墙钟由 LLM API 延迟与人工阅读主导，离线校验已是亚秒级，性能不是它的瓶颈。可顺带做的唯一优化（预计算句界，约 −33 ms）记入待办，本轮不改，因为要动 `check_c7_citation_context` 的签名与调用点。

## 第 2 节 删掉一半代码并保留功能

**功能没少的判据**：`python3 -m pytest source/tests -q` → 改动前 `1 failed, 16 passed`；本次加 4 条回归测试后 `1 failed, 20 passed in 1.20s`。失败项为 README:146 记录的既有 15 vs 18 断言，不属本次改动。无测试覆盖的 `run_*` 采集脚本不能在没有 API key 的情况下证明功能保留，因此「删一半」不可验证。

**可安全删除量的实测上界**（AST 扫描全仓 113 个顶层定义，统计零引用）：

```
files 26 LOC 5218 top-level defs 113 zero-ref 7 zero-LOC 164
  GammaMonitorTests 51 (tests, pytest 收集，不能删)
  ConditionRegistryTests 34 (同上)
  CorpusTests 22 (同上)
  SeedLockTests 15 (同上)
  _call_llm 25 source/run_svd_dense_sensitivity.py:55   # 与 _post 重复的旧实现
  _safe_load 13 source/scoring/gamma_monitor.py:37      # 无调用
  qwen_call 4 evidence/scripts/run_p5_external_task_20260809.py:42
```

非测试死代码 42 行 = 0.8%。另按 AST 结构哈希找 ≥8 行的重复函数体：2 组、多出 30 行（`evidence/scripts/analyze_p5.py:10` 与 `analyze_heldout_20260806.py:21` 等）。两者合计 72 行 = 5,218 行的 1.4%。

**裁决：不采纳。** 删一半必须删掉 `source/` 的采集/分析脚本或 `evidence/` 的复算路径，功能面（可复算证据）随之消失；题目第 2 条明确禁止用删功能凑数。可做的清洁量上限 1.4%，收益不足以覆盖改动风险。`_call_llm`/`_safe_load`/`qwen_call` 记入待办，不在本轮删（第 34 条：死代码只提不删）。

## 第 3 节 边界条件与逻辑漏洞

按输入域 / 并发 / 失败注入 / 资源 / 时序 / 权限逐类：

1. **输入域：文档末句无句末标点时，`_c7_extract_sentence` 返回整篇论文（真漏洞，已修）。**
   复现（修前）：

   ```python
   tex = "Alpha one. Beta two. Gamma cite at the very end"
   _c7_extract_sentence(tex, tex.index("cite"))
   # -> 'Alpha one. Beta two. Gamma cite at the very end'   （整篇）
   ```

   原因：`end_idx is None` 分支把 `start` 置 0（`source/verify_p5.py:649` 修前），85 KB 的 `main.tex` 会让「句长 ≥30 词」恒真，末句引用因此总能被判 engaged → C7 对末句引用永久失效（假阴性）。修法：无后继句界时从最后一个句界/前两个句界起算；同时把 docstring 与实现对齐（原 docstring 声称「缩写不作句界」「返回当前+上一句」，实现都没做到）。新增 4 条回归测试 `source/tests/test_verify_p5_c7_extract.py:23-49`，修后 `20 passed, 1 failed`（既有失败不变），`verify_p5.py` 输出仍 `4 LOW` 不变。
2. **输入域：`evidence_manifest.json` 的 22/36 漂移（真问题，已补文档）。**
   实测分类：17 个纯 CRLF（当前字节加回 `\r\n` 后哈希与冻结值逐字相等），5 个 `evidence/scripts/*.py` 内容级差异（比冻结小 4–14 B；`judge_authority_20260806.py:8,61` 可见 `<WORKSPACE>`/`<ARCHIVE_ROOT>` 占位符，符合路径脱敏）。另有 `prereg_freeze_hashes.json` 里的 runbook：即使补 CRLF 仍比冻结少 21 B（6328→6307），即 manifest 冻结后 runbook 内容变过。缺失的 `benchmarks/README.md` 正是 README:120 与 `bench_reproduce.py:77` 承诺的账本 → 已补，见第 5 节。
3. **输入域：`except:` 吞掉损坏的 JSONL（真问题，未修）。** `source/run_meta_analysis.py:50` 的裸 `except: pass` 会把半截/损坏行静默丢掉，证据损坏时给出偏低的 n 而不报错；同文件 183 行 `except Exception: pass` 在 scipy 缺失时把 slope/p 置 NaN，属于可接受的降级。修法（改为计数并打印 skipped 行数）会改变输出，记待办。
4. **失败注入：CI 有真实变异对照。** `.github/workflows/ci.yml:115-150` 注入一个 HIGH（改摘要符号）并要求非零退出；注释记录了「删 refs.bib 只产生 MEDIUM、门仍绿」的旧假绿并已修正。本轮未重跑该 job（需 checkout 干净树），只读核验其判据。
5. **并发：分析脚本写输出非原子**（`json.dump(open(...,'w'))`），并发跑同一脚本会留半截 JSON；但这些都是人工按顺序运行的证据脚本，无并发入口，触发概率低，不修。
6. **资源/时序：** 最大的输入是 `evidence/round4_live.zip`（1080 文件）与 85 KB tex，bench 全程 0.2 s、RSS 15 MB，无上限风险；随机性由 `seed_for` 锁定，`SeedLockTests` 覆盖确定性。
7. **权限：** 无特权操作；离线脚本只读仓库。已查，无命中。

## 第 4 节 无限时间下重审技术方案

**现状最贵的决定**：把 `evidence_manifest.json` 同时当作「冻结封印」和「可编辑清单」，且没有区分「冻结原件」与「冻结后重算的派生件」。代价已经量化：22/36 文件对不上，封印的语义退化为「一部分文件的哈希」，读者必须读一段注释才知道哪些还算数；而那段注释指向的文件当时不存在。

**如果今天重做**：

- `evidence/frozen/`：写一次，CI 门禁要求哈希逐字节相等，任何漂移即红；`evidence/derived/`：可重算产物，记录生成脚本、输入哈希、生成时间，允许漂移但必须能重建。
- manifest 记录每条证据的 `kind`（original/derived）、`frozen_at`、`generator`、`inputs`；CRLF 规范化规则写进 `.gitattributes` 并在 manifest 里记 `normalization: lf`，而不是让哈希对不上。
- `prereg_freeze_hashes.json` 与 manifest 的冻结时点分开记录，runbook 这类「冻结后编辑」的文件显式列入 deviation 记录。

**迁移成本 / 回滚点**：一次性重算 manifest + 目录拆分，约 1–2 人日；回滚 = `git revert` 单次提交，证据文件本身不动。**与第 1/2 节交叉**：该改动不影响性能结论（离线校验仍是亚秒级）；但会让第 2 节的「可删除量」进一步缩小——冻结证据一行都不能删，方向相反，不冲突。**裁决：不采纳本轮实施**（需要作者决定「冻结」的新定义；已把账本补成可执行文档，先把语义讲清）。

## 第 5 节 顶级工程师打磨（只列有判据的差距）

| 项 | 现状证据 | 改法 | 验证 | 本轮 |
|---|---|---|---|---|
| 悬空文档引用 | `README.md:120`、`benchmarks/bench_reproduce.py:77` 指向不存在的 `benchmarks/README.md` | 补该文件，写清 36/22、17 CRLF、5 脱敏、runbook 21 B 的实测账本 | `test -f benchmarks/README.md`；bench 仍 PASS | **已做** |
| 句界提取越界 | `source/verify_p5.py:649`（修前）末句返回整篇 | 从最后句界起算 + docstring 对齐 | 4 条新测试，`20 passed` | **已做** |
| 既有红测试 | `source/tests/test_reproduce_peer.py:56` 断言 15，registry 18；CI deselect | 属研究设计问题（15 是 protocol §1 canonical，3 个 D-*-AU 是扩展；README 的 18-cell 是 v4-flash 网格，两个 18 含义不同），需作者裁决后改断言或拆 `is_canonical` | 改后应能删掉 CI 的 `--deselect` | 待办 |
| 裸 `except` | `source/run_meta_analysis.py:50` | 记录 skipped 行数并在 >0 时打印 | 造一行坏 JSON，断言计数 | 待办 |
| 静态检查 | `ruff check source/` 84 项（I001 19、ISC004 18、RUF100 13…），`ruff --select F,E9` 全过 | 只修 F/E9 已干净；其余风格项不夹带 | `ruff check --select F,E9` | 已核验，不改 |
| 死代码 | `_call_llm` 25 行、`_safe_load` 13 行、`qwen_call` 4 行零引用 | 按第 34 条只记不删 | AST 零引用扫描 | 待办 |

## 收尾

| 条目 | 裁决 | 理由 + 证据 |
|---|---|---|
| 1 性能 ×100 | 不采纳 | 0.232 s 中 14% 是 50 次全文扫描；100× 目标 2.3 ms 低于解释器启动下限 50–60 ms。可做的只有 ~1.16× |
| 2 删一半 | 不采纳 | 非测试死代码仅 42 行（0.8%），加重复 30 行共 1.4%；删一半只能砍复算路径，违反题面约束 2 |
| 3 边界/漏洞 | 采纳（部分修） | 修 1 个真漏洞（末句整篇）+ 补 1 份缺失账本；`except:` 与 runbook 漂移记待办 |
| 4 无限时间重审 | 不采纳实施 | 方案层结论：拆分 frozen/derived；迁移 1–2 人日，需作者定「冻结」语义 |
| 5 打磨 | 采纳（部分） | 悬空引用与句界 bug 已修并测试；既有红测试/裸 except/死代码进待办 |

**未做 / 做不到**：100× 与删一半均无可行路径（上面给了上界）；CI 的 `mutation-control` 未在本机重跑（会写 `/tmp` 且依赖 checkout 干净树，属可读核验）；`run_*` 采集脚本的功能保留无法离线验证（需 API key），故第 2 节只对离线部分下结论。

**最值得先做的一件事**：把 `evidence_manifest.json` 按 frozen/derived 重新冻结（第 4 节），因为 22/36 的漂移已经让「冻结快照」这个卖点名不副实——这是审稿人一眼能查的硬伤，比任何代码清洁都值钱。

## 本次改动

- `source/verify_p5.py`：`_c7_extract_sentence` 末句越界修复 + docstring 与实现对齐（+21/−15 行）。
- `source/tests/test_verify_p5_c7_extract.py`：4 条回归测试（新增）。
- `benchmarks/README.md`：manifest 漂移账本（新增，兑现 README:120 的引用）。
- 验证：`python3 -m pytest source/tests -q` → `1 failed, 20 passed in 1.20s`；失败为既有 15-vs-18；`python3 source/verify_p5.py` → `4 findings (HIGH=0, MEDIUM=0, LOW=4)`；`python3 benchmarks/bench_reproduce.py` → `RESULT: PASS (0.3s)`。
