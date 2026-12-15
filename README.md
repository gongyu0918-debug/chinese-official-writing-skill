# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.3.7-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.3.7)
[![ClawHub downloads: 14,164](https://img.shields.io/badge/ClawHub%20downloads-14%2C164-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 577,656](https://img.shields.io/badge/SkillHub%20downloads-577%2C656-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 9.1w](https://img.shields.io/badge/WorkBuddy%20installs-9.1w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

面向党政公文、日常工作材料与新闻稿件的开源写作 Skill，默认本地离线、脚本零外联，支持纯文本起草审校及 GB/T 9704 国标 Word 直出。

## 核心特点

市面上不少公文写作 Skill 只是套格式模板，写出来像空壳：给上级要经费顺口写出“因指标加重、钱到位才开工”，像在抱怨又像要挟；给公众发通报两手一摊写“原因尚不清楚、维护尚未进行”，把责任甩得一干二净。本 Skill 重点解决四件事：

- **把握公文里的“人情世故”与权责分寸**：按“谁写的、给谁看”把关口吻——向上和平级争取支持时不抱怨、不要挟；对外通报扛真责、不抛冷漠推脱词；批复批而不包、批评通报点到即止；写新闻自动切回客观中立。正式报送或公开前，仍请结合受文对象亲自把关权责。
- **主次分明、详略得当**：按接稿人最急需拍板或办理的事项筛选材料，把请批事项、核心难题与关键数字前置写透，无关背景果断压短，不凑对称三段、不拖空洞尾巴；细目多时自动归表，正文只提炼总盘与极值。
- **去 AI 味、守零编造底线**：清掉职场黑话与高频套词，严格保留来料主体、数字、日期与已办待办状态，不乱补依据和审批结论。
- **纯本地核校与国标排版**：零外联脚本自动完成字数精算、表格算账、公开脱敏核查、既有 Word 局部修订及 GB/T 9704 国标 `.docx` 导出，纯文本写审不依赖 Python。

## 免费版实拍

![开源免费版国标 Word 红头请示直出实拍](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.4/demo-gbt9704-qingshi-preview.png)

> 开源免费版持续以 MIT 协议公开维护，已有能力全部保留、不缩水，日常写审与基础国标 Word 排版已经够用；全程离线运行，不向作者回传任何稿件。

## 专业版

若需要更精确的多轮权责校准，以及更专业的套红头、多机关联合红头、复杂表格与附件排版、既有 Word 原样红笔修订批注和分页 PDF，因校准轮次更多、成本更高，可按需选用同作者专业版：

| 客户端 | 版本 | 价格与数据说明 |
| --- | --- | --- |
| **WorkBuddy** | [中文公文写作专业版](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR) · `chinese-official-writing-pro-workbuddy` | **6 元一次性买断**，无订阅，本地运行 |
| **SkillHub / OpenClaw / Claude Code 等** | [Pro 云端直出版](https://skillhub.cn/skills/user_f3d82da7/official-writing-pro) · `@user_f3d82da7/official-writing-pro` | **新设备免费试用**，按次或月卡；云端生成，涉密材料请用本地版 |

![专业版实拍：多机关联合红头、专业套红签报、既有 Word 原样红笔修订批注与复杂表格附件自动横排](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.7/demo-pro-capabilities-showcase.png)

---

**声明与许可**：本工具仅作起草与核稿辅助，正式报送或公开前须由使用方完成事实、权责、合规与保密审查，涉密材料切勿输入公网模型。技能目录 `chinese-official-writing` · 当前版本 **2.3.7** · 1.x 归档见 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) · [MIT License](LICENSE) · [Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)
