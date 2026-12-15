# 脚本工具使用指南（计数、扫描、定位与精确替换）

供实测篇幅、机械风险扫描、原文定位或精确逐字替换时使用（DOCX 新建与保真修订见 `references/format-gbt9704.md` 第三节，报表核验见 `references/table-and-data.md` 第三节 `scripts/tabular_check.py`）。
全部为 Python 3.9+ 标准库（macOS/Linux 用 `python3`，Windows 用 `python` 或 `py -3`），按已读 `SKILL.md` 目录定位，统一加 `-B`。脚本输出仅供内部核对，不写入最终回复（要求检查报告除外）；受限时人工核对，不宣称实测达标。

---

## 一、字数统计与合并核验（`scripts/draft_length.py`）

用于明确硬限字，或一次完成计数 + 风险扫描 + 素材对账。优先 `-` 经 UTF-8 stdin 传全文（零落盘）；已有 TXT/MD/DOCX 可传路径。

- **计数标准**：默认计全部非空白字符（含标点、数字及标题主送落款；Markdown 管道表自动剔除边框与 `<br>`，与 DOCX 可见正文一致）；只计汉字加 `--count-mode cjk`；DOCX 仅计正文与表格，跳过 `w:vanish` 隐藏文字（计入加 `--include-hidden`）。
- **交付模式**：`--delivery-mode draft-body`（默认，检正文外残留）、`gap-note-allowed`（`auto` 排除 `文后提示` 后内容；整条回复总限字加 `--count-scope full`）、`review-only`（豁免引文内规则）及 `--trial`（核试写尾行 `文后提示：本稿为拟生成稿件。`）。
- **首选一次零落盘全项核验（`--bundle-stdin`）**（禁手写 `len()`/`re.sub` 替代；达标即停止机械复扫，仍须核对实质业务问题，实质修改后最多复扫 1 次）：
```text
python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --bundle-stdin
```
  - stdin 传 JSON：`{"draft": "成稿", "source": "有效材料(可选)", "min_chars": <下限>, "max_chars": <上限>, "public": false}`（单侧限字只传对应上下限）。
  - 常用附加字段：**对外公开脱敏设 `"public": true`**；含尾注/样稿加 `"delivery_mode": "gap-note-allowed"` 或 `"trial": true`；含加粗管道表加 `"allow_markdown": true`。
  - 返回码说明：`--bundle-stdin` 默认按 JSON 内 `status` 判限字结果（未传 `--fail-on-violation` 时超限退出码仍可为 0）；单稿可用 `draft_length.py --scan --delivery-mode draft-body --min-chars <下限> --max-chars <上限> --fail-on-violation -`（加 `--outline` 看段占比；超界退 1、读错退 2）。

## 二、机械风险与公开脱敏扫描（`scripts/prose_lint.py`）

仅在审稿或**对外脱敏、长条文、复杂交付形态核验**（无需限字时）排查 AI 旁白、空帽、交付外壳、占位符、跨节复述、机关格式与固定高频错词（`截至到`、日期补零、括号混配、六角括号、标题重复、落款空行、长条款跳号、主次失衡；高频套话按重复频次阈值提示，单次出现不误报）时使用：
```text
python3 -B -X utf8 "<Skill目录>/scripts/prose_lint.py" --delivery-mode draft-body --format --structure -
```
- **对外公开稿**：加 `--public`（或 `draft_length.py --scan --public`），辅助排查手机号、身份证号、精确户室、内部/密级标头与 DOCX 辅助部件隐私信息（排查批注/修订痕迹数量同加 `--format`）；要求 Markdown 或含加粗管道表加 `--allow-markdown`；`draft_length.py --scan` 已含 `--structure --format` 勿重跑。
- **命中项仅为待核线索**：退出码 0 不证事实正确；保留合法业务边界、制度范围与正常 `1.` 编号，仅修已证实问题，实质修改后最多复扫 1 次。

## 三、精确逐字替换（`scripts/edit_scope.py`）

仅用于“指定文字替换、其余逐字保留”（本地 TXT/MD 文件或短段多处易混优先；既有 `.docx` 走 `scripts/patch_docx.py`；纯聊天数千字改一两处直接核对）：
- **内存模式（推荐）**：`python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --stdin`，传 JSON `{"original": "完整原稿", "edits": [{"old": "预算38万元", "new": "预算36万元"}]}`（校验已有改稿加 `"candidate": "待校验改后稿"`，一致退 0，不一致退 1 并报首处差异）。
- **文件模式（本地 TXT/MD 且允许落盘）**：`old` 重复先用下节查 0 基偏移 `start`，写计划 JSON `{"edits": [{"old": "...", "new": "...", "start": 12}]}`，跑 `python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --original "<原稿>" --output "<新稿或->" --plan "<计划JSON>"`。
  - `old` 非空不重叠，删除用 `new: ""`，空 `edits` 逐字保留；直出改后内容不附脚本说明。

## 四、自动对账与坐标定位（`scripts/material_diff.py`）

- **自动对账（`--audit`）**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin --audit`，传 JSON `{"source": "有效材料", "draft": "成稿全文"}`（文件模式 `--source`/`--draft`），一次核出 `draft_only_*` 与 `source_only_*`。
- **0 基坐标定位**：`python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin`，传 JSON `{"source": "有效材料", "draft": "稿件", "literals": ["预算38万元"]}`（文件模式 `--literal`）；DOCX 坐标不可直接用作纯文本 `start`。

*Windows 宿主提示*：优先经宿主标准输入接口传 UTF-8 字符串，PowerShell 管道传文本注意编码与换行保真。
