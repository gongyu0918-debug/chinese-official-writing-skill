# 脚本工具使用指南（计数、扫描、定位与精确替换）

供实测篇幅、扫描、定位或精确替换（DOCX 见 `references/format-gbt9704.md`，报表核验见 `references/table-and-data.md` `scripts/tabular_check.py`）。均为 Python 3.9+ 标准库（macOS/Linux `python3`，Windows `python`/`py -3`），按已读 `SKILL.md` 目录定位并加 `-B`。脚本输出仅供内部核对，不入回复（要报告除外）；受限时人工核对，不宣称实测达标。

---

## 一、字数统计与合并核验（`scripts/draft_length.py`）

用于明确硬限字，或一次完成计数 + 风险扫描 + 素材对账。优先 `-` 经 UTF-8 stdin 传全文（零落盘）；已有 TXT/MD/DOCX 可传路径。

- **计数标准**：默认计全部非空白字符（含标点、数字及标题主送落款；管道表剔除边框与 `<br>`，与 DOCX 一致）；只计汉字加 `--count-mode cjk`；DOCX 跳过 `w:vanish` 隐藏字（计入加 `--include-hidden`）。
- **交付模式**：`--delivery-mode draft-body`（默认检正文外残留）、`gap-note-allowed`（`auto` 排除 `文后提示` 后内容；全回复限字加 `--count-scope full`）、`review-only`（豁免引文内规则）及 `--trial`（核 `文后提示：本稿为拟生成稿件。`）。
- **首选零落盘全项核验（`--bundle-stdin`）**（禁手写 `len()`/`re.sub`；达标停复扫，仍核实质问题，改后最多复扫 1 次）：
```text
python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --bundle-stdin
```
  - stdin JSON：`{"draft": "成稿", "source": "材料(可选)", "min_chars": <下限>, "max_chars": <上限>, "public": false}`（单侧只传对应项）；**公开脱敏设 `"public": true`**，尾注/样稿加 `"delivery_mode": "gap-note-allowed"`/`"trial": true`，加粗管道表加 `"allow_markdown": true`。
  - 返回码：`--bundle-stdin` 按 JSON `status` 判限字（未传 `--fail-on-violation` 超限退 0）；单稿用 `draft_length.py --scan --delivery-mode draft-body --min-chars <下限> --max-chars <上限> --fail-on-violation -`（`--outline` 看段占比；超界退 1、读错退 2）。

## 二、机械风险与公开脱敏扫描（`scripts/prose_lint.py`）

仅在审稿或**对外脱敏、长条文、复杂交付形态核验**（无限字时）排查 AI 旁白、空帽、外壳、占位、跨节复述、机关格式与错词时用：
```text
python3 -B -X utf8 "<Skill目录>/scripts/prose_lint.py" --delivery-mode draft-body --format --structure -
```
- **对外公开稿**：加 `--public`（或 `draft_length.py --scan --public`），排查手机号、身份证、户室、密级头及 DOCX 隐私（查批注/修订加 `--format`）；要 Markdown/加粗管道表加 `--allow-markdown`；`draft_length.py --scan` 已含 `--structure --format` 勿重跑。
- **命中仅为线索**：退 0 不证事实正确；保留合法业务边界、制度范围与正常 `1.` 编号，仅修已证实问题，改后最多复扫 1 次。

## 三、精确逐字替换（`scripts/edit_scope.py`）

仅用于“指定替换、其余逐字保留”（本地 TXT/MD 或短段多处易混优先；DOCX 走 `patch_docx.py`；纯聊天长文改一两处直核）：
- **内存模式（推荐）**：`python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --stdin`，JSON `{"original": "原稿", "edits": [{"old": "预算38万元", "new": "预算36万元"}]}`（校验已有改稿加 `"candidate": "改后稿"`，一致退 0、否则退 1 报首处差异）。
- **文件模式**：`old` 重复先查 0 基偏移 `start`，写计划 JSON `{"edits": [{"old": "...", "new": "...", "start": 12}]}`，跑 `python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --original "<原稿>" --output "<新稿或->" --plan "<计划JSON>"`（删除用 `new: ""`，直出改后内容不附说明）。

## 四、自动对账与坐标定位（`scripts/material_diff.py`）

- **对账（`--audit`）**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin --audit`，JSON `{"source": "材料", "draft": "成稿"}`（文件模式 `--source`/`--draft`），核 `draft_only_*` 与 `source_only_*`。
- **0 基定位**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin`，JSON `{"source": "材料", "draft": "稿件", "literals": ["预算38万元"]}`（文件模式 `--literal`）；DOCX 坐标不可作纯文本 `start`。

*Windows*：优先经宿主 stdin 传 UTF-8，PowerShell 管道注意编码与换行。
