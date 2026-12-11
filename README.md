# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.2.9-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.9)
[![ClawHub downloads: 13,725](https://img.shields.io/badge/ClawHub%20downloads-13%2C725-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 563,324](https://img.shields.io/badge/SkillHub%20downloads-563%2C324-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 8.45w](https://img.shields.io/badge/WorkBuddy%20installs-8.45w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**把零散材料直接交给它，纯净直出地道公文、工作材料、新闻稿与 GB/T 9704 国标公文 Word——不编造数据、不套空话黑话、纯本地零外联。**

**示例提示词**：我想写份政务云灾备预算调整请示，报市政府办公厅，导出带红头和版记的国标 Word。需求是原预算320万、拟追加151万（存储82万、链路41万、安全28万），覆盖率从20%提到35%，签发人周明远，抄送市财政局和市审计局。注意还在走财政评审、上线时间未定，别写成已获批。

**成品效果**：

![国标 GB/T 9704-2012 电子红头请示 Word 直出实拍](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.5/demo-gbt9704-qingshi-preview.png)

## 能帮你做什么

| 高频场景 | 实际交付效果 |
| --- | --- |
| **正式公文与日常材料起草** | 覆盖请示、报告（含突发初/续/终报）、通知、通报、函、批复、纪要及总结、方案、制度、签报、讲话、新闻评论；默认直出干净成稿，无客套废话。 |
| **散料整稿、压字数与去 AI 味** | 微信流水账/会议记录一键成文；精准剥离空帽套话、互联网黑话与多余免责尾巴，支持严格限字与“只改指定字句、其余逐字不动”。 |
| **发前把关与表格报表核查** | 内置纯标准库报表体检脚本（直读 `.xlsx`/`.csv`/粘贴脏表自动算账汇总转表）；自动复算表格合计、百分比/百分点、跨段数字与日期倒挂、文种行文关系、易混词及外发稿脱敏；无硬伤直说可用。 |
| **国标 Word 直出与原位改稿** | 零第三方依赖直出 GB/T 9704-2012 `.docx`（普通稿/套打/电子红头/纪要，支持网格表与学术/调研三线表、表题单位表注防拆页），并支持在既有 Word 模板中保真替换、加原生修订与批注。 |

## 试试这样用

- **经费请示 + 国标 Word**：“我想写份政务云扩容经费请示，青岚市数据局报青岚市人民政府，2026年10月15日落款，导出带红头的国标 Word。需求是申请180万（存储120万、链路60万），签发人周明远。注意别编没提的依据。”
- **进展报告（直面难点）**：“我想写份老旧小区改造前三季度进展报告，青岚市住房城乡建设局报青岚市人民政府，2026年10月15日落款。需求是计划60个、开工54个、完工28个，难点是管线迁改慢。注意难点放前面，没给的原因别瞎猜。”
- **会议通知直出**：“帮我写份数字政务推进会通知，青岚市办2026年10月14日发给各区县和有关部门。需求是10月21日上午9:30在行政中心3号会议室开会，分管负责人参会，16日17点前 OA 报回执。注意简明利落，别加考核要求。”

> 不知道怎么开始？直接问一句 **“我想写份请示/通报，该怎么说？”**，我会发你一句极简示例照着说就行（不用传文件）；只想先搭框架说 **“先出参考样稿”**，只审不改说 **“帮我把把关，别改正文”**。

## 极速安装

- **WorkBuddy / SkillHub / ClawHub**：点击顶部对应平台徽章，打开商店页一键添加（WorkBuddy 亦可从发布页获取 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.9/chinese-official-writing-2.2.9-workbuddy.zip)）。
- **GitHub 本地安装**：从 [2.2.9 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.2.9) 下载并将 `chinese-official-writing` 文件夹放入客户端 Skill 目录（纯文本写审零依赖；装有 Python 3 时自动启用字数精算、算账核查与 `.docx` 能力）。

## 进阶需求：WorkBuddy 专业版

日常起草、去 AI 味、发前把关与基础国标 Word 导出，本开源免费版已经完整覆盖；如果你在 WorkBuddy 中高频处理复杂正式公文，可按需选用同作者的 **[「中文公文写作专业版」](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)**（`chinese-official-writing-pro-workbuddy`，目前定价 6 元，一次性买断，无订阅）：

- **12 套精校国标与机关表单模板**：WorkBuddy 默认直出成品 Word，覆盖联合红头、党政红星、信函、命令、抄告单、签报呈批单与工作简报，按墨迹上缘精校红头距与 28 字/行微缩版心，宽表自动另面 A4 横排。
- **既有复杂 Word 双路径精修**：支持原壳无损修复图片行距截断与复合页码域，或整件提取图文与合并单元格重排进国标模板。
- **写前补缺拟设与万字长文六维深审**：写前逐题引导补缺并做字段级拟设披露，长文自动建立事实台账，深度复核跨章矛盾、统计逻辑、现行法规、权威引文与涉政安全。

![开源免费版与专业版同稿单页排版对比](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.2.9/demo-free-vs-pro-page1-compare.png)

<details>
<summary><b>隐私安全与常见问题（点击展开）</b></summary>

<br>

- **使用本 Skill 时，作者能看到我的稿件吗？** **绝对不会。** 本项目仅含开源提示规范与本地离线 Python 标准库脚本，无任何服务器、埋点或外联回传逻辑；对话内容仅发往你所选用的 AI 客户端与大模型服务商（涉密或未脱敏敏感材料切勿输入公网模型，配合内网私有模型则全程不出内网）。
- **会自己编造数字、日期或审批结论吗？** 不会。凡提供真实材料、旧稿或具体事项，主体、数字、日期与已办/待办状态严格据实保留；仅在明确要求“参考样稿/搭框架”时才补齐示例场景并在文末注明拟生成提示。
- **没有 Python 环境能用吗？** 可以。纯文本起草、改写、去 AI 味与人工把关完全不依赖本地脚本；具备 Python 3 时自动启用字数精算、算账口径核查与 `.docx` 能力。

</details>

---

**使用须知与许可**：本工具仅供文稿起草与核稿辅助，正式报送或公开前须由使用方完成事实、合规与保密审查并承担文稿责任。当前版本 **2.2.9**（1.x 归档见 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x)）· [MIT License](LICENSE) · 反馈交流：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（请先脱敏）。
