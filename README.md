# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.2.0-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.0)
[![ClawHub downloads: 13,066](https://img.shields.io/badge/ClawHub%20downloads-13%2C066-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 531,925](https://img.shields.io/badge/SkillHub%20downloads-531%2C925-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy usage: 7.58w](https://img.shields.io/badge/WorkBuddy%20usage-7.58w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

下载量更新于 2026-12-03。取自各平台公开统计接口；[WorkBuddy](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)（公开分享页快照，2026-12-01）使用量约 **7.58 万**，安装量约 **6.96 万**。

让 AI 像熟悉机关和企事业单位文字工作的同事一样，帮你起草正式公文、整理零散材料、去掉“AI 味”、做发前轻审校，并直接导出规范公文 Word。

## 它能做什么

- **起草正式公文与工作材料**：覆盖请示、报告（含突发事件初报/续报/终报）、通知、通告、通报、公告、公示、意见、决定、函、复函、批复、会议纪要，以及工作总结、方案、制度、情况说明、签报、讲话稿、主持词、述职、调研、采购与技术需求等常见工作文书。
- **改稿、压字数与降 AI 味**：把零散会议记录、聊天要点或旧稿理成规整正文；清掉“随着……蓬勃发展”“多措并举赋能抓手”等空洞套话与自我免责尾巴，保留公文骨架，绝不乱改原有数字和事实；支持硬限字压缩和指定位置精确改字。
- **发前轻审校把关**：发出前帮你查文种与行文关系错配、前后数据与结论矛盾、算术合计与百分比/百分点口径、常见易混错词（如“截至/截止”“启事/启示”“部署/布署”）及公开稿脱敏线索；没硬伤就直说可用，不硬凑废话意见。
- **新闻稿件与国标 Word 排版**：支持新闻消息、活动通稿、编者按与新闻评论，保持新闻表达不串公文汇报腔；支持直接生成符合 GB/T 9704-2012 基础版式的 `.docx` 公文文件，也可对既有模板做局部文字更新。

## 怎么用

不用背提示词——把聊天记录、会议流水账、旧稿或文件直接发过来，像平时跟同事交代一样说清用途就行：

- **起草正式通知**：“帮我写一份下周召开年度工作推进会的通知，要求各部门周五前报送参会名单。”
- **降 AI 味改稿**：“我发你一段工作总结，帮我改得自然实在些，去掉AI味和空话，里面的数字别动。”
- **发前把把关**：“这份稿子快要发出去了，帮我把把关，查查有没有事实冲突、用词不对或格式问题。”
- **起草采购请示**：“我要给领导打一份设备采购请示，采购清单、几家报价和预算我都准备好了，发你帮我写成正式请示。”
- **散料整总结**：“这几个月的零散工作记录我贴给你，帮我理成一份工作总结，下周汇报要用。”
- **整理会议纪要**：“刚才开的专题会我记了一堆零碎要点，发你帮我整理成一份规范的会议纪要。”
- **长稿压字数**：“这份汇报写太长了，领导只要800字以内，帮我压一下，关键数字和还没办完的事别删掉。”
- **排 Word 公文**：“这份通知的内容已经定好了，帮我直接排成规范的公文 Word 发我。”

> **两个实用小技巧**：只要干净正文、不想要开场白和文末解释，顺手补一句 **“只给正文”**；改旧稿或压字数时，直接贴原稿并说清哪些数字或段落不能动即可。更多中英文日常示例见 [prompts.json](chinese-official-writing/examples/prompts.json)。

## 怎么实现的

- **分流路由 + 按需加载，又快又稳**：入口先按任务分流（短通知直出、发前审校、指定改字、完整起草、Word 排版），只读取当前文种对应的规则页，既减少无关上下文干扰，又保持响应速度。
- **硬事实零虚构 + 权限风险提醒**：主体、数字、日期、已办与待办状态严格以你给的材料为准，不替你编数据、不虚构审批结论；遇到明显事实打架或越权风险会先用 2–4 句简短提醒，由你最终拍板。
- **6 个零依赖 Python 3 工具脚本（无需安装第三方库）**：
  - `draft_length.py`：精确统计全文/正文字数与汉字数，支持一次完成硬限字与综合体检。
  - `prose_lint.py`：识别空话套话、标点层级、常见公文硬规范及公开稿手机号/身份证等脱敏线索。
  - `material_diff.py`：自动对账原始材料与成稿中的数字、日期（含 19xx/20xx 年）和书名号差异。
  - `edit_scope.py`：纯内存精确替换指定字句，涉敏或不落盘场景下不生成本地临时草稿。
  - `build_docx.py`：直接生成并校验符合 GB/T 9704-2012 基础版式的 `.docx` 公文文件。
  - `patch_docx.py`：在保留原样式和结构前提下完成既有 `.docx` 局部改稿（无脚本环境下仍可直接完成纯文本写稿与审校）。

## 安装

- **GitHub 源码安装**：前往 [2.2.0 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.0) 获取本版，将 `chinese-official-writing` 文件夹放入所用 AI 客户端的 Skill 目录。
- **WorkBuddy**：打开 [WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu) 直接添加，或下载 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.0/chinese-official-writing-2.2.0-workbuddy.zip)。
- **SkillHub / ClawHub**：可分别在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing) 和 [ClawHub](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing) 商店直接安装（各商店审核与同步状态以平台页面为准）。

## 进阶选择（同作者）

本免费开源版专注日常公文、工作材料与新闻稿件的文本起草、改写、降 AI 味、基础 Word 排版与发前轻审校。如果你需要**成品级复杂红头与表格模板深度保真修订、更完整的交付级 Word 文档制作，或长文深度审校把关**，可在 WorkBuddy 市场按需选用同作者的进阶付费版 **「中文公文写作 Pro」**。

## 版本与许可

- 当前版本：**2.2.0**（1.x 归档版本 **1.6.36** 保留在 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) 分支）。
- 开源协议：[MIT License](LICENSE)，允许修改、分发和商业使用，请保留版权及许可声明。
- 问题反馈：请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（仅附可公开的脱敏材料与预期结果）。
