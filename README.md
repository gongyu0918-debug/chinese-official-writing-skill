# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.1.11-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.1.11)
[![ClawHub downloads: 12,946](https://img.shields.io/badge/ClawHub%20downloads-12%2C946-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 524,978](https://img.shields.io/badge/SkillHub%20downloads-524%2C978-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy usage: 7.58w](https://img.shields.io/badge/WorkBuddy%20usage-7.58w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

下载量更新于 2026-12-01。取自各平台公开统计接口。

[WorkBuddy](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)（公开分享页快照，2026-12-01）：使用量约 **7.58 万**，安装量约 **6.96 万**。

用于中文公文、事务性材料、工作材料、新闻消息和新闻评论的起草、改写、压缩、润色、审核及 Word 正文整理。

## 适用场景

- 公文：申请、请示、报告、通知、函、批复、意见、决定、公告、通告、纪要等。
- 事务与工作材料：采购、整改、反馈、说明、公示、方案、制度、总结、调研、政务信息、工作简报、先进事迹、签报呈批、组织鉴定、人员考察、会议记录、承诺书、工作交接、礼仪书函、讲话和述职等。
- 事务专项：证明和介绍信、授权委托、会务筹备与参会材料、交办催办、调研访谈提纲、绩效自评。
- 新闻与技术材料：新闻消息、编者按、新闻评论、可研、审查、技术需求及算力专项材料。
- 修改与复核：压缩、扩写、润色、去口语化、降 AI 味、文种与格式检查、审核后改稿。
- Word 整理：内置零依赖 Python 3 脚本支持直接生成/核验 GB/T 9704-2012 公文 `.docx`，也支持对既有红头/表格模板保真局部改稿与写入 Word 原生修订和批注（也可结合宿主文档工具处理）。

## 安装

从 [GitHub 2.1.11 源码](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.1.11) 获取本版，将 `chinese-official-writing` 文件夹放入所用应用的 Skill 目录。

WorkBuddy 用户可打开[分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)，或下载[无 Hooks 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.1.11/chinese-official-writing-2.1.11-workbuddy.zip)，包内包含完整规则、脚本及平台入口。

[SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing) 和 [ClawHub](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing) 提供商店安装；本版发布号为 2.1.11，各商店可用版本及审核状态以平台实际结果为准。篇幅统计、文稿体检、自动对账、规范 Word 生成与既有模板修订批注均仅依赖 Python 3 标准库（零第三方依赖）。

## 使用

不用背提示词——把零散记录、会议要点、旧稿直接发过来，像平时跟同事交代一样说清用途就行。有旧稿时，顺带说一句用哪一版、哪些不能改。

- **群发通知**：“周五下午2点半在302开信息安全培训，各部门来2个骨干，自带电脑提前10分钟签到，帮我写个150字以内的通知发群里。”
- **降 AI 味**：“这段汇报AI味太重了，帮我改得自然点，里面的数字别动。”
- **散料整总结**：“这几个月的零散工作记录我贴给你，帮我理成一份工作总结，下周汇报要用。”
- **理纪要/抄告**：“帮我把刚开会的记录理成会议纪要，顺便把需要转给财务处办的两件事单拎出来。”
- **精准改几个字**：“只把回执联系人王老师改成李老师，别的字、标点和空行一个都别动。”
- **长稿压字数**：“这份汇报写太长了，领导只要400字以内，帮我压一下，关键数字和还没办完的事别删掉。”
- **发前把把关**：“这份稿子快要发出去了，帮我把把关，看看有没有写错的地方，或者哪里读着别扭。”
- **排 Word 公文**：“这份通知的内容已经定好了，帮我直接排成规范的公文 Word 发我。”

字数要求、发给谁、或者不需要多余解释的话，顺手补一句“只给正文就行”。

仅对正文限字时，正文单独计数，标题、主送、落款和附件按各自用途保留；检查完整交付稿时一并核对这些部分。整稿字数在范围内，不能代替正文达到要求。

更多日常中英文示例见[八组中英文示例](chinese-official-writing/examples/prompts.json)。

## 写作说明

稿件应围绕本次行文目的安排主次：申请、请示讲清请求批准的事项、理由、主要内容和资源；报告讲清需要了解的进展、问题及判断依据；评论围绕中心判断展开论证。关键内容依据材料写具体，背景、例子、反面观点和边界说明为其提供支撑。用户要求的必列事实、模板和必要的不同观点完整保留。详略以本次用途和材料为依据，长稿同样需要充分说明核心内容。

想指定重点和篇幅分配时，照平时说话交代就行，比如：“帮我把这份立项申请理顺一下，正文重点写为什么要做、做什么和要多少钱，技术细节挪到附件里，原来的数字别改。”

有正文和附件时，正文说明本次事项、关键动作与作用，附件集中说明完整过程和细目；审批或理解所需的摘要、关键数字可以两处对应。用途分析与已发生的用户行为、调查测算分别表达，已提供的记录和判断按原状态保留。

审校意见应区分有依据的错误、待核信息和可选表达建议。不同职责、主要标的与整包金额、旧值与新值分别核对；未核实的字段不直接补成确定值，数值差额也不能单独决定应修改哪一项。

验收材料按用途和行文关系区分申请、组织验收、专家意见与审批答复，围绕本次验收范围、交付事实和已有结论组织，合同总额与本次金额分别表达。建议、提案办理答复逐项回应所提事项，分清已有措施与拟议安排；应急预案将响应条件、动作和有权主体对应起来。请提供实际材料及单位要求，地方流程和专属时限按其适用范围处理。

经费材料按本次用途写作：预算或决算说明交代费用构成和资金状态；申请、拨付或报销交代需要办理的事项。预算额度、合同金额、拟支付额和已支付额分别表述。沿用历史材料另拟时效性通知或提醒时，请提供本次起草时点和日期要求，原件日期与新稿日期分别核对。

政务信息围绕一项进展、做法或问题组织，完整简报可按栏目编排多条信息；期号和编发信息请提供单位模板。先进事迹以代表经历和具体贡献突出个人或集体特点，人称、简介与详细材料的篇幅按本次要求分别处理；推荐名额与最终入选名额分别说明。

签报与呈批件按正文的请批、汇报或说明用途组织，呈报意见、拟办意见与已有批示分别归属；编号和签批栏目沿用单位模板。组织鉴定以岗位、学习或实习表现及具体事例支持评价，正式干部考察按适用要求核对考察内容和已有程序结论。会议记录保留讨论过程与发言归属，纪要按本次议定事项整理。

感谢、邀请、慰问和贺信分别突出本次来意及相关事项；邀请函按材料写清活动时间地点、参与方式及回执、费用等安排。单方承诺对应具体事项、条件和责任；交接材料对应在办事项、移交内容与接收状态。表单字段、署名日期及签署要求请提供实际模板。

Word 默认采用单位模板或默认样式；明确要求正式国标时另核对应规范。仅排版且要求保留文字时，原有标点、接排标题和段落保持；需要拆段或改写可明确授权。

反馈时提供原始要求和完整稿件，指出应重点说明的事项及需要压缩的段落，可据此调整主次、段落作用和详略。

## 版本与许可

GitHub 当前版本为 **2.1.11**。1.x 最后版本 **1.6.36** 保留在 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x) 分支。

本项目采用 [MIT License](LICENSE)，允许修改、分发和商业使用，请保留版权及许可声明。

反馈问题请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)，仅附可公开的材料、稿件及预期结果。
