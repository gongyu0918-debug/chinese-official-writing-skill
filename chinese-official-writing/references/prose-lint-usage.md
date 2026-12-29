# 脚本工具使用指南（计数、扫描、定位与精确替换）

供实测篇幅、扫描、定位或精确替换（DOCX 见 `format-gbt9704.md`，报表见 `table-and-data.md` `scripts/tabular_check.py`）。Python 3.9+ 标准库，加 `-B`。脚本输出不入回复；异常经 `scripts/_cli_errors.py` 映中文码（默认 `0` 正常/`1` 待修：`prose_lint.py` 需 `--strict`、`draft_length.py` 需 `--fail-on-violation` 或 `--trial` 未过/`2` 输入错，限 10 MB），受限人工降级。

---

## 一、字数统计与合并核验（`scripts/draft_length.py`）

硬限字或合并核验优先 `-` 走 UTF-8 stdin（文件传路径）。默认计全非空白字符（纯汉字 `--count-mode cjk`，DOCX 跳隐藏字，`--include-hidden` 计入）；模式：`draft-body`、`gap-note-allowed`（`--count-scope full` 计全回复）、`review-only` 及 `--trial`。
- **零落盘核验（`--bundle-stdin`）**（禁手写 `len()`/`re.sub`；改后最多复扫 1 次）：
```text
python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --bundle-stdin
```
  - stdin JSON：`{"draft":"成稿","source":"材料(可选)","min_chars":下限,"max_chars":上限,"public":false}`（公开 `"public":true`；样稿设 `"trial":true` 默认切 `gap-note-allowed` 且 `"draft"` 末须带 `\n\n文后提示：本稿为拟生成稿件。`，勿同传 `"delivery_mode":"draft-body"`；含表 `"allow_markdown":true`；界限退 `1` 需 CLI 加 `--fail-on-violation`，扫描项见 `review_candidates`）。单稿用 `--scan --delivery-mode draft-body --min-chars <下限> --max-chars <上限> --fail-on-violation -`（`--outline` 看段占比）。

## 二、机械风险、冷审排雷与脱敏（`scripts/prose_lint.py`）

排查 AI 旁白、空帽、复述、错词、未落人措施、无头流水账、隐性权责、小标题写成句中叙事、联系人错位、研发口语、语病、自查自验、过时处分与时点混用：
```text
python3 -B -X utf8 "<Skill目录>/scripts/prose_lint.py" --delivery-mode draft-body --format --structure -
```
- 对外加 `--public`（查隐私密级与 DOCX 隐藏项，批注修订加 `--format`）；含表加 `--allow-markdown`；需命中止步退 `1` 加 `--strict`；`draft_length.py --scan` 已含 `--structure --format` 勿重跑。命中仅作线索，退 0 不证事实无误，保留合法边界与 `1.` 编号，仅修实错、最多复扫 1 次。

## 三、精确逐字替换（`scripts/edit_scope.py`）

“指定替换、其余逐字保留”用（TXT/MD 优先；DOCX 用 `patch_docx.py`；少量直核）：
- **内存模式**：`python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --stdin`，JSON `{"original":"原稿","edits":[{"old":"预算38万元","new":"预算36万元"}]}`（校验加 `"candidate"`）。
- **文件模式**：`old` 重复查 0 基 `start`，计划 `{"edits":[{"old":"...","new":"...","start":12}]}`，跑 `--original "<原稿>" --output "<新稿或->" --plan "<计划JSON>"`（删 `new:""`）。

## 四、自动对账与定位（`scripts/material_diff.py`）

- **对账（`--audit`）**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin --audit`，传 `{"source":"材料","draft":"成稿"}`（文件 `--source`/`--draft`），核 `draft_only_*` 与 `source_only_*`。
- **0 基定位**：`--stdin` 传 `{"source":"材料","draft":"稿件","literals":["预算38万元"]}`（文件 `--literal`）；DOCX 坐标不作纯文本 `start`。*Windows* 优先 stdin 传 UTF-8。
