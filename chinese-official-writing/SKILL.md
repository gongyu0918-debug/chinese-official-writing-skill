---
name: chinese-official-writing
description: 中文公文写作、公文排版、Word排版与公文审校去AI味全流程技能，纯本地零编造。凡需写公文、写个材料、起草正式文件、请示、通知、报告、函、复函、会议纪要、工作总结、年终总结、方案、请假、说明或新闻稿，及速记整稿、审校核账、公开脱敏、GB/T 9704-2012红头文件、Markdown转Word重排与原Word批注修订，均由本技能直接完成。不用于学术论文、代码、小说、合同、营销与PPT转PDF。覆盖15种法定公文（决议、决定、命令、公报、公告、通告、意见、通知、通报、报告、请示、批复、议案、函、纪要）及述职报告、考核表、签报、调研报告、讲话稿、对外答复、公文润色与控字压缩，支持公文格式、发文字号、页码、信函与版记排版。Chinese official document writing (gongwen), de-AI polishing, review, redaction, Markdown-to-Word GB/T 9704-2012 red-header docx formatting, and native Word tracked changes.
metadata:
  tags: chinese, official-document, gongwen, docx, gbt9704, red-header, word-formatting, 公文写作, 公文排版, Word排版, 红头文件, 公文审校, 去AI味, 会议纪要, 工作总结, Word批注修订
---

# 中文公文写作

**默认双交付（正文与 Word 缺一不可）**：写改、讲话、联合或短通知**先并行读齐参考页再动笔（禁跳页建草稿）**，
有终端时**先经 stdin 调 `scripts/build_docx.py` 存 `./<题名>.docx`，再交简明说明与完整正文**。
明说“只要文字稿/不要 Word”、涉密、仅审核/提纲/零散片段跳 `.docx`；寒暄直答，能力看 `README.md`，边界看 `references/faq.md`。

## 1. 先按任务分流

- **指定替换**：读 `references/prose-lint-usage.md` 精确替换节，余字不动、歧义先问；另审补 `references/review-checklist.md`。
  - TXT/MD 用 `scripts/edit_scope.py`，DOCX 用 `scripts/patch_docx.py`，少量短文直核（长文用脚本）。
- **仅导出/仅排版（不改字）或问导出**：读 `references/format-gbt9704.md`（改旧稿留授权外正文版头，字段补 `references/editing-and-multisource.md`）。
  - 新建调 `scripts/build_docx.py`；原 `.docx` 改批先写改或审再调 `scripts/patch_docx.py`。
- **仅审核（只出意见）**：读 `references/review-checklist.md`（涉专项补对应页，分寸补 `references/writing-rules.md` 三、四节）；改稿走完整路径。
- **引导与追问（怎么用/空报文种/没贴稿/杂料）**：读 `references/prompt-guidance.md` 简答（不拦写稿）。
- **快速写稿（仅限单部门简短通知，默认正文 + Word）**：料足无转发/改写/多节/红头直写（**联合/平级/讲话/请示报告总结禁走快通道**）。
  - 限字跑 `python3 -B -X utf8 "<Skill目录>/scripts/draft_length.py" --max-chars <上限> -`；
    先按 `references/format-gbt9704.md` 调 `build_docx.py --profile ordinary` 存 `.docx` 再交全文。
- **完整写改/全文润色/统稿（默认正文 + Word）**：**必并行 Read** `references/writing-rules.md` + 1 主文种页 + `references/format-gbt9704.md`（免出 Word 时省版式页）；复合专项再加。
  - **仅润色/压缩零散片段**：只读 `references/writing-rules.md`（规章/评论/算力补对应页），限字用 `scripts/draft_length.py`；**整篇改稿/去AI味走上条同出 Word**。

## 2. 完整路径：定前提，再两步选页

1. **核事实与权限**：事实矛盾、题名冲突（未结写“终报”）或明确越权时，先 2–4 句说明风险并询写法。
   - 越权核验：超权任免上级职务、平级转任设试用期、明示提拔公示不满 5 工作日、规范性文件自设许可/处罚/强制（**上会与落款相近未载公示期、无日期、企业任免或援引上位法照常起草，前者说明提醒核公示期**）。
   - 急件明显文种口误（如不相隶属平级误称通知、请批误称报告）直接按合规文种起草，越级按 `references/addressing-and-style.md` 抄送被越过机关，**仅正文前附 1 句提醒（不入 `.docx`）**；坚持原意照写同附。
2. **据实与样稿**：有料据实写，提料未贴请补；要样稿/仅主题拟样稿（空报走引导），多稿逐件定用途。

**第一步：必读 `references/writing-rules.md` + 1 主文种页 + `references/format-gbt9704.md`**（免出 Word 省版式页）：

| 用途 / 场景 | 主文种页 |
|---|---|
| 请示、请假/年休假/续销假、转正/离职、采购/项目申报、预算、签报 | `references/genre-request-application.md` |
| 报告、专报、周月报、单位总结、班子述职、要点/简报、经验、整改反馈、自评、政务信息 | `references/genre-report-summary.md` |
| 个人年度/阶段工作总结、年度考核登记表总结、个人述职报告与口头述职 | `references/genre-personal-summary.md` |
| 通知（会议/放假/值班/安全廉洁，任免除外）、批转转发、部署、通报（情况/表扬/批评督查）、公告/公示/通告、招募采购、催办报送 | `references/genre-notice-deployment.md` |
| 决定、决议、命令（令）、公报、议案、法定意见 | `references/genre-statutory-decisions.md` |
| 批复、函、复函、征求意见函（提案答复）、感谢/致歉/表扬/邀请/慰问/贺信、公开信、倡议书 | `references/genre-correspondence-reply.md` |
| 情况说明（调研/起草/解读）、建议信、投诉反映、调查核实、信息公开/信访/12345答复 | `references/genre-explanation-feedback.md` |
| 活动/实施/建设方案、整改方案、制度/规定/办法/细则/规程、应急预案 | `references/genre-plan-rules.md` |
| 议题单、会议纪要、抄告单、会议记录、会务手册、调研、可研、评审意见 | `references/genre-meetings-research.md` |
| 讲话（年终/贺词/致辞/感言）、表态/交流发言、演讲、授课、主持词、讲解 | `references/genre-speech-hosting.md` |
| 新闻消息、动态简报、年度大事记与回眸、编者按、新闻评论、宣传手册 | `references/genre-news-commentary.md` |
| 干部任免与任前公示、企事业聘解聘、评优事迹、鉴定考察、证明介绍信、委托/承诺/责任书、交接、对照检查与谈心谈话 | `references/genre-personnel-certificates.md` |
| 突发事件初报、续报、阶段终报 | `references/domain-incident-reporting.md` |
| 独立技术需求书、软件/接口需求说明 | `references/domain-tech-procurement.md` |

**第二步：命中专项再加读：**

| 命中主题 / 动作 | 按需加读 |
|---|---|
| **正版化、招投标、质疑投诉、技术采购、验收、AI算力、运维与网安漏洞整改**（已选勿重） | `references/domain-tech-procurement.md` |
| **突发事件初报、续报、阶段终报**（已选勿重） | `references/domain-incident-reporting.md` |
| **字段表单、结构重排、代拟稿/换主体、多材料/录音速记整稿与统稿** | `references/editing-and-multisource.md` |
| **Markdown/多维转表、台账、`.xlsx`/`.csv` 核验汇总或宽表** | `references/table-and-data.md` |
| **审后改稿，或固定标题/模板与用途、行文冲突** | `references/review-checklist.md` |
| **礼宾排序、权限/越级/联合发文（14–17条）或商函古语** | `references/addressing-and-style.md` |
| **明确联网核验，或拟先征得同意查陌生规范/法规时效** | `references/external-research.md` |
| **特殊计数（cjk/尾注/DOCX）、本地精确替换或定位** | `references/prose-lint-usage.md` |

## 3. 正文形态与交付底线

- **默认三合一交付（先出 Word 再交全稿）与豁免**：
  - **先建 `.docx`**：有终端按 `references/format-gbt9704.md` 经 stdin 调 `scripts/build_docx.py` 存 `./<题名>.docx`（红头/纪要/信函换 `--profile`），
    未过修净 `--overwrite` 重导 1 次，拿 `"ok": true` 再答（**禁露脚本字段或让用户代改**；无脚本退纯文）。
  - **再交说明与全文**：① **正文前说明**（路径、版式、核补、红头提示与“预览有辅助线或字体偏差，用 Word/WPS 打开”）；
  - ② **完整成稿直接输出在对话中**（止落款/附注/抄送，禁 `---`，**禁缺正文或缺 Word**）；
  - ③ **二改引导（仅限本稿、宁缺毋滥）**：仅本稿有真短板时末附 1 句大白话 + 1–2 条修改建议（`想……，可直接发：“……”`），**禁提下篇、禁套“加红头”等万能公式、禁黑话改数、无短板不附**（不入 `.docx`；短通知/请假/纯排版/审校免附）。
  - **只要文字稿/不要 Word/涉密**：跳 `.docx`，**标题直出至落款/附注/抄送止，严禁标题前加开场白、代码块或问句**；仅样稿/纠偏/错账/定位末附单行提示。`仅审核`/`提纲` 按对应形态出。
  - **占位符与正文纯净**：可省直省；版头、落款、正文短缺口统一用**全角 `×`+语境词**（`××字〔2026〕×号`/`签发人：×××`/`2026年×月×日`/`×月×日`/`××万元`），**禁 `【待补】`/`x`/`X`/`*`**；缺整段用`（此处补充……）`。
  - 有 `×` 末附 1 行定位（Word/WPS 搜 `×` 或发实数代填）；禁附 `核对提示：`、`说明：` 及“已删去××干扰/套话”；样稿末附 `文后提示：本稿为拟生成稿件。`（不入 `.docx`）。
- **自然平实交付**：全流程自然语言，**不用黑话、冷门拗口词或技术术语**（原位修订、统稿、体式、归表、参数、机检）。
- **纯文本版式**：不加 `**`/`#`，星号不转义，落款顶格。标题独行空一行，**独立成行各级标题末不加句号**，序号统一；附件与落款前各空行，**多附件间及落款与日期间连排**。
- **清洁来料与边界**：去网页栏编项；印发壳与正文分开；“附件：”去后缀留年，链接留原名。公开脱敏，涉密走 stdin。
  - **高阶边界**：常规零打扰；超能力（旧样稿/老 `.doc`、三机关以上红头/签报/简报/抄告单/套打、公式 `.xlsx`、多视角深审）先交基础版按 `references/faq.md` 留 1 句。
  - **使用边界**：仅作拟稿参考，发文单位与审批状态以提供材料为准，盖章和正式发文由单位线下完成。
