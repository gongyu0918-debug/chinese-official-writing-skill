# 脚本工具使用指南（计数、扫描、定位与精确替换）

供实测篇幅、扫描、定位或精确替换（DOCX 见 `references/format-gbt9704.md`，报表见 `references/table-and-data.md` `scripts/tabular_check.py`）。均为 Python 3.9+ 标准库，按 `SKILL.md` 目录定位并加 `-B`。脚本输出仅供内部核对不入回复；异常统一映射中文错误码与建议（`scripts/_cli_errors.py`，退出码 `0` 正常、`1` 待修、`2` 输入错误，超 10 MB 限体积防卡死，写入自动重试），受限时人工核对降级交付。

---

## 一、字数统计与合并核验（`scripts/draft_length.py`）

硬限字或一次做计数 + 风险扫描 + 素材对账，优先 `-` 经 UTF-8 stdin 传全文（已有 TXT/MD/DOCX 传路径）。

- **计数与模式**：默认计全非空白字符（表剔边框与 `<br>`，与 DOCX 一致）；纯汉字 `--count-mode cjk`；DOCX 跳隐藏字（计入加 `--include-hidden`）。模式：`draft-body`（检文外残留）、`gap-note-allowed`（`auto` 排除 `文后提示` 后内容；全回复限字加 `--count-scope full`）、`review-only`（豁免引文）及 `--trial`（核样稿尾注）。
- **零落盘全项核验（`--bundle-stdin`）**（禁手写 `len()`/`re.sub`；改后最多复扫 1 次）：
```text
python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --bundle-stdin
```
  - stdin JSON：`{"draft":"成稿","source":"材料(可选)","min_chars":下限,"max_chars":上限,"public":false}`（公开设 `"public":true`，尾注/样稿设 `"delivery_mode":"gap-note-allowed"`/`"trial":true`，加粗表设 `"allow_markdown":true`）。单稿用 `--scan --delivery-mode draft-body --min-chars <下限> --max-chars <上限> --fail-on-violation -`（`--outline` 看段占比）。

## 二、机械风险、冷审排雷与脱敏扫描（`scripts/prose_lint.py`）

用于审稿及整改/实施/总结稿冷审、对外脱敏与长条文核验，自动排查 AI 旁白、空帽、跨节复述、格式错词、小标题写成句中叙事、空洞口号、措施未落人、无头“报菜名”、隐性权责、研发口语、语病反转、动宾错配、自查自验、过时处分旧称、政府办缺授权及年底时点混用：
```text
python3 -B -X utf8 "<Skill目录>/scripts/prose_lint.py" --delivery-mode draft-body --format --structure -
```
- **公开与边界**：对外公开加 `--public`（查手机/身份证/户室/密级与 DOCX 隐私；批注修订加 `--format`）；Markdown 表加 `--allow-markdown`；`draft_length.py --scan` 已含 `--structure --format` 勿重跑。命中仅为线索，退 0 不证事实正确，保留合法边界与正常 `1.` 编号，仅修实错、最多复扫 1 次。

## 三、精确逐字替换（`scripts/edit_scope.py`）

“指定替换、其余逐字保留”时用（TXT/MD 优先；DOCX 走 `patch_docx.py`；纯聊天少量直核）：
- **内存模式**：`python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --stdin`，JSON `{"original":"原稿","edits":[{"old":"预算38万元","new":"预算36万元"}]}`（校验改稿加 `"candidate"`）。
- **文件模式**：`old` 重复先查 0 基 `start`，计划 `{"edits":[{"old":"...","new":"...","start":12}]}`，跑 `--original "<原稿>" --output "<新稿或->" --plan "<计划JSON>"`（删除 `new:""`）。

## 四、自动对账与坐标定位（`scripts/material_diff.py`）

- **对账（`--audit`）**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin --audit`，传 `{"source":"材料","draft":"成稿"}`（文件用 `--source`/`--draft`），核 `draft_only_*` 与 `source_only_*`。
- **0 基定位**：`--stdin` 传 `{"source":"材料","draft":"稿件","literals":["预算38万元"]}`（文件用 `--literal`）；DOCX 坐标不作纯文本 `start`。

*Windows*：优先 stdin 传 UTF-8，注意编码换行。
