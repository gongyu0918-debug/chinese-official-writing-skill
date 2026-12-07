# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.2.4-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.4)
[![ClawHub downloads: 13,345](https://img.shields.io/badge/ClawHub%20downloads-13%2C345-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 544,213](https://img.shields.io/badge/SkillHub%20downloads-544%2C213-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 7.77w](https://img.shields.io/badge/WorkBuddy%20installs-7.77w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

让 AI 像熟悉机关和企事业单位文字工作的同事一样，帮你起草正式公文、整理零散材料、去掉“AI 味”、做发前把关审校，并直接导出规范公文 Word。

## 核心能力

- **正式公文与日常工作材料起草**：覆盖请示、报告（含突发事件初报/续报/终报）、通知、通告、通报、公告、公示、意见、决定、函、复函、批复、会议纪要，以及工作总结、方案、制度、情况说明、签报、讲话稿、主持词、述职、调研、采购与技术需求等常见文书。
- **散料整稿、压字数与去“AI 味”**：把微信记录、会议流水账或旧稿理成规整文稿；删掉“随着……蓬勃发展”“多措并举赋能抓手”这类空洞套话和多余免责尾巴，保留应有的公文体例，不乱改原有数字和事实；支持按字数上限压缩，也支持只改指定字句、其余原封不动。
- **发前轻审校把关**：发出去之前帮你核查文种和行文对象对不对、前后数字和结论有没有打架、合计和百分比/百分点算得对不对、常见易混词（如“截至/截止”“启事/启示”“部署/布署”）有没有用错，以及对外稿里的手机号、身份证号等敏感信息；没硬伤就直说可用，不硬凑废话意见。
- **新闻稿件与规范 Word 排版**：支持新闻消息、活动通稿、编者按与新闻评论，保持新闻写法不串公文汇报腔；支持直接生成符合 GB/T 9704-2012 基础版式的 `.docx` 公文，也能在已有 Word 模板里做局部文字更新。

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
>
> 更多中英文日常示例见 [prompts.json](chinese-official-writing/examples/prompts.json)。

## 工作原理与内置工具

- **先分场景，再按需读规则**：接到任务后会先区分短通知直出、发前审校、指定改字、完整起草和 Word 排版，只读取当前文种对应的规范页，不把几十类无关规则一股脑塞进上下文，既稳又快。
- **严格守事实，有风险先提醒**：主体、数字、日期以及已办/待办状态严格以你给的材料为准，绝不替你编造数据或审批结论；发现明显事实冲突或越权风险时，先用两三句话提醒，由你决定口径。
- **6 个开箱即用的 Python 3 辅助脚本（无需安装第三方库）**：
  - `draft_length.py`：精确统计全稿或正文字数与汉字数，支持一次完成限字核对与综合检查。
  - `prose_lint.py`：排查套话空话、标点层级、常见公文规范错漏，以及对外稿里的个人敏感信息。
  - `material_diff.py`：自动比对原始材料与成稿中的数字、日期（含年份）和书名号差异，防止抄错写漏。
  - `edit_scope.py`：支持在内存中完成指定字句精确替换，涉敏场景下不生成本地临时文件。
  - `build_docx.py`：直接生成并校验符合 GB/T 9704-2012 基础版式的 `.docx` 公文文件。
  - `patch_docx.py`：在保留原样式和版式结构的前提下完成既有 `.docx` 局部改稿（无脚本环境下仍可直接完成纯文本写稿与审校）。

## 获取与安装

- **GitHub 源码安装**：前往 [2.2.4 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.4) 获取本版，将 `chinese-official-writing` 文件夹放入所用 AI 客户端的 Skill 目录。
- **WorkBuddy**：打开 [WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu) 直接添加，或下载 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.4/chinese-official-writing-2.2.4-workbuddy.zip)。
- **SkillHub / ClawHub**：可分别在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing) 和 [ClawHub](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing) 商店直接安装（各商店版本同步状态以平台页面为准）。

## 同作者进阶版

本免费开源版专注日常公文、工作材料与新闻稿件的起草、改写、去“AI 味”、基础 Word 排版与发前轻审校。如果你需要 **12 套国标红头/签报/简报模板排版、既有复杂 Word 无损修复与原位批注，或上万字长文深度审校**，可在 WorkBuddy 市场按需选用同作者的 **「中文公文写作专业版」**（`chinese-official-writing-pro-workbuddy`）。

## 使用须知

本工具仅用于公文、工作材料及新闻稿件的起草与核稿辅助，生成的文稿与审校意见仅供参考，不构成正式签发、行政决定或法律合规依据。请勿向模型输入涉密文件或未经脱敏的敏感信息；所有成稿在正式报送、印发或对外公开前，须由使用方完成事实数据核对、政策合规审查与保密把关，具体采用、修改及由此产生的文稿责任由使用者自行承担。

## 版本与许可

- 当前版本：**2.2.4**（1.x 归档版本 **1.6.36** 保留在 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) 分支）。
- 开源协议：[MIT License](LICENSE)，允许修改、分发和商业使用，请保留版权及许可声明。
- 问题反馈：请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（仅附可公开的脱敏材料与预期结果）。
