# 中文公文写作 Skill

[![Version](https://img.shields.io/badge/version-2.5.10-blue)](chinese-official-writing/README.md)
[![ClawHub downloads: 15,180](https://img.shields.io/badge/ClawHub%20downloads-15%2C180-2f80ed)](https://clawhub.ai/gongyu0918-debug/skills/chinese-official-writing)
[![SkillHub downloads: 61.5w](https://img.shields.io/badge/SkillHub%20downloads-61.5w-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
[![WorkBuddy installs: 10.52w](https://img.shields.io/badge/WorkBuddy%20installs-10.52w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261118nAUsKCiZKU2BcVQJ8NE7LL&share_way=link&sig=-5u190H_fC6YHhBu)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

帮 AI 写出更规范、少修改的中文公文、工作材料和新闻稿，支持公文审校与规范 Word 导出。

> **所有关乎写稿核心质量的高维写作逻辑，免费开源版都会同步更新、绝不藏私**；如果你认可这套工具、想低成本支持长期打磨，并获得**高频需求优先排期响应、进阶专版/旧稿承接、多视角深审与配套表格**，欢迎体验同作者 [**WorkBuddy 专业版（6 元一次性买断 · 永久更新 · 7 天无理由退货）**](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR)。

## 为什么做这个 Skill

市面上的公文写作 Skill 不少，做法大多一样：给模型一套格式和写作规则，让它照着套出一篇像模像样的稿子。流程看着很顺，但在老笔杆子眼里，写出来的往往只是个空壳。

举两个最容易踩的坑：

- **向上级要经费**：今年上级指标加重，你找模型写经费请示，它十有八九会写成“因指标加重，现申请经费，待经费到位后立即组织整修”。事实看着没错，但真报上去大概率要挨批——话里话外要么像在怪上级指标定高了，要么显得自己离了加钱就干不成事；末了那句“钱到位才开工”，听着更像在要挟：“钱不到就不干活是吧？”
- **向公众发通报**：模型顺手写出“目前尚不清楚事故原因，相关维护工作尚未进行”。这是事实，却不是责任部门能这么说出口的事实——你是主管单位，两手一摊说“不清楚、还没干”，老百姓看着只会觉得你根本不想管。

公文不只是词句、文风和格式像，更难的是背后那套**公文里的“人情世故”**——你是谁、稿子给谁看、话出口会不会把责任甩出去或把接稿人得罪了。这块 AI 天生很难悟透，本项目也只是尽量把这些分寸落进了规则里；**正式报送或公开前，仍请结合受文对象亲自把关权责。**

## 核心能力

- **写作心智与权责视角**：一般的公文写作技能，往往拿大量稿件去校准格式、往规则文档里堆砌表面规律，试图把字面条款当成写作铁律；但这样写出来的公文没有“心”——它只是在模仿规则，却不知道为什么要这么写。我们引入了比字词更高的写作维度：把隐藏在字里行间的**潜台词、权责边界与版面观感**真正带进起草过程，让模型先站准写稿人的位置、想清每一句话落地的分量，再落笔成文。
- **规则寒蝉效应**：1.x 版本后期遇到过一个挺有意思的坑：有一阵子规则越写越细，里面堆了不少“不……”“不能……”以及“直出”“收口”这类黑话，结果模型反而变谨慎了，发过去的 prompt 怎么写，它就把 prompt 换个说法原封不动丢回来。后来想明白，想让成稿自然、少一点 AI 味，规则本身也得先说人话。所以从 2.0 开始，我给规则做了不少减负，减少了连续否定式的硬约束，清掉了规则里的黑话和 AI 腔，更多鼓励模型结合常识和用户给的 prompt 合理展开。
- **去 AI 规则升级版——删除检测原则**：如果一个词、一句话，即使删了对文章主旨和叙事都没有什么太大的影响，那它就不该被保留。很多 AI 稿显得发虚，往往不是词不够漂亮，而是堆了太多删掉也不影响意思的空过渡和套话，用这条原则清一遍，行文立刻扎实很多。

## 效果示例

![公文 Word 红头请示示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.6/demo-gbt9704-qingshi-preview.png)

<details>
<summary>查看示例提示词 · Antigravity · Gemini 4 Neon · Extra High</summary>

> 我想写份政务云异地灾备预算调整请示，青岚市大数据中心报青岚市政府办公厅，2026年12月12日落款，导出带红头和版记的 Word。原预算320万、拟调增151万（存储82万、链路41万、安全28万，拟从本年度信息化专项结余统筹调剂），覆盖率从20%提到35%，文号青数请〔2026〕14号，签发人周明远，抄送青岚市财政局和青岚市审计局，目前已做完内部技术论证、机房部署方案细化和设备选型准备。

</details>

<details>
<summary>查看更多示例：个人工作总结 · 政府红头通知 · 信函式建议答复 · 专题会议纪要</summary>

### 个人年度工作总结

![个人年度工作总结示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-personal-summary-preview.png?v=2)

> **示例提示词** · Antigravity · Gemini 4 Neon · Extra High：帮我写一份2026年度个人工作总结，导出规范 Word。我是青岚市市政公用事业服务中心综合科科员林某，2026年12月25日落款。今年主要负责三块：一是日常收发文和会务，经手办文486件、筹备专题会和例会29场，重新理了公文流转台账，超时催办比去年少了近一半；二是12345政务热线市政类工单分转和盯办，全年跟办工单342件，按期办结338件，4件涉及跨区管网权属的都配合业务科现场踏勘并书面回复群众；三是协助整理养护巡检月度台账和季度经费核对，核出3笔重复申报的零星维修单并及时退回核减。不足之处主要是两个：对老旧管网改造和供热抢修的现场业务了解还不够深，写专题材料时偶尔要反复向业务科核口径；遇到多头急件叠加时，对一般性台账归档抓得不够紧。明年想结合岗位补短板，多跟一线跑现场，理顺急件和常规台账的周清节奏。

### 政府办公室红头通知

![政府办公室红头通知示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-gov-notice-preview.png?v=2)

> **示例提示词** · Antigravity · Gemini 4 Neon · Extra High：帮我写一份红头通知，青岚市人民政府办公室文件，带版记，文号青政办发〔2026〕28号，2026年11月18日落款，抄送市直各有关单位。经市政府同意，于2026年11月20日至12月15日在全市开展冬季政务服务窗口作风效能专项排查，主送各县（区）人民政府、市政府各部门。重点排查三块：高频事项一次告知不到位和口径不一、跨部门联办推诿及临近下班停号拒收、网上指南与线下收件脱节及超时预警无人盯办。11月20日至30日自查整改，12月1日至12日市政府办公室督查室会同市政务服务管理部门随机暗访回访。要求分管负责同志牵头，12月15日前通过政务内网报整改清单，严格落实基层减负、不层层加码、不增日常报表、不向村（社区）摊派迎检任务。联系人周某，电话0000-00000000。

### 国标信函式公文 · 人大代表建议答复函

![国标信函式建议答复函示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-letter-reply-preview.png?v=2)

> **示例提示词** · Antigravity · Gemini 4 Neon · Extra High：帮我写一份市人大代表建议答复函，用国标信函式红头 Word，发文机关青岚市交通运输局，文号青交建复〔2026〕19号，2026年6月18日落款，首页标公开属性主动公开、办理类别B类，抄送市人大常委会代表工委、市政府督查室。答复陈某代表提出的市七届人大四次会议第114号《关于增开城东高新区至老城区早晚高峰微循环公交的建议》，经商市财政局、市公安交管局。今年4月已对26路、58路加密高峰班次，间隔由12分钟缩至7分钟、运力提升41.7%、日均客运量由4200人次升至5800人次；高新区科技园东门至地铁2号线云溪站已开通定时接驳专线，7:15至8:45、17:30至19:00每10分钟一班，换乘享9折优惠；新开横穿老城直达线路因中山路北段宽仅7米且施工至10月底暂不具备会车条件，待施工结束后再踏勘论证7米级小型纯电动接驳车。联系人王某，电话0000-00000000。

### 红头专题会议纪要

![红头专题会议纪要示例](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-minutes-preview.png?v=2)

> **示例提示词** · Antigravity · Gemini 4 Neon · Extra High：帮我写一份红头专题会议纪要，青岚市人民政府专题会议纪要第16期，2026年10月22日由市政府办公室印发，抄送市政府各位副市长、市政府秘书长、各相关副秘书长。2026年10月19日下午副市长赵某在市政府3号会议室主持召开专题会议，研究青岚高新区智慧供热管网改造一期推进与资金统筹，议定四项：先期改造东片14个老旧小区和3处换热站共18.6公里，11月10日前完成施工图审查、力争今冬供暖前完成主体切换；概算4600万元，市财政专项债配套2800万元、高新区自筹1800万元，10月底前明确拨付节点；发改和规划部门并联容缺审批，7个工作日办结；大数据中心配合完成传感器对接和采暖期实时监测。出席：赵某，市发展改革委李某、市财政局周某、市住建局孙某、市自然资源和规划局何某、市大数据中心吴某、青岚高新区管委会郑某；列席：市热力集团陈某；记录：市政府办公室刘某。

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

**郑重承诺：凡关乎写稿核心质量的高维写作逻辑，免费开源版都会同步持续更新、绝不藏私、绝不人为阉割。**

专业版的核心定位，一是给高频写重头材料的朋友一套更省心的进阶工具包，二是作为一种**低门槛支持作者长期打磨的方式**，并享有**高频功能更新的优先响应**：

| 模块化升级 | 专业版带来的进阶体验与权益 |
| --- | --- |
| **细分场景深度打磨模块** | 核心高维写作逻辑与免费版同源同步；专业版拥有更充裕的细分行业与重头场景细化规则，历经更多轮真实场景打磨，处理复杂公文更顺手、少反复返工 |
| **多视角深审避雷模块** | 发前提前代入分管领导、财务、审核部门、平级或公众视角排查暗坑；几千上万字长材料也能通篇前后核账，并在原 Word 中直接留痕批注 |
| **单位专版与旧稿承接模块** | 覆盖 12 套精校国标专版（多单位联合红头、签报单、简报、套打红头纸等），发来本单位空白稿纸、历史红头样稿或老版 `.doc` 也能照样出新稿、保壳改字 |
| **文表联动 Excel 模块** | 写通知、总结、考核或整改材料时，顺手生成带自动算分、汇总统计与预警提醒的现成 Excel 考核表和督办销号台账，省去手工拉表套公式 |
| **支持项目与优先响应更新** | 6 元一次性买断享后续版本持续免费更新，专业版用户反馈的高频场景与功能建议**优先排期响应** |

> 说明一下 6 元定价的初衷：这套规则在研发迭代期，每月仅跑多模型盲审、对照评测和真实公文语料校准的算力投入平均就在 2000 元左右（产品本身纯离线运行，不消耗也不收取用户额外模型费）。6 元买断谈不上赚钱，更多是一次产品化的付费尝试——希望能以极低门槛收获真正高频用户的认可与反馈，支撑这套工具长期打磨下去；不满意支持 7 天无理由退货。

- **WorkBuddy 离线买断版（推荐）**：前往 [WorkBuddy 中文公文写作专业版](https://www.workbuddy.cn/share/asset?shareCode=P6htOumPguAcTUxFBkHF0y&sig=pHEnXmXt4NYWHRgR) 安装，本地离线运行、不上传文稿，**推广期 6 元一次性买断 · 后续免费更新 · 优先响应需求 · 支持 7 天无理由退货**，几乎零风险试用。
- **云端免装字体版（备选）**：若电脑不便安装公文字体、需要直接导出预览 PDF 或线上整理旧文档，可前往 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/official-writing-pro) 或 [GitHub 客户端](https://github.com/gongyu0918-debug/official-writing-pro-client) 安装，支持先试后用，亦可在 [爱发电主页](https://afdian.com/a/dianzhihudie) 获取激活码。

![开源免费版与专业版同题对比实拍](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-free-vs-pro-compare.png?v=2)

![专业版实拍：多机关联合红头、套红签报呈批单、政务调研专报与复杂合并表横排](https://github.com/gongyu0918-debug/chinese-official-writing-skill/releases/download/2.5.9/demo-v259-pro-showcase.png?v=2)

## 使用反馈与支持

欢迎优先在 GitHub 提交问题和改进建议，也可以在 SkillHub 评论区或通过 WorkBuddy 作者主页联系作者：

- **GitHub 社区（优先）**：[Discussions](https://github.com/gongyu0918-debug/chinese-official-writing-skill/discussions) / [Issues](https://github.com/gongyu0918-debug/chinese-official-writing-skill/issues)
- **SkillHub 评论区**：[中文公文写作](https://skillhub.cn/skills/user_f3d82da7/chinese-official-writing)
- **WorkBuddy 内反馈**：前往 WorkBuddy 内作者主页，点击页面下方的**联系方式**直接反馈
- **赞助开源**：如果这个开源项目帮到了你，欢迎在 [爱发电](https://afdian.com/a/dianzhihudie) 支持持续更新

---

**声明与许可**：本工具生成的内容与红头样式仅为拟稿参考，正式使用前请按单位流程审核、保密审查并依法合规使用。技能目录 `chinese-official-writing` · 当前版本 **2.5.10** · [MIT License](LICENSE)
