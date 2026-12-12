# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.3.2-blue)](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.3.2)
[![ClawHub downloads: 13,899](https://img.shields.io/badge/ClawHub%20downloads-13%2C899-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 568,449](https://img.shields.io/badge/SkillHub%20downloads-568%2C449-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 8.45w](https://img.shields.io/badge/WorkBuddy%20installs-8.45w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**覆盖党政公文、日常工作材料、新闻稿与 GB/T 9704 国标 Word 排版（配套纯本地算账核校、原位修订与直出 `.docx` 脚本）——重点打磨老笔杆子最在意的公文“人情世故”、详略得当、去 AI 黑话与零编造底线。纯本地离线，零外联。**

## 为什么做这个 Skill

市面上的公文写作 Skill 不少，做法大多一样：喂给模型一套文种格式和写作规则，让它照着套出一篇像模像样的稿子。流程看着很顺，但在老笔杆子眼里，写出来的往往只是个空壳。

举两个最容易踩的坑：

- **向上级伸手要钱**：今年上级指标加重，你找模型写份经费请示，它十有八九会写成“因指标加重，现申请经费，待经费到位后立即组织整修”。事实看着没错，但真要这么报上去，大概率第二天就得被调岗——话里话外要么像在怪上级指标定高了，要么显得自己无能、离了加钱就干不成事；末了那句“钱到位才开工”，听着更像在要挟：“钱不到就不干活是吧？”
- **向公众发通报**：模型顺手写出“目前尚不清楚事故原因，相关维护工作尚未进行”。这是事实，却不是责任部门能这么说出口的事实——你是主管单位，两手一摊说“不清楚、还没干”，老百姓看着只会觉得你根本不想管。

公文从来不只是词句、文风、格式像，更难的是背后那套**公文里的“人情世故”**——你是谁、稿子给谁看、话出口会不会把责任甩出去或把接稿人得罪了。这块 AI 天生很难悟透，本项目也只是尽量把这些分寸落进了规则里；**大家真要拿去报送或公开前，务必自己盯着权责再看一遍，看清这篇稿子到底是给谁看的。**

## 重点打磨的三件事

- **公文里的“人情世故”与权责分寸**：按“谁写的、给谁看”做接稿人视角反向把关——向上、平级争取经费或配合时不抱怨任务重、不拿“批了才干”变相要挟；对外通报扛真责、不摊手抛“尚未/暂未/另行明确”；批复批而不包、批评通报重事实轻议论、对下部署暗中消化内部未定分歧；写新闻时则自动切回客观中立视角，不硬套公文腔。
- **主次分明、详略得当（打破 AI 平均用力）**：普通 AI 写公文最容易套固定三段、每条平均分配字数，写出来四平八稳却抓不住重点。本 Skill 按接稿人最急需拍板或办理的事项硬筛材料——核心难题、请批事项与关键数据前置写透，无关背景和常规进展果断压短，各段依轻重有长有短、交代到位即句号停住，绝不为凑对称硬编空节或拖总结尾巴；细目多时自动归表，正文只提炼总盘与极值。
- **真稿校准的去 AI 味与去黑话**：拿 102 篇公开真稿实测校准用词，把“拉齐、颗粒度、打法、痛点”等纯职场黑话直接换实词，把“逐项、环节、到位、进一步”等高频稳妥词控频降温；守住零编造底线，不乱补数据、依据和审批结论，把散乱材料压成干净短句。

## 实拍示例

**示例提示词**：我想写份政务云异地灾备预算调整请示，青岚市大数据中心报青岚市政府办公厅，2026年12月12日落款，导出带红头和版记的国标 Word。需求是原预算320万、拟调增151万（存储82万、链路41万、安全28万，拟从本年度信息化专项结余统筹调剂），覆盖率从20%提到35%，文号青数请〔2026〕14号，签发人周明远，抄送青岚市财政局和青岚市审计局，目前已做完内部技术论证和机房部署方案细化。注意立足本职写好前期准备和推进安排，别写“钱到位才开工”或“上线时间另行明确”这类推脱话。

**成品效果**：

![国标 GB/T 9704-2012 电子红头请示 Word 直出实拍](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.2/demo-gbt9704-qingshi-preview.png)

> 日常写稿与基础国标排版用免费版就够；如果日常出件量大、红头与机关表单类型杂，或想把权限利害和复杂版式一次把稳省时间，可看 [专业版区别](#进阶需求专业版)。

## 试试这样用

- **经费请示 + 国标 Word**：“帮我写一篇政务云扩容经费请示，青岚市数据局报青岚市人民政府，2026年10月15日落款，导出带红头的国标 Word。需求是申请180万（存储120万、链路60万），签发人周明远。不要写‘钱到位才开工’这类要挟话，也不要编没提的依据。”
- **进展报告（直面难点）**：“帮我写一篇老旧小区改造前三季度进展报告，青岚市住房城乡建设局报青岚市人民政府，2026年10月15日落款。需求是计划60个、开工54个、完工28个，难点是管线迁改慢，把难点放前面。不要写空洞套话，没给的原因不要瞎猜。”
- **会议通知直出**：“帮我写一篇数字政务推进会通知，青岚市办2026年10月14日发给各区县和有关部门。需求是10月21日上午9:30在行政中心3号会议室开会，分管负责人参会，16日17点前 OA 报回执。不要加考核通报要求。”

> 不知道怎么开始？直接问一句 **“我想写份请示/通报，该怎么说？”**，或照着万能三段式直接对 AI 说 **“帮我写一篇 XXX，需求是 XXX，不要写 XXX”**（不用传文件）；只想先搭框架说 **“先出参考样稿”**，只审不改说 **“帮我把把关，别改正文”**。

## 极速安装

- **WorkBuddy / SkillHub / ClawHub**：点击顶部对应平台徽章，打开商店页一键添加（WorkBuddy 亦可从发布页获取 [WorkBuddy 适配包](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.2/chinese-official-writing-2.3.2-workbuddy.zip)）。
- **GitHub 本地安装**：从 [2.3.2 发布页](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/tag/2.3.2) 下载并将 `chinese-official-writing` 文件夹放入客户端 Skill 目录（纯文本写审零依赖；装有 Python 3 时自动启用字数精算、算账核查与 `.docx` 能力）。

## 进阶需求：专业版

日常写请示、报告、通知，做改写润色、去 AI 味和基础国标 Word 导出，**本开源免费版已经够用**。如果你平时任务多、出件量大、红头表单种类杂，想省掉反复调格式的时间并把权限利害和长文核稿把得更严，可按使用环境选用同作者的专业版：

| 办公室常见麻烦 | 专业版能帮你省的事 |
| --- | --- |
| **任务多、时间紧，调格式最耗人** | 直接出精校成品 Word 与分页 PDF，省去反复调版心、行距、红头位置与分页错位的返工时间 |
| **格式千奇百怪，红头和机关表单老出错** | 内置 12 套国标与机关表单模板（上行签发人、联合红头、党政红星、信函、命令、抄告单、签报呈批单、工作简报），宽表自动另面 A4 横排，批量出件不踩格式坑 |
| **拿不准权限和利害关系，怕越权踩雷** | 强化接稿人视角权责预审与双轮红笔深审，覆盖党建纪检、巡视审计、财政绩效、招采与突发安全，发文前帮盯权限越界、利害分寸与涉政安全 |
| **长篇汇报、复杂材料怕文中有问题，缺专业审校与逻辑比对** | 万字长文建立事实台账做专业审校与逻辑比对，深查跨章数字矛盾、统计差错与合规依据，并支持在既有 Word 上保真精修与加原生批注 |

- **WorkBuddy 客户端用户**：**[中文公文写作专业版（WorkBuddy）](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)**（`chinese-official-writing-pro-workbuddy`）——本地默认直出成品 Word，支持写前逐题补缺、原壳无损精修与万字长文六维深审；**推广期定价 6 元，一次性买断、无订阅**。
- **通用 Skill 客户端用户（SkillHub / OpenClaw / Claude Code 等）**：**[中文公文写作 Pro（SkillHub 云端直出版）](https://skillhub.cn/skills/user_f3d82da7/official-writing-pro)**（`@user_f3d82da7/official-writing-pro`）——云端直出成品正文、12 套国标红头 Word 与真字体分页 PDF，规则模板云端热更新免重装，**新设备支持免费体验，线下引导 0 消耗，按次与月卡方案详见 SkillHub 商店页**。

![开源免费版与专业版同稿单页排版对比](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.2/demo-free-vs-pro-page1-compare.png)

<details>
<summary><b>隐私安全与常见问题（点击展开）</b></summary>

<br>

- **使用本 Skill 时，作者能看到我的稿件吗？** **绝对不会。** 本项目仅含开源提示规范与本地离线 Python 标准库脚本，无任何服务器、埋点或外联回传逻辑；对话内容仅发往你所选用的 AI 客户端与大模型服务商（涉密或未脱敏敏感材料切勿输入公网模型，配合内网私有模型则全程不出内网）。
- **会自己编造数字、日期或审批结论吗？** 不会。凡提供真实材料、旧稿或具体事项，主体、数字、日期与已办/待办状态严格据实保留；仅在明确要求“参考样稿/搭框架”时才补齐示例场景并在文末注明拟生成提示。
- **没有 Python 环境能用吗？** 可以。纯文本起草、改写、去 AI 味与人工把关完全不依赖本地脚本；具备 Python 3 时自动启用字数精算、算账核查与 `.docx` 能力。

</details>

---

**使用须知与许可**：本工具仅供文稿起草与核稿辅助，正式报送或公开前须由使用方完成事实、权责、合规与保密审查并承担文稿责任。当前版本 **2.3.2**（1.x 归档见 [legacy/1.x](https://github.com/gongyu0918-debug/chinese-official-writing-skill/tree/legacy/1.x)）· [MIT License](LICENSE) · 反馈交流：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)（请先脱敏）。
