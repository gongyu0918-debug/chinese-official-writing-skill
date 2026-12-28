# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.5.9-blue)](chinese-official-writing/README.md)
[![ClawHub downloads: 15,127](https://img.shields.io/badge/ClawHub%20downloads-15%2C127-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 61.4w](https://img.shields.io/badge/SkillHub%20downloads-61.4w-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 10.52w](https://img.shields.io/badge/WorkBuddy%20installs-10.52w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

帮 AI 写出更规范、少修改的中文公文、工作材料和新闻稿，支持公文审校与规范 Word 导出。

## 为什么做这个 Skill

市面上的公文写作 Skill 不少，做法大多一样：给模型一套格式和写作规则，让它照着套出一篇像模像样的稿子。流程看着很顺，但在老笔杆子眼里，写出来的往往只是个空壳。

举三个最容易踩的坑：

- **向上级要经费**：今年上级指标加重，你找模型写经费请示，它十有八九会写成“因指标加重，现申请经费，待经费到位后立即组织整修”。事实看着没错，但真报上去大概率要挨批——话里话外要么像在怪上级指标定高了，要么显得自己离了加钱就干不成事；末了那句“钱到位才开工”，听着更像在要挟：“钱不到就不干活是吧？”
- **向公众发通报**：模型顺手写出“目前尚不清楚事故原因，相关维护工作尚未进行”。这是事实，却不是责任部门能这么说出口的事实——你是主管单位，两手一摊说“不清楚、还没干”，老百姓看着只会觉得你根本不想管。
- **写整改与处置报告**：把一堆排查和修复记录丢给模型，它往往不顾收文方最关心的“核心问题改净没、以后怎么防再犯”，直接按 1、2、3、4 平铺成一份“报菜名”式的流水账——光写“补了校验、做了加固、优化了配置”，既看不出哪条回应原通报的主问题、哪条是自查附带发现，也不写谁牵头、组织谁干、谁来复测销号（见事不见人），收稿方一看就像交了份内部工单记录。

公文不只是词句、文风和格式像，更难的是背后那套**公文里的“人情世故”**——你是谁、稿子给谁看、话出口会不会把责任甩出去或把接稿人得罪了。这块 AI 天生很难悟透，本项目也只是尽量把这些分寸落进了规则里；**正式报送或公开前，仍请结合受文对象亲自把关权责。**

1.x 版本后期还遇到过一个挺有意思的坑：有一阵子规则越写越细，里面堆了不少“不……”“不能……”以及“直出”“收口”这类黑话，结果模型反而变谨慎了，发过去的 prompt 怎么写，它就把 prompt 换个说法原封不动丢回来——我管这种现象叫**“规则寒蝉效应”**。后来想明白，想让成稿自然、少一点 AI 味，规则本身也得先说人话。所以从 2.0 开始，我给规则做了不少减负，减少了连续否定式的硬约束，清掉了规则里的黑话和 AI 腔，更多鼓励模型结合常识和用户给的 prompt 合理展开。

## 核心特点

| 常见问题 | 直接让 AI 写 | 用这个 Skill |
| --- | --- | --- |
| **黑话空转** | “根据这一口径，我单位高效赋能，以六个抓手推动业务闭环。” | “统一核对标准后，38 条卡顿已修复 31 条，余下 7 条下月改造。” |
| **详略失衡** | “今年以来，120 座户厕完工 108 座，开展宣传 4 次、评出示范村 3 个，基础进一步巩固……（末段）另 3 处转运点缺口 26 万元。” | “当前有两处急需协调的难点：东片 320 户管网仅完工 110 户（34.4%），3 处转运点尚有 26 万元缺口。常规 120 座户厕已完成 108 座。” |
| **对上越位** | “建议市政府高度重视，务必于本月底前统筹落实专项资金，确保整改到位。” | “建议统筹安排专项资金予以支持，具体额度与推进节点请市政府审定。” |
| **冗余叠甲** | “拟申请经费 180 万元；需要说明的是，我单位本年度不新增财政预算，也不据此要求更多补贴，更不构成后续追加依据。” | “拟从本年度信息化专项结余中统筹调剂 180 万元（存储 120 万、链路 60 万），不再另行申请追加预算。” |

<details>
<summary>查看更多场景对比</summary>

| 常见问题 | 直接让 AI 写 | 用这个 Skill |
| --- | --- | --- |
| **隐性要挟** | “我单位收到项目款后，立刻按指标推进监测工作。” | “前期准备正同步推进，经费批复后即组织实施。” |
| **权责失衡** | “目前尚不清楚事故原因，相关维护抢修工作尚未进行。” | “现场已采取临时保障措施，事故原因正联合核查、抢修同步衔接，进展将及时向社会公布。” |
| **措施流水账** | “1.补齐查询校验；2.加固写操作接口；3.清理历史缓存；4.下步加强学习、压实责任、完善巡检。” | “针对通报指出的越权问题，技术负责人已组织研发补齐服务端校验并由测试独立复测；延伸排查另行发现的同类隐患一并加固。下步面向全员开展警示教育、技术岗专项考核，并定专人常态巡检。” |
| **总结无头无尾** | “（一）做好日常办文与台账整理。全年处理收发文 600 余件…… 二、存在不足：1.业务钻研不够深。 三、明年打算：1.加强学习；2.提高效率。” | “（一）做好日常办文与台账整理。全年我具体承担收发文 600 余件…… 二、存在不足：回顾全年工作，在完成日常任务的同时，我也清醒看到自身仍存在两方面短板…… 三、明年打算：结合岗位实际和上述不足，明年我计划重点做好两项改进…… 新的一年，我将继续立足本职岗位把日常工作做实做细。” |

</details>

写完后顺手核对字数、算账和敏感信息，默认一并给出排好版的规范或国标红头 Word——严格保留来表原有栏位、跨页不断表，也支持直接在原 Word 上留修改痕迹、加批注。

## 效果示例

![公文 Word 红头请示示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.6/demo-gbt9704-qingshi-preview.png)

<details>
<summary>查看示例提示词 · Antigravity · Gemini 4 Neon · Extra High</summary>

> 我想写份政务云异地灾备预算调整请示，青岚市大数据中心报青岚市政府办公厅，2026年12月12日落款，导出带红头和版记的 Word。原预算320万、拟调增151万（存储82万、链路41万、安全28万，拟从本年度信息化专项结余统筹调剂），覆盖率从20%提到35%，文号青数请〔2026〕14号，签发人周明远，抄送青岚市财政局和青岚市审计局，目前已做完内部技术论证、机房部署方案细化和设备选型准备。

</details>

## 安装使用

1. **商店一键安装**：前往 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)（国内直连推荐）、[WorkBuddy](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu) 或 [ClawHub](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing) 直接安装。
2. **让 AI 助手从 GitHub 拉取安装**：把下面这句话直接发给你的 AI 助手，它会自动拉取并装好（也可前往 [Releases 最新版](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/latest) 手动下载压缩包放入技能目录）：
   > 帮我把 https://github.com/gongyu0918-debug/chinese-official-writing-skill 里的 chinese-official-writing 安装到技能目录

## 构建方法

最早打磨这套 Skill 时，主要靠收集真实公文充当标尺，再由作者亲自逐篇核改校准。起步阶段这样很管用，但个人精力和覆盖面终归有限，规则变多之后，很难单靠肉眼判断每次改动有没有引入新的副作用。

后来我引入了独立的模型冷审，并整理出一套九维公文审核体系，覆盖接稿人靶向与由头因果、权责站位与落人落事落验、结构主次与标题规范、算术口径与图文前后自洽、信息最小化与公开隔离、语气分寸与承诺边界、用词精准与去 AI 腔、版式视觉呈现，以及分级定性与反误杀。到这一步，规则维护才真正从零散堆砌上升到了成体系的公文逻辑。

但只靠写明的规则清单还不够。于是在此基础上，我又构建了一个对抗测试器（Adversarial Tester），取名叫**“严格收稿员”**。它的目标和写稿 Skill 的考核指标完全相反，没有任何确定规则，采取的是**有罪推定**：默认送审的稿子一定是 AI 写的，必须想方设法从字里行间找齐疑似机器生成、权责失当或经不起推敲的证据。由此整个迭代分成了两层：已经写清的已知公文规则称为**表内**，主要用来守底线、防回退；尚未写成条款、藏在潜空间与真实行文习惯里的隐性联系称为**表外**，表外挖出来的问题才是技能真正需要改进的方向。走到这一步，技能迭代有了质的飞跃。

不过，我们不能让 AI 自己评自己、陷入左脚踏右脚的循环，包括严格收稿员在内的所有标尺本身也必须接受校准。因此，我对真实公文进行了分类收集与质量标注，把一字未改的真实公文直接送进严格收稿员和冷审体系手里，用它对真稿的误判结果反向校准评审标尺与写作规则。这套双环校准与对抗评测的通用方法论和评测引擎，已单独整理开源为 [淬文 · RedPen](https://github.com/gongyu0918-debug/redpen-skill)。

## 已知局限

- **复杂版式上限**：Word 导出基于自研 XML 排版脚本，单稿单红头与常规表格已优化得很稳；遇到多机关联合红头等复杂红头，或需严格照搬复杂单位原稿时，细节还原可能不到位。若遇到上限或阻碍，欢迎向作者反馈。
- **超长稿单次写作稳定性**：对于 2 万字以上的稿件，受上下文限制与模型注意力衰减影响，一次成稿后半段对主次的把控稳定性会略有下降，建议分段起草后再统稿。
- **模型适配差异**：主要基于领先的闭源与开源主流模型调优，小模型及未覆盖模型效果可能打折扣；GPT 系列在涉权责表述时叠甲较重。目前实测写稿最好的是 **Gemini 4 Neon**，开源模型里最好的是 **DeepSeek V4.1 Flash-1214**。

## 专业版

**免费版会长期持续更新，绝不会故意阉割或人为限制任何能力。** 同作者专业版是在免费版规则基础上的更深度优化，经历了更多轮真实业务校准与系统评测，并拓展了多红头文件混排、照着单位复杂原样排版，以及带大量数据和复杂合并表格等高阶排版能力，有进阶需求可按需选用：

- **Pay Skill**：前往 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/official-writing-pro) 或 [GitHub 客户端](https://github.com/gongyu0918-debug/official-writing-pro-client) 安装，写稿和审校跑在云端、不占自己模型额度且免装字体，支持支付宝 AI 付或在 [爱发电主页](https://afdian.com/a/dianzhihudie)「商品」区购买激活码。
- **WorkBuddy 离线付费 Skill**：若你习惯使用 WorkBuddy，可以尝试该版本，前往 [WorkBuddy](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR) 安装，**推广期定价 6 元/永久使用**，支持七天无理由退货。

<details>
<summary>查看专业版排版实拍</summary>

![专业版实拍：单机关正式红头、多机关联合红头、套红签报呈批单与复杂表格附件横排](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.3.7/demo-pro-capabilities-showcase.png?v=2)

</details>

## 使用反馈与支持

欢迎优先在 GitHub 提交问题和改进建议，也可以在 SkillHub 评论区或通过 WorkBuddy 作者主页联系作者：

- **GitHub 社区（优先）**：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)
- **SkillHub 评论区**：[中文公文写作](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
- **WorkBuddy 内反馈**：前往 WorkBuddy 内作者主页，点击页面下方的**联系方式**直接反馈
- **赞助开源**：如果这个开源项目帮到了你，欢迎在 [爱发电](https://afdian.com/a/dianzhihudie) 支持持续更新

---

**声明与许可**：本工具生成的内容与红头样式仅为拟稿参考，正式使用前请按单位流程审核、保密审查并依法合规使用。技能目录 `chinese-official-writing` · 当前版本 **2.5.9** · [MIT License](LICENSE)
