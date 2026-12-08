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

## 效果对照样例（原始散料 → 纯净成稿）

**输入（2026年3月12日办公室工作群零散记录）：**

> 帮我整理成一份正式通知，直接能发给各部门：
> 信息中心这周核查发现，部分办公电脑存在弱口令，还有几个U盘没登记。办公室定了下周五（3月20日）下午5点前，各部门把本部门电脑弱口令、未登记移动存储介质和离职人员办公账号都清理排查一遍。填好自查台账盖章交信息中心305室，或者走OA发信息中心李敏（电话0571-80001234）。另外具体抽查时间还没定，后面另行通知。

**输出（默认直出，无开场白、无 Markdown 修饰、无空洞套话、如实保留待定项）：**

```text
关于开展办公网络安全自查的通知

各部门：

近期核查发现，部分办公终端存在弱口令、移动存储介质未登记等问题。为消除安全隐患，现就开展办公网络安全自查有关事项通知如下：

一、自查重点
各部门全面排查本部门办公电脑弱口令情况，补齐未登记U盘等移动存储介质台账，并同步清理离职人员办公账号。

二、报送要求
请各部门于3月20日（星期五）17:00前，将自查台账盖章后报送信息中心305室，或通过OA系统报送信息中心李敏（联系电话：0571-80001234）。

抽查时间另行通知。

办公室
2026年3月12日
```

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
