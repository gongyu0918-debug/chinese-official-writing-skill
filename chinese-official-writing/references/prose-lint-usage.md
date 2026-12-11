# 脚本工具使用指南（计数、扫描、定位与精确替换）

本页供需要实测篇幅、机械风险扫描、原文定位或精确逐字替换时使用（DOCX 新建与既有模板保真修订详见 `references/format-gbt9704.md` 第五节）。所有脚本均为 Python 3 标准库实现（macOS/Linux 用 `python3`，Windows 用 `python` 或 `py -3`），按已读 `SKILL.md` 目录定位，统一加 `-B`。工具输出仅供内部核对，不写入最终回复（用户要求检查报告时除外）；工具受限时直接人工核对，不宣称实测达标。

---

## 一、字数统计与合并核验（`scripts/draft_length.py`）

用于明确硬限字，或一次完成计数 + 风险扫描 + 素材对账。优先用 `-` 经 UTF-8 stdin 传入全文（零落盘）；已有 TXT/MD/DOCX 可传路径。

- **计数标准**：默认计全部非空白字符（含标点、数字、字母及标题/主送/落款）；只计汉字加 `--count-mode cjk`。DOCX 仅计主文档正文与表格，默认跳过显式 `w:vanish` 隐藏运行（需计入加 `--include-hidden`）。
- **交付模式**：
  - `--delivery-mode draft-body`（默认）：只交付稿件，计全文并检查正文外提示残留；
  - `--delivery-mode gap-note-allowed`：允许文后提示，`auto` 自动排除 `文后提示` 后内容（限定整条回复总字数加 `--count-scope full`）；
  - `--delivery-mode review-only`：仅审稿意见，豁免引文内规则；
  - `--trial`：核对试写尾行 `文后提示：本稿为拟生成稿件。`（仅含该标识时使用）。
- **首选一次零落盘全项核验（`--bundle-stdin`）**：合并返回字数、风险扫描、公开脱敏与素材对账（禁止手写 `len()`/`re.sub` 替代计数；达标即定稿，实质修改后最多复扫 1 次）：

```text
python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --bundle-stdin
```
stdin 传 JSON：`{"draft": "成稿", "source": "有效材料(可选)", "min_chars": 310, "max_chars": 440, "public": false}`（单侧限字只传对应上下限；含参考样稿 `文后提示` 或缺项尾注时加 `"delivery_mode": "gap-note-allowed"` 或 `"trial": true`；单稿无对照材料可用 `draft_length.py --scan --delivery-mode draft-body --min-chars <下限> --max-chars <上限> --fail-on-violation -`，加 `--outline` 看各段字数占比；超界退出码 1、读取失败退出码 2，均须读取计数结果）。

## 二、机械风险与公开脱敏扫描（`scripts/prose_lint.py`）

无字数要求、仅排查 AI 旁白、套话空帽、交付外壳、未完成占位符、跨节复述、机关格式硬差错（如“截至到”、日期补零、括号混配、六角括号、标题语义重复、落款空行、长条款跳号、主次失衡）或对外公开脱敏时使用：

```text
python3 -B -X utf8 "<Skill目录>/scripts/prose_lint.py" --delivery-mode draft-body --format --structure -
```

- **对外公开发布稿（公示/通告/公开答复/公开通报）**：追加 `--public`（或 `draft_length.py --scan --public`），辅助排查手机号、身份证号、精确户室及内部/密级标头（仅作辅助，发布前由用户人工核定）。
- 要求 Markdown 时加 `--allow-markdown`；`draft_length.py --scan` 已内置 `--structure --format`，勿重复调 `prose_lint.py`。
- **命中项仅为待核线索**：退出码 0 不证明事实正确；保留合法业务边界、制度范围与正常 `1.` 编号，只修已证实问题，实质修改后最多复扫 1 次。

## 三、精确逐字替换（`scripts/edit_scope.py`）

仅用于“指定文字替换、其余逐字保留”（本地已有文件或短段多处易混替换优先用脚本；纯聊天数千字长文仅改一两处词句直接精细核对即可）。

- **内存模式（零落盘，推荐）**：
```text
python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --stdin
```
stdin 传 JSON：`{"original": "完整原稿", "edits": [{"old": "预算38万元", "new": "预算36万元"}]}`（需校验已有改稿时加 `"candidate": "待校验改后稿"`，一致返回 0，不一致返回 1 并给首处差异）。
- **文件模式（本地 TXT/MD 原稿且允许落盘）**：`old` 重复时先用下节 `material_diff.py` 查 0 基偏移 `start`，再写入计划 JSON `{"edits": [{"old": "...", "new": "...", "start": 12}]}`，执行：
```text
python3 -B -X utf8 "<Skill目录>/scripts/edit_scope.py" --original "<原稿>" --output "<新稿或->" --plan "<计划JSON>"
```
`old` 须非空、替换不重叠，删除用 `new: ""`，空 `edits` 表示逐字保留；只要改后全文时直出改后内容，不附脚本说明。

## 四、自动对账与原文坐标定位（`scripts/material_diff.py`）

- **素材↔成稿数字/日期/书名号自动对账（`--audit`，多数据长稿推荐）**：
```text
python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin --audit
```
stdin 传 JSON：`{"source": "有效材料", "draft": "成稿全文"}`（文件模式用 `--source` / `--draft`），一次核出 `draft_only_*` 与 `source_only_*` 差异。
- **精确子串 0 基坐标定位（配 `edit_scope.py` 用）**：
```text
python3 -B -X utf8 "<Skill目录>/scripts/material_diff.py" --stdin
```
stdin 传 JSON：`{"source": "有效材料", "draft": "稿件", "literals": ["预算38万元"]}`（文件模式用 `--literal`）。工具仅给坐标或机械线索，DOCX 坐标不可直接用作纯文本 `edit_scope.py` 的 `start`。

*Windows 宿主提示*：优先通过宿主标准输入接口传 UTF-8 字符串，经 PowerShell 管道传文本时确认编码与引号/换行保真。
