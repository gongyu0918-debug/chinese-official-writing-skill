# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.2.5-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.5)
[![ClawHub downloads: 13,438](https://img.shields.io/badge/ClawHub%20downloads-13%2C438-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 549,439](https://img.shields.io/badge/SkillHub%20downloads-549%2C439-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 7.93w](https://img.shields.io/badge/WorkBuddy%20installs-7.93w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

让 AI 像熟悉机关和企事业单位文字工作的同事一样，帮你起草正式公文、整理零散材料、去掉“AI 味”、做发前把关审校，并直接导出基础版式规范公文 Word。

## 核心能力

- **正式公文与日常工作材料起草**：覆盖请示、报告（含突发事件初报/续报/终报）、通知、通告、通报、公告、公示、意见、决定、函、复函、批复、会议纪要，以及工作总结、方案、制度、情况说明、签报、讲话稿、主持词、述职、调研、采购与技术需求等常见文书。
- **散料整稿、压字数与去“AI 味”**：把微信记录、会议流水账或旧稿理成规整文稿；删掉“随着……蓬勃发展”“多措并举赋能抓手”这类空洞套话和多余免责尾巴，保留应有的公文体例，不乱改原有数字和事实；支持按字数上限压缩，也支持只改指定字句、其余原封不动。
- **发前轻审校与数据口径核查**：发出去之前帮你核查文种和行文对象对不对、跨段数字和期限有没有打架、Markdown/Word 表格合计和百分比/百分点算得对不对、常见易混词（如“截至/截止”“启事/启示”“部署/布署”）有没有用错，以及对外稿里的手机号、身份证号等敏感信息；没硬伤就直说可用，不硬凑废话意见。
- **新闻稿件与基础 Word 排版**：支持新闻消息、活动通稿、编者按与新闻评论，保持新闻写法不串公文汇报腔；支持直接生成符合 GB/T 9704-2012 基础版式的 `.docx` 公文，也能在已有 Word 模板里做局部文字更新。

## 使用示例

不用背提示词——把聊天记录、会议记录、旧稿或文件直接发过来，像平时跟同事交代一样说清用途就行：

- **起草正式通知**：“帮我写一份下周召开年度工作推进会的通知，要求各部门周五前报送参会名单。”
- **去 AI 味改稿**：“我发你一段工作总结，帮我改得自然实在些，去掉AI味和空话，里面的数字别动。”
- **发前把把关**：“这份稿子快要发出去了，帮我把把关，查查有没有事实冲突、用词不对或格式问题。”
- **起草采购请示**：“我要给领导打一份设备采购请示，采购清单、几家报价和预算我都准备好了，发你帮我写成正式请示。”
- **散料整总结**：“这几个月的零散工作记录我贴给你，帮我理成一份工作总结，下周汇报要用。”
- **整理会议纪要**：“刚才开的专题会我记了一堆零碎要点，发你帮我整理成一份规范的会议纪要。”
- **长稿压字数**：“这份汇报写太长了，领导只要800字以内，帮我压一下，关键数字和还没办完的事别删掉。”
- **排 Word 公文**：“这份通知的内容已经定好了，帮我直接排成规范的公文 Word 发我。”

> **几个实用小技巧**：
> - **默认只出可直接使用的干净成稿**，没有多余开场白或文末客套；如果只要发前审稿意见不要改写全文，直接说“先帮我把把关，别改正文”就行。
> - 改旧稿、压字数时，直接贴上原稿，顺手交代好哪些数字、日期或段落不能动。
> - 手头还没具体数据、想先搭个架子参考？直接说 **“具体时间地点还没定，先帮我出个冬季消防检查通知的参考样稿”**，它会自动补齐一套合理场景供参考，并在文末注明为参考样稿（只要给了真实材料，绝不编造事实）。

## 实战对照（高难埋雷口语来料 → 纠偏成稿与国标 Word 成品）

下面这段输入模拟真实办公群里随手发来的一段口语，里面自然夹杂了 **5 处机关行文高危雷区**（多头主送、一文多事、分项算账差 6 万、百分点误用、未审批边界）：

> 帮我起草一份正式请示，同时主送市政府办公厅和市财政局，顺便把下个月中心机房搬迁的事也一并报批了。背景是去年咱们政务云灾备覆盖率只有20%，今年准备提到35%，相当于增长了15%；原批复预算320万没算上新增的异地双活和专网冗余链路，这次打算申请追加145万，从今年信息化专项结余里调剂。不过技术组刚发过来的明细我看了下：核心存储扩容要82万、专网链路改造41万、等保安全加固28万，表格汇总写的是145万。目前只过了中心内部技术论证，市财政局预算评审还没出最终结论，上线时间也还没定死。落款市大数据中心，签发人周明远，文号市数请〔2026〕14号，日期写2026年3月18日，抄送市财政局、市审计局。核对完口径后顺手帮我直接排成国标红头 Word。

**通用 AI 常见翻车 vs 本 Skill 实测处理：**

| 关键关卡 | 通用 AI 常见翻车 | 本 Skill 实测处理 |
| --- | --- | --- |
| **行文合规** | 顺着写成“市政府办公厅、市财政局”多头主送，并把机房搬迁硬塞进预算请示 | 起草前预警拦截：守住请示**单主送**（仅主送市政府办公厅，市财政局归版记抄送）与**一文一事**（机房搬迁拆分另报） |
| **算账与口径** | 照抄“追加 145 万”漏算分项之和（`82+41+28=151`），沿用“增长 15%”硬错 | 内置 `prose_lint.py` 自动揪出表格分项合计（151 万）与标注（145 万）矛盾；将 `20%→35%` 精准纠偏为**提高 15 个百分点** |
| **审批与事实边界** | 脑补成“已获财政审核同意，确保年底前全面建成投运” | 严格据实：保留“已完成内部技术论证、正按程序报市财政局开展预算评审，上线时间待批复后另行明确” |
| **文风与国标成稿** | 堆砌“随着数字化浪潮蓬勃发展、强抓手硬举措、恳请百忙之中批示”，导出 Word 样式散乱 | 零套话直切事由，结语规范用 `妥否，请批示。`；内置 `build_docx.py` 零依赖直出 **GB/T 9704-2012** 电子红头 `.docx`（10/10 版式自检通过） |

**国标 Word 成品实拍（经业务方确认按分项合计 151 万元报批并拆分搬迁事项后，由内置 `scripts/build_docx.py` 零依赖直出 `.docx` 渲染）：**

![国标 GB/T 9704-2012 电子红头请示 Word 实拍预览](https://raw.githubusercontent.com/gongyu0918-debug/chinese-official-writing-skill/assets/demo-gbt9704-qingshi-preview.png)

<details>
<summary>展开查看对应的纯净纯文本成稿（<code>prose_lint.py --format --structure</code> 零风险通过）</summary>

```text
关于调整2026年政务云异地灾备项目预算的请示

市政府办公厅：

为满足政务云异地双活运行要求，拟对2026年政务云灾备扩容项目建设内容及经费预算作相应调整。现将有关情况请示如下：

一、调整原因与建设目标
按照全市政务云灾备能力提升安排，今年拟将政务云灾备覆盖率由2025年的20%提高至35%，提高15个百分点。原批复项目预算320万元未涵盖新增异地双活存储及专网冗余链路建设内容，经核算需同步调增项目预算。

二、预算调整明细及资金来源
本次拟申请追加预算151万元，调整后项目总预算为471万元，拟追加资金从本年度信息化专项结余经费中统筹调剂。具体调整明细如下：

| 序号 | 调整子项 | 拟追加金额（万元） | 主要建设内容 |
| --- | --- | --- | --- |
| 1 | 核心存储扩容 | 82 | 异地双活存储节点增配 |
| 2 | 专网链路改造 | 41 | 跨机房双路由冗余专线升级 |
| 3 | 等保安全加固 | 28 | 三级等保测评配套防护改造 |
| 合计 | — | 151 | 拟从年度信息化专项结余调剂 |

三、前期论证与推进安排
目前，该项目预算调整方案已完成中心内部技术论证，正按程序报市财政局开展预算评审。项目具体上线时间待预算批复及财政评审完成后另行明确，中心将严格按政府采购及财政资金管理规定组织实施。

妥否，请批示。

市大数据中心
2026年3月18日
```

</details>

## 工作原理与内置工具

- **先分场景，再按需读规则**：接到任务后会先区分短通知直出、发前审校、指定改字、完整起草和 Word 排版，只读取当前文种对应的规范页，不把几十类无关规则一股脑塞进上下文，既稳又快。
- **严格守事实，有风险先提醒**：主体、数字、日期以及已办/待办状态严格以你给的材料为准，绝不替你编造数据或审批结论；发现明显事实冲突或越权风险时，先用两三句话提醒，由你决定口径。
- **6 个开箱即用的 Python 3 辅助脚本（无需安装第三方库）**：
  - `draft_length.py`：精确统计全稿或正文字数与汉字数，支持一次完成限字核对与综合检查。
  - `prose_lint.py`：排查套话空话、标点层级、常见公文规范错漏、表格算账与跨段数据口径冲突，以及对外稿里的个人敏感信息。
  - `material_diff.py`：自动比对原始材料与成稿中的数字、日期（含年份）和书名号差异，防止抄错写漏。
  - `edit_scope.py`：支持在内存中完成指定字句精确替换，涉敏场景下不生成本地临时文件。
  - `build_docx.py`：直接生成并校验符合 GB/T 9704-2012 基础版式的 `.docx` 公文文件。
  - `patch_docx.py`：在保留原样式和版式结构的前提下完成既有 `.docx` 局部改稿（无脚本环境下仍可直接完成纯文本写稿与审校）。

## 获取与安装

- **GitHub 源码安装**：前往 [2.2.5 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.5) 获取本版，将 `chinese-official-writing` 文件夹放入所用 AI 客户端的 Skill 目录。
- **SkillHub / ClawHub**：可分别在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing) 和 [ClawHub](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing) 商店直接安装（已同步 `2.2.5`，具体上线展示以平台审核状态为准）。
- **WorkBuddy**：打开 [WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu) 直接添加（商店线上版本以平台页面为准），也可从发布页获取 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.5/chinese-official-writing-2.2.5-workbuddy.zip)。

## 同作者进阶版

日常公文与工作材料的起草、改写、去“AI 味”、发前轻审校和基础 Word 导出，本免费开源版已经完整覆盖；如果你在 WorkBuddy 中高频处理复杂机关/企事业正式公文，可按需对照选用同作者的 **[「中文公文写作专业版」](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)**（`chinese-official-writing-pro-workbuddy`）：

| 使用场景 | 开源免费版（本版） | WorkBuddy 专业版（`chinese-official-writing-pro-workbuddy`） |
| --- | --- | --- |
| **日常起草 / 改写 / 去 AI 味** | 完整覆盖常见公文、工作材料与新闻稿，纯净直出 | 完整继承开源底座能力 |
| **发前审校与数据核查** | 零依赖脚本查表格算账、跨段口径、易混词与敏感信息 | 写前缺口清单精准引导 + 上万字长文多轮审校返修闭环 |
| **复杂多稿协作** | 单次聚焦单份成稿 | **同料一次出多稿并分别赋权**（如同步出“领导决策请示 + 科室执行通知”） |
| **Word 排版与模板** | GB/T 9704 基础版式生成 + 既有模板局部文字更新 | **12 套国标红头 / 签报 / 简报成品模板**、既有复杂 Word 无损修复与视觉分页闭环 |
| **获取方式** | MIT 开源免费（GitHub / SkillHub / ClawHub / WorkBuddy） | [WorkBuddy 专业版分享页](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)（一次性 ¥6 买断，无订阅） |

## 常见问题（FAQ）

- **没有 Python 环境能用吗？**
  可以。纯文本起草、改写、去“AI 味”和人工逻辑审校完全不依赖本地脚本；具备 Python 3 时会自动启用零第三方依赖的字数精确核对、表格算账与跨段口径检查，以及基础 `.docx` 生成能力。
- **会编造材料里没有的数据、日期或审批结论吗？**
  不会。只要你提供了真实材料、旧稿或具体事项，主体、数字、日期和已办/待办边界严格据实保留；只有当你明确要求“先出参考样稿/搭个框架”时，才会补齐示例场景并在文末标注为参考样稿。
- **日常用免费版够不够？什么时候需要考虑专业版？**
  写通知、请示、汇报、纪要、总结、新闻稿以及做去“AI 味”、发前轻把关和基础 Word 排版，免费开源版完全够用；如果你在 WorkBuddy 中经常需要一份材料一次出多份不同受众文稿、套用 12 套国标红头/签报/简报成品模板，或对上万字长材料做写前缺口梳理与多轮返修，再按需考虑 WorkBuddy 市场的 [「中文公文写作专业版」](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)。
- **遇到难稿、规则误报或想提建议怎么反馈？**
  将敏感信息脱敏后，欢迎前往 [GitHub Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) 交流用法，或在 [GitHub Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues) 提交具体文种、脱敏片段和期望效果。

## 使用须知

本工具仅用于公文、工作材料及新闻稿件的起草与核稿辅助，生成的文稿与审校意见仅供参考，不构成正式签发、行政决定或法律合规依据。请勿向模型输入涉密文件或未经脱敏的敏感信息；所有成稿在正式报送、印发或对外公开前，须由使用方完成事实数据核对、政策合规审查与保密把关，具体采用、修改及由此产生的文稿责任由使用者自行承担。

## 版本与许可

- 当前版本：**2.2.5**（1.x 归档版本 **1.6.36** 保留在 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) 分支）。
- 开源协议：[MIT License](LICENSE)，允许修改、分发和商业使用，请保留版权及许可声明。
- 问题与交流：欢迎使用 [GitHub Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) 或提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（仅附可公开的脱敏材料与预期结果）。
