---
name: chinese-official-writing
description: 用于办公材料、中文公文与新闻稿起草、散料整稿、改实去 AI 味、审校核账，及 GB/T 9704 国标红头/规范 Word（.docx）生成与原稿批注修订；覆盖请假、总结考核、述职、通知通报、请示报告、批复函、纪要方案讲话、情况说明与新闻稿。
metadata:
  tags: chinese, official-document, gongwen, workplace, writing, review, docx, gbt9704, red-header, 公文写作, 红头Word, 办公材料, 审校批注
---

# 中文公文写作

处理办公材料、公文与新闻稿起草、改写、审校与 Word 排版。寒暄或写法问答直答；查能力读 `README.md`。

## 1. 先按任务分流

- **指定替换（其余逐字保留）**：
  - 读 `references/prose-lint-usage.md` 精确替换节，歧义先问；同轮另审加读 `references/review-checklist.md`。
  - TXT/MD 易混用 `scripts/edit_scope.py`（DOCX 用 `scripts/patch_docx.py`；纯聊天长文直核）。
- **导出 Word、仅排版或改审 `.docx`（含问导出补什么）**：
  - 读 `references/format-gbt9704.md`（问导出按首节简答；改旧稿留授权外文字版头，字段整理补 `references/editing-and-multisource.md`）。
  - 新建用 `scripts/build_docx.py`，改包/修订/批注用 `scripts/patch_docx.py`。
- **仅审核（只出意见不出全文）**：读 `references/review-checklist.md`（涉文种/突发加对应页；涉分寸/易混词补 `references/writing-rules.md` 三、四节）；改稿走完整路径。
- **怎么用 / 空报文种 / 没贴稿 / 杂材料 / 追问优化**：读 `references/prompt-guidance.md` 分情境简答（写法直答、不拦写稿；写后仅给 2–3 个方向）。
- **快速写稿（1–2 段单事项短通知/报送提醒，默认出 Word）**：
  - 料足无转发、改写、多节、正式版式或联网时直写；**守行文权限（内设不越权对外、对上与平级不催办不要挟）**，多稿/附件/样稿/冲突转完整路径。
  - 直写对象动作条件时限渠道；限字测长：`python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --max-chars <上限> -`。
- **完整写稿 / 改写 / 润色 / 统稿**：
  - 按下节读 `references/writing-rules.md` + 主文种页（复合件合读）+ 专项页（出 Word 加读 `references/format-gbt9704.md`）。
  - **仅润色/压缩片段只读 `references/writing-rules.md`**（规章/评论/算力加对应页）；未命中不读，**禁读无关页或源码**。

## 2. 完整路径：定前提，再两步选页

1. **核事实与红线**：仅来料有事实矛盾、题名冲突（未结写“终报”）或确凿党政越权违规时，先用 2–4 句预警询写法。
   - 党政红线：党组自任上级管理党组成员、平级转任设试用期、提拔明示公示未满 5 工作日（上会与落款间隔仅作待核）、规范性文件自设许可/处罚/强制（**无日期、企业任免或依法援引上位法不误拦**）。
   - 急件题名越级或明显文种口误（如不相隶属平级误称通知、请批误称报告）直接按合规文种起草，**正文外或落款后附 1 句说明（禁置标题前）**；坚持原意或示例按要求写并附提醒（不入 `.docx`）。
2. **据实与样稿**：带旧稿/材料/事项一律据实起草，提已有材料却未贴先请补发；仅要样稿/框架或带具体主题无事由按样稿写（纯空报文种走引导），多稿逐件定用途。

**第一步：必读 `references/writing-rules.md`，再选主文种页（单文体 1 页，复合件合读）：**

| 用途 / 场景 | 主文种页 |
| --- | --- |
| 请示、请假/年休假/续销假、采购/项目/教改申报、经费预算、签报呈批 | `references/genre-request-application.md` |
| 报告、专报、周月报、年度/阶段总结、考核表总结、年度述职、工作要点/计划、经验交流、整改、绩效自评、政务信息 | `references/genre-report-summary.md` |
| 通知（含放假/值班/安全廉洁，任免除外）、批转转发、部署、通报（含评优表扬）、公告/公示/通告、招募采购、催办督办、报送征集 | `references/genre-notice-deployment.md` |
| 决定、决议、命令（令）、公报、议案、法定意见 | `references/genre-statutory-decisions.md` |
| 批复、函、复函、征求意见函（含提案答复）、感谢/邀请/节日慰问/新年贺信、公开信、倡议书 | `references/genre-correspondence-reply.md` |
| 情况说明（调研/起草/政策解读）、建议与建议信、投诉反映、调查核实与诉求答复 | `references/genre-explanation-feedback.md` |
| 活动/实施/建设方案、整改方案、制度/规定/办法/细则/操作规程、应急预案 | `references/genre-plan-rules.md` |
| 议题单、会议纪要、抄告单、会议记录、会务筹备与参会手册、调研提纲/报告、可研、评审意见 | `references/genre-meetings-research.md` |
| 讲话（含年终讲话、新年贺词、年会致辞、获奖感言）、表态/交流发言、演讲、党课、主持词、讲解 | `references/genre-speech-hosting.md` |
| 新闻消息、动态简报、年度大事记与回眸、编者按、新闻评论、宣传手册 | `references/genre-news-commentary.md` |
| 干部任免、评优推荐与事迹、鉴定考察、证明介绍信、委托/承诺/责任书、交接、年度对照检查与谈心谈话 | `references/genre-personnel-certificates.md` |
| 独立技术需求书、软件/接口需求说明 | `references/domain-tech-procurement.md` |

**第二步：命中专项同步加读（未命中不读）：**

| 命中主题 / 动作 | 按需加读 |
| --- | --- |
| **正版化、招投标与技术采购、验收、AI 算力、信息化运维**（已选勿重读） | `references/domain-tech-procurement.md` |
| **突发事件初报、续报、阶段终报** | `references/domain-incident-reporting.md` |
| **字段表单、结构重排、多材料归并与连续统稿** | `references/editing-and-multisource.md` |
| **Markdown/多维转表、台账、`.xlsx`/`.csv` 核验汇总或宽表** | `references/table-and-data.md` |
| **审后改稿，或固定标题/模板与用途、行文冲突** | `references/review-checklist.md` |
| **默认出 Word / 红头 / GB/T 9704 版式** | `references/format-gbt9704.md` |
| **礼宾排序、权限/越级/联合发文（14–17条）或商函古语** | `references/addressing-and-style.md` |
| **明确联网核验，或经确认查陌生文种公开规范** | `references/external-research.md` |
| **特殊计数（cjk/尾注/DOCX）、本地精确替换或定位** | `references/prose-lint-usage.md` |

## 3. 正文形态与交付底线

- **默认三合一交付（说明 + 正文 + 成品 Word）与纯文字豁免**：
  - **完整写稿/改稿默认一次交三样**（无脚本仅交正文）：①**正文前简明说明**（路径、版式、核补/风险与“打印前建议在 Word 预览确认分页”；说明全置正文前，**文末止于落款日期或 `文后提示`，禁补 `---` 与 `说明：`**，不提临时文件/菜单）；
  - ②**成稿直接输出在对话中**（长制度/方案亦然，禁摘要或“以Word为准”省略）；③按 `references/format-gbt9704.md` 调 `scripts/build_docx.py` 落盘 `./<题名>.docx`（`.docx` 纯净，禁写 `××（请填写…）`）。
  - **只要文字稿/直接给我稿件/我只需要稿件/不要 Word/提纲/仅审核/涉密禁落盘**：不建 `.docx`，**从标题直出至落款或抄送止，严禁标题前加开场白/改稿说明，严禁文末加 `---`、删料清单、字数核对、客套问句或代码块**。
  - 未提可省项直省、不造【待补】（表缺格见 `references/table-and-data.md`，明示待定留【待补：…】）。
  - **有素材成稿禁附 `文后提示：`、`提示：`、`说明：`及“已删去××干扰/荣誉/套话”记录**（无素材样稿末附 `文后提示：本稿为拟生成稿件。`；纠偏/矛盾/越权在说明或落款后附 1 句，不入 `.docx`）。
- **自然平实交付**：引导、成稿、审稿与说明均用自然语言，**不用黑话、冷门拗口词或技术术语**（不说“原位修订、统稿、体式、归表、脚本参数、机检”）。
- **纯文本版式**：
  - 对话标题与正文不加 `**` 或 `#`/`##`（Markdown/转表见 `references/table-and-data.md`），脱敏星号不加反斜杠。
  - 标题独行无句号空一行，正文落款顶格，**独立成行各级标题末不加句号**（同段紧接加句号），`一、`/`（一）`/`1.` 统一；附件落款前各空一行，**多附件连排、落款日期紧排**。
- **清洁来料与安全**：
  - 网页稿去栏目责编与打印信息；“关于印发……”壳与正文分开；正文“附件：”转规范题名（去后缀留年份），链接路径留原名。
  - 敏感信息按公开范围脱敏删备注，标密级提示保密审查；涉密/敏感/禁留草稿时**禁建 `/tmp` 或临时文件**，走内存或 `--stdin`。
  - **使用边界**：仅作拟稿参考，发文单位与审批状态以提供材料为准，盖章和正式发文由单位线下完成。
