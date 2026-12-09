# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.2.7-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.7)
[![ClawHub downloads: 13,563](https://img.shields.io/badge/ClawHub%20downloads-13%2C563-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 555,306](https://img.shields.io/badge/SkillHub%20downloads-555%2C306-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 8.1w](https://img.shields.io/badge/WorkBuddy%20installs-8.1w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**把零散材料直接交给它，纯净直出地道公文、工作材料、新闻稿与 GB/T 9704 国标公文 Word——不编造数据、不套空话黑话、纯本地零外联。**

**示例提示词**：帮我向市政府办公厅打一份政务云灾备预算调整请示，原预算320万、拟追加151万（存储82万、链路41万、安全28万），覆盖率从20%提到35%，还在走财政评审、上线时间未定，签发人周明远，抄送市财政局和市审计局，直接出带红头和版记的国标 Word。

**成品效果**：

![国标 GB/T 9704-2012 电子红头请示 Word 直出实拍](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.5/demo-gbt9704-qingshi-preview.png)

*一句自然语言输入，内置零依赖引擎一次完成单主送校验、百分点规范换算、电子红头、楷体签发人、经费明细表、版记抄送与双面奇偶页码排版。*

## 能帮你做什么

| 高频场景 | 实际交付效果 |
| --- | --- |
| **正式公文与日常材料起草** | 覆盖请示、报告（含突发初/续/终报）、通知、通报、函、批复、纪要及总结、方案、制度、签报、讲话、新闻评论；默认直出干净成稿，无客套废话。 |
| **散料整稿、压字数与去 AI 味** | 微信流水账/会议记录一键成文；精准剥离空帽套话、互联网黑话与多余免责尾巴，支持严格限字与“只改指定字句、其余逐字不动”。 |
| **发前把关与表格口径核查** | 自动复算表格合计、百分比/百分点、跨段数字与日期倒挂、文种行文关系、易混词及外发稿手机号/身份证号/修订痕迹脱敏；无硬伤直说可用。 |
| **国标 Word 直出与原位改稿** | 零第三方依赖直出 GB/T 9704-2012 `.docx`（普通稿/套打/电子红头/纪要），并支持在既有 Word 模板中保真替换、加原生修订与批注。 |

## 复制即试（无需背提示词，平时也可直接贴聊天记录/旧稿/Word）

- **会议通知直出**：“以青岚市人民政府办公室名义写一份下周三9:30在青岚市行政中心3号会议室召开数字政务推进会的通知，主送青岚市各区县政府和有关部门，要求分管负责人参会、本周五17时前经OA报送回执。”
- **经费请示 + 国标 Word**：“以青岚市数据管理局名义向青岚市人民政府写一份申请政务云容灾扩容经费的请示，总预算180万元（存储扩容120万元、链路加固60万元），签发人周明远，导出带电子红头的国标公文Word。”
- **进展报告去套话**：“以青岚市住房城乡建设局名义向青岚市人民政府起草老旧小区改造前三季度进展报告：年度计划60个，已开工54个、完工28个，突出难点是管线迁改协调慢，要求平实精炼、不要AI套话。”

> 还没有具体数据、只想先搭框架？直接说 **“先出个冬季消防检查通知的参考样稿”**；只审不改直接说 **“帮我把把关，别改正文”**。

## 极速安装

- **WorkBuddy / SkillHub / ClawHub**：点击顶部对应平台徽章，打开商店页一键添加（WorkBuddy 亦可从发布页获取 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.7/chinese-official-writing-2.2.7-workbuddy.zip)）。
- **GitHub 本地安装**：从 [2.2.7 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.7) 下载并将 `chinese-official-writing` 文件夹放入客户端 Skill 目录（纯文本写审零依赖；装有 Python 3 时自动启用字数精算、算账核查与 `.docx` 能力）。

## 进阶需求：WorkBuddy 专业版

日常起草、去 AI 味、发前把关与基础国标 Word 导出，本开源免费版已经完整覆盖；如果你在 WorkBuddy 中高频处理复杂正式公文，可按需选用同作者的 **[「中文公文写作专业版」](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)**（`chinese-official-writing-pro-workbuddy`，一次性买断，无订阅）：

- **同料一次出多稿**：一份材料同步产出不同受众文稿（如“领导决策请示 + 科室执行通知”）。
- **12 套精校国标模板与分页闭环**：按墨迹上缘精校红头距、28 字/行微缩版心，支持既有复杂 Word 无损修复与视觉分页核验。
- **万字长文深度把关**：写前缺口清单引导 + 上万字材料多轮审校返修。

![开源免费版与专业版同稿单页排版对比](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.7/demo-free-vs-pro-page1-compare.png)

<details>
<summary><b>隐私安全与常见问题（点击展开）</b></summary>

<br>

- **使用本 Skill 时，作者能看到我的稿件吗？** **绝对不会。** 本项目仅含开源提示规范与本地离线 Python 标准库脚本，无任何服务器、埋点或外联回传逻辑；对话内容仅发往你所选用的 AI 客户端与大模型服务商（涉密或未脱敏敏感材料切勿输入公网模型，配合内网私有模型则全程不出内网）。
- **会自己编造数字、日期或审批结论吗？** 不会。凡提供真实材料、旧稿或具体事项，主体、数字、日期与已办/待办状态严格据实保留；仅在明确要求“参考样稿/搭框架”时才补齐示例场景并在文末注明拟生成提示。
- **没有 Python 环境能用吗？** 可以。纯文本起草、改写、去 AI 味与人工把关完全不依赖本地脚本；具备 Python 3 时自动启用字数精算、算账口径核查与 `.docx` 能力。

</details>

---

**使用须知与许可**：本工具仅供文稿起草与核稿辅助，正式报送或公开前须由使用方完成事实、合规与保密审查并承担文稿责任。当前版本 **2.2.7**（1.x 归档见 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x)）· [MIT License](LICENSE) · 反馈交流：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（请先脱敏）。
