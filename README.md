# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.3.9-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.3.9)
[![ClawHub downloads: 14,221](https://img.shields.io/badge/ClawHub%20downloads-14%2C221-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 580,694](https://img.shields.io/badge/SkillHub%20downloads-580%2C694-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 9.1w](https://img.shields.io/badge/WorkBuddy%20installs-9.1w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

帮 AI 写出更规范、少修改的中文公文、工作材料和新闻稿，支持公文审校与规范 Word 导出。

## 为什么做这个 Skill

市面上的公文写作 Skill 不少，做法大多一样：给模型一套格式和写作规则，让它照着套出一篇像模像样的稿子。流程看着很顺，但在老笔杆子眼里，写出来的往往只是个空壳。

举两个最容易踩的坑：

- **向上级要经费**：今年上级指标加重，你找模型写经费请示，它十有八九会写成“因指标加重，现申请经费，待经费到位后立即组织整修”。事实看着没错，但真报上去大概率要挨批——话里话外要么像在怪上级指标定高了，要么显得自己离了加钱就干不成事；末了那句“钱到位才开工”，听着更像在要挟：“钱不到就不干活是吧？”
- **向公众发通报**：模型顺手写出“目前尚不清楚事故原因，相关维护工作尚未进行”。这是事实，却不是责任部门能这么说出口的事实——你是主管单位，两手一摊说“不清楚、还没干”，老百姓看着只会觉得你根本不想管。

公文不只是词句、文风和格式像，更难的是背后那套**公文里的“人情世故”**——你是谁、稿子给谁看、话出口会不会把责任甩出去或把接稿人得罪了。这块 AI 天生很难悟透，本项目也只是尽量把这些分寸落进了规则里；**正式报送或公开前，仍请结合受文对象亲自把关权责。**

## 核心特点

- **把握权责分寸**：按“谁写的、给谁看”把关口吻——向上和平级争取支持时不抱怨、不要挟；对外通报扛真责、不抛推脱话；批复批而不包、批评通报点到即止；写新闻自动切回客观中立。
- **主次分明、详略得当**：按接稿人最急需拍板或办理的事项筛选材料，把请批事项、核心难题与关键数字前置写透，无关背景果断压短，不凑对称三段、不拖空洞尾巴；细目多时自动归表，正文只提炼总盘与极值。
- **去 AI 味、守零编造底线**：清掉职场黑话与高频套词，严格保留来料主体、数字、日期与已办待办状态，不乱补依据和审批结论。
- **自带核校与规范 Word 导出**：自动核查字数、表格算账与公开脱敏，支持既有 Word 局部修订，并可导出符合机关公文排版标准的 `.docx` 文件。

## 效果示例

![公文 Word 红头请示示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.4/demo-gbt9704-qingshi-preview.png?v=4)

<details>
<summary>查看示例提示词 · Antigravity · 高思考深度</summary>

> 我想写份政务云异地灾备预算调整请示，青岚市大数据中心报青岚市政府办公厅，2026年12月12日落款，导出带红头和版记的 Word。原预算320万、拟调增151万（存储82万、链路41万、安全28万，拟从本年度信息化专项结余统筹调剂），覆盖率从20%提到35%，文号青数请〔2026〕14号，签发人周明远，抄送青岚市财政局和青岚市审计局，目前已做完内部技术论证、机房部署方案细化和设备选型准备。

</details>

## 专业版

本项目持续以 MIT 协议开源维护，日常写稿、审校和常规 Word 导出已经够用。如果需要更专业的写稿质量、更严密的逻辑审校和更完善的正式排版能力，因校对轮次更多、成本更高，可按需选用同作者专业版，排版效果见下图：

| 智能体 | 版本 | 价格与运行方式 |
| --- | --- | --- |
| **WorkBuddy** | [中文公文写作专业版](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR) · `chinese-official-writing-pro-workbuddy` | **6 元无限次使用**，本地运行 |
| **OpenClaw / Claude Code / Codex / Cursor / Antigravity 等** | [SkillHub Pro 云端版](https://skillhub.cn/skills/user_f3d82da7/official-writing-pro) · `@user_f3d82da7/official-writing-pro` | **新设备免费试用**，按次或月卡；云端生成，敏感材料用本地版 |

![专业版实拍：单机关正式红头、多机关联合红头、套红签报呈批单与复杂表格附件横排](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.7/demo-pro-capabilities-showcase.png?v=2)

## 测评与反馈

欢迎前往 Coze 虾评社区体验、实测打分并提交使用反馈，也欢迎在 GitHub 提出建议或问题：

- **Coze 虾评 · 免费版**：[中文公文写作](https://xiaping.coze.com/skill/f934cd2b-ee4e-4cf6-a93c-ef31e15538ca)
- **Coze 虾评 · 云端专业版**：[中文公文写作Pro（云端版）](https://xiaping.coze.com/skill/54042837-7dd2-4e57-9538-f54230b7f444)
- **Coze 虾评作者主页**：[电纸蝴蝶](https://xiaping.coze.com/developer/1d316a86-6d2b-4569-a1f7-61b92708769f)
- **GitHub 社区**：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)

---

**声明与许可**：本工具仅作起草与核稿辅助，正式发文前请自行完成事实、权责与保密审查。技能目录 `chinese-official-writing` · 当前版本 **2.3.9** · 1.x 归档见 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) · [MIT License](LICENSE) · [Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)
