#!/usr/bin/env python3
"""定位中文正式稿件中的 AI 痕迹、旁白、口语和格式风险。

本脚本只报告风险，不自动改写正文。
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
import calendar
from collections import deque
from datetime import date, timedelta
from difflib import SequenceMatcher
import json
import posixpath
import re
import sys
import zipfile
import zlib
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cli_errors import diagnose_ooxml_file, format_cli_error, read_limited_bytes  # noqa: E402


@dataclass
class Finding:
    path: str
    line: int
    severity: str
    label: str
    match: str
    excerpt: str


class InputReadError(Exception):
    """CLI 输入文件无法读取为可用文本时抛出。"""


PatternSpec = tuple[str, str, str, str]
CompiledPattern = tuple[str, str, re.Pattern[str], str]


# 对比骨架按全文聚合：同一骨架出现 3 次以上才给一条 low。
PAIRED_SUMMARY_SKELETONS: list[tuple[str, str]] = [
    ("不是……而是", r"不是[^。；;\n]{0,80}而是"),
    ("不仅……还", r"不仅[^。；;\n]{0,80}还"),
    ("不仅……更是", r"不仅[^。；;\n]{0,80}更是"),
    ("不但……而且", r"不但[^。；;\n]{0,80}而且"),
    ("既……又", r"既(?!定|然)[^。；;\n]{0,80}又"),
    ("一方面……另一方面", r"一方面[^。；;\n]{0,100}另一方面"),
]
PAIRED_SUMMARY_ADVICE = "单次出现仅作复核线索；多次出现时核对每处对比是否承担不同信息作用，合并换词重复。"

PATTERNS: list[PatternSpec] = [
    ("high", "side-commentary", r"本方案重点说明", "删除写作说明，改成方案正文判断。"),
    ("high", "side-commentary", r"(?:^|本(?:文|稿|报告|方案|材料|说明|请示)[^。！？；;\n]{0,4})(?:重点|主要)说明[^。！？；;\n]{0,16}(?:用在哪里|用在何处|用在哪些方面|花在哪里|怎么用|如何使用|用来做什么)", "改为具体用途、需求来源或预期效果描述，不复述写作任务。"),
    ("medium", "side-commentary", r"以下(直接)?列出", "改为正文承接，不写提示语。"),
    ("medium", "side-commentary", r"本文将从", "改为直接进入结论或事实。"),
    ("medium", "side-commentary", r"本节主要(介绍|说明)", "改为正文判断。"),
    ("medium", "side-commentary", r"根据有关资料显示", "核实来源后直接写事实，避免模糊背书。"),
    ("medium", "side-commentary", r"需要指出的是", "保留实质内容，删除提示语。"),
    ("medium", "side-commentary", r"值得注意的是", "保留实质内容，删除提示语。"),
    ("medium", "side-commentary", r"值得一提的是", "保留实质内容，删除提示语。"),
    ("medium", "side-commentary", r"(?<!不)可以说[，,]", "保留实质判断，删除提示语。"),
    ("low", "side-commentary", r"(?:综上所述|总而言之)[，,。：:；;]", "调研、可研或综合报告中可按需保留；短稿若仅重复上一段可直接写结论或删去。"),
    ("medium", "side-commentary", r"以下是本(?:文|稿|报告|方案|通知|材料)的主要内容[：:]?", "删除写作导览句，直接进入正文判断或分项。"),
    ("medium", "side-commentary", r"为了便于理解", "核对是否为多余的写作旁白；讲解、解说和必要概念说明可保留，不因解释性措辞直接删除。"),
    ("medium", "side-commentary", r"简单来说", "核对是否为多余的写作旁白；讲解、解说和必要概念说明可保留，不因解释性措辞直接删除。"),
    ("medium", "side-commentary", r"通俗地说", "核对是否为多余的写作旁白；讲解、解说和必要概念说明可保留，不因解释性措辞直接删除。"),
    ("medium", "side-commentary", r"可以理解为", "核对是否为多余的写作旁白；讲解、解说和必要概念说明可保留，不因解释性措辞直接删除。"),
    ("medium", "cost-explainer", r"单价\s*[×xX*]\s*数量|计算如下", "核对该算式是否为正文草稿过程；必要测算移入附件或表格，正文保留结论与依据。"),
    ("medium", "unfinished-placeholder", r"\[[^\]\n]{0,30}(?:具体|待|填写|补充|确认|项目名称|单位名称|金额|日期)[^\]\n]{0,30}\]", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有方括号占位；缺项改为正文外提示。"),
    ("medium", "unfinished-placeholder", r"(?<![A-Za-z])(?:X{2,}(?![A-Za-z\u4e00-\u9fff])|X+(?:万元|亿元|亿|项|%|％|卡|套|人|次|个|年|月|日|张|台|路|并发))", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有 X/XXXX 类占位；缺项改为正文外提示。"),
    ("medium", "unfinished-placeholder", r"(?<![A-Za-z])X{2,}(?=[\u4e00-\u9fff])(?!发〔\d{4}〕\d+号)", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有 XX类、XX系统等紧接中文的 X 类占位；缺项改为正文外提示或删去。"),
    ("medium", "unfinished-placeholder", r"Y{4}年M{1,2}月D{1,2}日?", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有 YYYY年MM月DD日 类占位；缺项改为正文外提示。"),
    ("medium", "unfinished-placeholder", r"[（(][^）)\n]{0,30}(?:待(?:确认|补充|填写|签发)|签发日期|会议时间|成文日期)[^）)\n]{0,30}[）)]", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有括号占位；缺项改为正文外提示。"),
    ("medium", "unfinished-placeholder", r"〔(?:签发日期|会议时间|待补充|[^〕\n]{0,20}(?:待|补充|填写|确认)[^〕\n]{0,20})〕", "用户指定模板空位、匿名或脱敏内容照留；其他成稿核对是否仍有未完成占位；缺项改为正文外提示。"),
    ("high", "thought-leak", r"作为(?:一个)?\s*AI|我是(?:一个)?\s*AI|由\s*AI\s*(?:起草|生成|辅助生成)|(?:本(?:文|稿|报告|方案|材料|说明|函)|该(?:文|稿|报告|方案|说明)|全文|以上内容)[^。\n]{0,6}(?:系|为)?\s*AI\s*(?:辅助)?生成|我的(?:思路|推理|分析)|(?:思考|推理)过程(?:如下|是|：|:)|内部推理(?!框架|模型|引擎|架构|能力|机制|链路|算法|技术|系统|芯片|模块)", "删除模型身份、思考过程或内部推理表述。"),
    ("medium", "thought-leak", r"我将根据|接下来我会|按你的要求", "改为文稿正文或办理安排，不暴露生成过程。"),
    ("medium", "viewpoint-risk", r"(?:按|按照|根据)(?:录音|用户)要求|(?:录音|用户)要求(?:如下|为)|你让我|这版文章|这段文字", "检查是否把外部修改过程写进正文。"),
    ("medium", "vague-attribution", r"有关方面认为|业内专家指出", "避免模糊背书；补充明确来源或改为材料已给事实。"),
    ("medium", "casual", r"(?:租赁|购买|外包|自建|采购|模式|方式|方案)[^。！？；;\n]{0,10}(?:更稳|更省|更划算|更实惠|又稳又省)", "按原意分别表述成本与稳定性；例如更省对应成本较低，更稳对应稳定性较好，比较依据另核。"),
    ("medium", "casual", r"(?:资源|算力|额度|预算|经费|容量|产能|名额)[^。！？；;\n]{0,10}(?:用不完|用不掉|花不完|花不掉|使不完)", "改为阶段性资源余量或资源利用率。"),
    ("medium", "casual", r"(?i)(?<!去)(?<!降)AI\s*味(?!\s*(?:审校|检测|识别|清理|清洗|词汇|功能|模块|工具|系统))", "核对是否为口语评价；功能名或术语保留，评价按实际的语言问题正式表述，不一概改成表述偏泛。"),
    ("medium", "casual", r"(?:钱|资金|费用|经费|投入|成本)[^。！？；;\n]{0,10}(?:花得值|花得划算|花得不亏|值不值|划得来|划不划算)", "改为资金使用必要性和预期效果，并保留依据边界。"),
    ("medium", "casual", r"(?:老板|金主|上头)[^。！？；;\n]{0,10}(?:关心|在意|盯着|催)", "改为相关负责人关注该事项，不无依据升级为领导高度关注。"),
    ("low", "empty-filler", r"全面赋能", "改为具体支持、助力或业务措施。"),
    ("low", "empty-filler", r"未来可期", "正式材料中通常改为具体预期目标或删去。"),
    ("low", "template-phrase", r"重点任务包括", "避免用一个总括句承接长清单，改为分项任务条款。"),
    ("low", "template-phrase", r"保障措施包括", "避免泛化清单，改为组织、资金、督导、责任等具体措施。"),
    (
        "low",
        "scene-filler-cluster",
        r"(?:亲切会见[^。\n]{0,36}合影留念|合影留念[^。\n]{0,36}(?:现场)?气氛(?:十分|非常|格外)?(?:热烈|融洽|活跃|浓厚))",
        "核对礼仪场景是否来自材料；无事实支撑时删除，材料已明确记载时可保留。",
    ),
    (
        "low",
        "scene-filler-cluster",
        r"(?:(?:现场)?气氛(?:十分|非常|格外)?(?:热烈|融洽|活跃|浓厚)|在(?:热烈|融洽|活跃|浓厚)的?气氛中)[^。\n]{0,36}(?:圆满(?:结束|完成)|取得圆满成功|掌声不断|高潮迭起)",
        "核对氛围与收束描写是否承载材料事实；无事实支撑时删除，已有事实时可保留。",
    ),
    (
        "medium",
        "staged-contrast-elevation",
        r"(?:不是|并非|不仅是|不仅仅是)[^。！？；;\n]{1,28}(?:而是|更是)[^。！？；;\n]{0,16}(?:一次|一场)?[^。！？；;\n]{0,12}(?:跃升|飞跃|重塑|重构|洗礼|蜕变|里程碑|新起点|新征程|试金石|必答题|系统工程)",
        "删去空泛拔高的假对比，直接写清具体变化、措施或结果；若两项分别承载不同业务事实则保留。",
    ),
    (
        "medium",
        "macro-throat-clearing",
        r"(?:随着|伴随)(?:我国|当今|当前)?(?:经济社会|时代|科技|数字(?:化|经济)|人工智能|信息技术)[^，,。\n]{0,16}(?:不断|快速|迅猛|蓬勃|深入)(?:发展|推进|演进|变革)"
        r"|在(?:当前|当今|新时代)[^，,。\n]{0,16}(?:时代|历史|宏观)背景下"
        r"|在(?:技术|科技|数字经济|经济社会)(?:不断|快速|深入)发展的背景下",
        "公文开头直切具体政策依据或业务事由，删去泛泛而谈的宏观时代背景；确为具体因果变化时保留。",
    ),
    (
        "medium",
        "inflated-elevation-tail",
        r"谱写[^。！？\n]{0,18}新篇章|绘就[^。！？\n]{0,18}新画卷",
        "删去空泛拔高的收尾套话，直接写清实际效果、后续任务或具体行动。",
    ),
    (
        "low",
        "inflated-elevation-tail",
        r"注入(?:了)?(?:强劲|强大|澎湃|源源不断的)?(?:动力|动能|活力)|(?:充分|生动|深刻)?(?:彰显了|折射出|凸显了)[^。！？\n]{0,24}(?:决心|担当|格局|智慧|力量|魅力|底色|追求|精神)",
        "核对是否为空泛拔高表述；正式工作汇报或说明优先用具体事实与成效替代。",
    ),
    (
        "low",
        "literary-cliche-idiom",
        r"如火如荼|日新月异|画龙点睛|气势如虹|大刀阔斧|脱胎换骨|浴火重生|凤凰涅槃|风生水起|热火朝天|弯道超车|不言而喻|毋庸置疑|众所周知|显而易见",
        "该成语在正式公文中极少使用，易显文学渲染或论证轻浮；正式公文优先改用具体事实或平实表述。",
    ),
]

# 交付态规则按需启用。相同措辞在复核意见中可能合理，因此默认扫描不加载这些规则。
# 限制“阅读”动作与写稿规则对象之间的局部跨度，避免跨句匹配业务内容。
READING_PROCESS_CONTEXT_CHARS = 60

DELIVERY_PATTERNS: list[PatternSpec] = [
    (
        "medium",
        "reading-process-narration",
        r"(?i)^\s*(?:我(?:需要|将|会|准备|先|还要|要)?|让我)(?:先|继续|再)?"
        r"(?:读取|阅读|查看|查阅|选读)"
        rf"[^。！？\n]{{0,{READING_PROCESS_CONTEXT_CHARS}}}"
        r"(?:SKILL\.md|(?:本|该)?(?:Skill|技能)(?:文件|说明|规则)|写作规则|文种(?:的)?规范)",
        "核对是否为起草者读取写稿规则的过程自述；交付稿件或审核意见，保留有明确来源的业务引语。",
    ),
    (
        "medium",
        "material-reading-narration",
        r"(?:从|根据|按)(?:现有|已有|已给|所给|目前|当前|用户(?:已)?提供的)(?:资料|材料|信息|内容|数据|素材)(?:来)?看[，,：:]?",
        "核对这是否是模型对输入的说明；若原材料明确记载调查范围、缺失数据或结论边界，可以保留。",
    ),
    (
        "medium",
        "material-reading-narration",
        r"(?:现有|已有|已给|所给|用户(?:已)?提供的|上述)(?:资料|材料|信息|内容|数据|素材)(?:仅|只|未|没有|尚未|不足以|无法)[^。\n]{0,28}(?:反映|说明|提供|支持|明确|确认|判断|形成)",
        "核对这是否是模型对输入的说明；若属于原材料明确记载的业务、调查或审计边界，可以保留。",
    ),
    (
        "medium",
        "material-reading-narration",
        r"受(?:当前|现有|已有|本轮|本次)?(?:资料|材料|信息|数据|素材|统计|样本)(?:范围|口径)?(?:所限|限制)",
        "核对这是否是模型对输入范围的解释；成稿直接按已有事实表述，默认删去对素材范围受限的旁白。",
    ),
    (
        "medium",
        "material-reading-narration",
        r"(?:结合|基于)(?:本次|本轮|当前|现有)(?:数据|统计)?(?:口径|材料范围|资料范围|报送范围)(?:与[^，,。\n]{1,12})?[，,：:]?",
        "核对这是否是模型对输入口径或报送范围的旁白；适用范围直接落实为具体业务主体或统计对象。",
    ),
    (
        "medium",
        "material-reading-narration",
        r"(?:本次|本轮)(?:数据|统计|材料)?(?:仅|只)(?:反映|说明|体现)(?:当期|当前|部分|现有|单一)[^，,；;。！？\n]{1,20}",
        "核对这是否是模型对输入数据局限性的自我解释；直接写当期数据事实即可，无需额外声明仅反映当期。",
    ),
    (
        "high",
        "constraint-self-certification",
        r"(?:不新增原文外事实|不超出(?:已给|现有)?事实|不扩大事实范围|不补造(?:供应商|技术参数|责任|流程|事实|数据))",
        "删除规则遵循或事实边界自证，只保留正式正文内容。",
    ),
    (
        "medium",
        "constraint-self-certification",
        r"(?:本报告|本文|本稿|本说明)(?:仅|只)(?:反映|说明|记录)[^。\n]{0,80}(?:不(?:对|作)|未)[^。\n]{0,60}(?:延伸判断|延伸结论|扩展判断|作出判断)",
        "核对这是规则自证还是必要的报告范围说明；只有规则自证需要删除。",
    ),
    (
        "medium",
        "constraint-self-certification",
        r"不扩大为[^。\n]{0,50}(?:结论|事实|事项|范围)",
        "核对这是规则自证还是有材料依据的结论范围；只有规则自证需要删除。",
    ),
    (
        "high",
        "delivery-explanation",
        r"(?:以下|以上|现)(?:为|提供)(?:根据|按照)?(?:您|你|用户)(?:的)?要求(?:生成|修改|整理|撰写|起草|压缩|调整)的[^。\n]{0,40}",
        "删除交付说明，直接输出正文。",
    ),
    (
        "high",
        "delivery-explanation",
        r"^\s*(?:(?:好的[，,。]?\s*)?(?:以下|下面)(?:是|为)(?:最终|修订后|修改后|调整后|整理后|起草的)?(?:[^。\n]{0,16})?(?:正文|稿件|文稿|内容|版本|通知|请示|报告|函|复函|批复|纪要|方案|讲话稿|通报|答复)(?:如下)?[：:]?"
        r"|根据(?:您|你|用户)(?:的)?要求[，,]?(?:我)?(?:已)?(?:起草|撰写|修改|整理|生成|准备)了?(?:如下|以下)[^。\n]{0,24}[：:]?"
        r"|已(?:按|根据)(?:您|你|用户)(?:的)?要求(?:完成)?(?:修改|压缩|整理|调整)[^。\n]{0,20}[。.]?)\s*$",
        "删除交付说明，直接输出正文。",
    ),
    (
        "high",
        "delivery-explanation",
        r"^\s*(?:[（(]\s*(?:全文|正文)?(?:共|共计|约)?\s*\d+\s*字\s*[）)]"
        r"|字数[：:]\s*(?:约)?\s*\d+\s*字[。.]?"
        r"|注[：:]\s*本稿(?:共计|共|约)\s*\d+\s*字[。.]?"
        r"|说明[：:]\s*本稿已按[^。\n]{0,24}排版[。.]?"
        r"|希望以上(?:内容|稿件|文稿|回复)?对(?:您|你)有所帮助[。！!]?"
        r"|如需(?:进一步)?(?:修改|调整|补充|润色)[^。\n]{0,24}(?:请随时告诉我|可以告诉我|请告知)[。！!]?"
        r"|需要我再(?:出|写|提供|调整)[^。\n]{0,24}吗[？?])\s*$",
        "删除聊天开场白、字数自报或收尾问句外壳，直接输出纯净正文。",
    ),
    (
        "high",
        "delivery-explanation",
        r"^(?:已|已经)(?:按|根据|依照)?[^。\n]{0,100}(?:读取|阅读|选读|核对|复核|整理|修改|压缩|起草|撰写|完成)[^。\n]{0,80}(?:正文|成稿|稿件)(?:如下|为)?[：:]?\s*$",
        "删除读取、复核或制作过程说明，直接输出正文。",
    ),
    (
        "high",
        "delivery-explanation",
        r"^\s*(?:(?:我(?:将|会)?|本(?:轮|次))?)(?:已|已经)?(?:按|按照|根据|依照)"
        r"[^。\n]{0,32}(?:chinese-official-writing|(?:(?:指定|本轮|中文公文写作)\s*)?(?:Skill|技能))"
        r"[^。\n]{0,120}(?:成稿|"
        r"(?:核对|复核)(?:了)?(?:这|本|该|审核|上述|其中)?[^。\n]{0,12}(?:意见|稿件|文稿|材料|正文|数字|事实)|"
        r"(?:核算|核对)(?:了)?[^。\n]{0,12}(?:小计|金额|数据|结果)|"
        r"(?:起草|撰写)(?:了)?[^。\n]{0,8}(?:正文|稿件|文稿|材料)|"
        r"(?:修改|压缩|整理)(?:了)?[^。\n]{0,12}(?:正文|稿件|文稿|材料|内容)|"
        r"(?:只|仅)?(?:输出|交付)[^。\n]{0,12}(?:栏目|正文|稿件|成稿))",
        "核对是否为 Skill 或模型制作过程自述；正式起草内容、技术 Skill 介绍和标注来源的引语保留。",
    ),
    (
        "high",
        "delivery-explanation",
        r"(?:(?:以下|下面)(?:这段|这份|这一)?(?:内容|意见|文字)?(?:是|为)?(?:可|可以)?直接"
        r"(?:发回(?:给)?|回给|发给)(?:同事|对方|用户)?(?:的)?(?:审核)?(?:意见|内容|文字|稿子|稿件)?(?=[：:。]|如下|$)"
        r"|(?:可|可以)?直接(?:发回(?:给)?|回给|发给)(?:同事|对方|用户)?(?:的)?"
        r"(?:审核|修改|核验)?(?:意见|内容|文字|稿子|稿件)(?=如下|[：:。]|$))",
        "核对是否为“可直接发回/回给”的交付外壳；用户要求和标注来源的待审核引语保留。",
    ),
    (
        "high",
        "delivery-explanation",
        r"^本(?:次|轮)(?:按|根据|依照)?[^。\n]{0,80}(?:读取|阅读|选读|核对|复核|整理|修改|压缩|起草|撰写|完成)[^。\n]{0,80}(?:正文|成稿|稿件)(?:如下|为)?[：:]?\s*$",
        "删除本次任务的处理过程说明，直接输出正文。",
    ),
    (
        "medium",
        "delivery-metadata",
        r"^(?=.*(?:脱敏|修改|修订|定稿|终稿|送审))\s*(?:(?:以下|以上)(?:为|是)|(?:本|该|此)(?:稿|版|版本|文稿)[^。\n]{0,6}(?:为|是)|审核通过[，,：:]?(?:以下|现)(?:为|是))[^。\n]{0,32}(?:版|版本|稿|稿件|文稿|正文)[^。\n]{0,24}[。.]?\s*$",
        "核对是否为制作版本或交付状态说明；用户明确要求显示的版本或保密标识应保留。",
    ),
    (
        "high",
        "delivery-metadata",
        r"(?:这是|以下为|本(?:稿|版|版本|文稿)(?:是|为)?)[^。\n]{0,12}给(?:领导|负责人|审阅人)看的(?:版本|稿子|文稿|材料)",
        "删除口语化内部受众或分发说明；用户明确要求显示的正式标识应保留。",
    ),
    (
        "high",
        "delivery-metadata",
        r"(?:当前|本次|本轮|本|该)(?:数据)?工作流(?:仅作|只作|仅用于|只用于|用于|为)[^。\n]{0,10}(?:只读|内部|门禁|校验|核验|核对)"
        r"|(?:已|已经|现已)?通过内容门禁[，,：:]?[^。\n]{0,12}(?:可以|可|准予)(?:交付|报送|提交)",
        "删除内部制作、校验或内容门禁状态。",
    ),
    (
        "medium",
        "delivery-metadata",
        r"(?:以下|以上)(?:内容|材料)?[^。\n]{0,8}(?:已|已经)?(?:通过|完成|经过)内部(?:校验|审校)[。.]?\s*$|(?:仅供|供)(?:领导|负责人|内部(?:人员)?)[^。\n]{0,8}(?:审阅|核对)(?:[，,。.]|$)",
        "核对是否为内部制作或分发说明；材料记载的业务事实和用户要求的正式标识应保留。",
    ),
    (
        "high",
        "delivery-boilerplate",
        r"^(?:说明[：:]?)?(?:以上|以下)(?:内容|正文|文稿)?(?:已|已经)?(?:按|根据)(?:你|用户)(?:的)?要求(?:完成)?(?:整理|修改|调整)[^。\n]{0,20}(?:可直接(?:使用|交付)|供审阅)[。.]?\s*$|^(?:方法说明|处理方法|制作说明)[：:][^。\n]{0,24}(?:本稿|本文|文稿|正文)[^。\n]{0,30}(?:核对|调整|修改|整理|生成|编排)(?:事实|结构|表述|格式|内容)",
        "删除制作、交付或处理方法说明，直接保留成品正文。",
    ),
    (
        "medium",
        "delivery-boilerplate",
        r"^[（(]?(?:(?:小字)?说明|免责声明|边界说明)[：:][^。\n]{0,100}(?:仅供参考|不构成(?:正式|法律|专业)?意见|以实际(?:审核|审定|批准|发布)结果为准|不对(?:事实|内容)[^。\n]{0,12}负责)[^。\n]{0,160}[。.]?[）)]?[ \t]{0,4}$|^(?:以上|上述)(?:说明|解释)[^。\n]{0,40}(?:不再赘述|与正文(?:内容)?一致)[。.]?[ \t]{0,4}$",
        "核对是否为与文种无关的小字结论、免责或边界话术；用户明确要求的声明和材料事实应保留。",
    ),
    (
        "medium",
        "tool-process-narration",
        r"^\s*(?:(?=[^\n]{0,240}(?:字数|计数|篇幅|非空白|正文[ \t]*\d+[ \t]*(?:字|字符)))[^\n]{0,240}(?:文稿|语言)?扫描[^。\n]{0,24}(?:通过|完成|无待核线索)|"
        r"(?:实测口径|字数核验|扫描结果)[：:][^。\n]{0,80}(?:正文|非空白|字符|字数))",
        "核对是否为起草者的计数或扫描回执；按本轮交付要求去除工具自述，用户要求的实测结果或篇幅未达说明应保留。",
    ),
    (
        "medium",
        "tool-process-narration",
        r"^\s*(?:临时稿|内部(?:计数|扫描)(?:用的)?(?:临时)?稿)[^。\n]{0,160}(?:工作目录|\.(?:txt|md)\b)",
        "核对是否在交付内部临时稿路径；保留用户实际要求的文件链接、业务附件或归档位置。",
    ),
    (
        "high",
        "english-thought-fragment",
        r"(?i)^\s*(?:analysis\s*[:：]|reasoning\s*[:：]|we need(?: to)?\b|i need(?: to)?\b|i will\s+(?:draft|write|revise|produce|prepare|review|analy[sz]e|edit|summari[sz]e)\b|let['’]?s\b|the user (?:asked|asks|wants|requested)\b|i should\b|now (?:write|draft|produce)\b|given the (?:user|prompt|materials?|context)\b)[^\n]{0,160}",
        "删除英文思考残片或模型自述，只保留中文正式正文。",
    ),
    (
        "high",
        "english-thought-fragment",
        r"(?i)\bas an ai(?: language)? model\b[^\n]{0,160}",
        "删除英文模型身份或能力说明，只保留中文正式正文。",
    ),
]

# 保护性句尾的局部窗口只用于限制单句匹配范围，不承担全文流程判断。
PROTECTIVE_DECISION_OBJECT_CHARS = 24
PROTECTIVE_BASIS_OBJECT_CHARS = 20
UNRESOLVED_SUBJECT_CHARS = 24
UNRESOLVED_RESULT_CHARS = 28
MIN_NEGATIVE_BOUNDARY_TAIL_CHARS = 2
NEGATIVE_BOUNDARY_TAIL_CHARS = 70
NEGATIVE_BOUNDARY_BASIS_CHARS = 24
NEGATIVE_BOUNDARY_RESTRICTION_CHARS = 40

# 终稿正文中的保护性句尾只给语义复核线索，不按单个否定词判错。
# 两种成稿模式都检查正文；generic/review-only 不加载，允许的文后提示另按提示区规则扫描。
DRAFT_BODY_PATTERNS: list[PatternSpec] = [
    (
        "low",
        "unfinished-entity-placeholder",
        r"(?<!×)×{2,8}(?:公司|单位)|(?:^|\s)(?:申请人|辞职人|署名)[ \t]{0,4}[：:][ \t]{0,4}×{2,8}",
        "核对主体或署名是否仍待填写；真实稿按材料补齐或省略，已明确试写时按相容场景补拟保留字段，用户指定的模板、匿名或脱敏照留。",
    ),
    (
        "medium",
        "unfinished-reason-placeholder",
        r"(?:^|(?<=[。！？；;，,\"“‘]))[ \t]{0,4}(?:现)?"
        r"(?:(?:因|由于|鉴于)[ \t]{0,4}[＿_]{3,}|"
        r"(?:(?:因|由于|鉴于)[ \t]{0,4})?(?:〔(?:延期|申请|具体)?(?:原因|事由|理由|缘由)〕|"
        r"[（(](?:延期|申请|具体)?(?:原因|事由|理由|缘由)待补[）)]))"
        r"(?=[ \t]{0,4}[，,；;])",
        "核对原因空位是否为用户指定模板；模板照留，完整申请则按材料补齐或依交付范围处理实质缺项。",
    ),
    (
        "medium",
        "negative-boundary-tail",
        r"(?:[，,；;]|(?<=[。！？]))(?:但|但这|这|也|并|同时|并且|而且|因而|因此|上述[^，,；;。！？\n]{0,10})?(?:也|并)?"
        r"(?:"
        r"(?:(?:暂|尚|仍)?不|并非)(?:直接)?(?:代表|等同于|意味着|构成|视作|视为|认定为|表明|说明|替代)"
        rf"[^。！？；;\n]{{{MIN_NEGATIVE_BOUNDARY_TAIL_CHARS},{NEGATIVE_BOUNDARY_TAIL_CHARS}}}"
        r"|不宜(?:直接)?(?:代表|等同于|意味着|构成|视作|视为|认定为|替代|推论为)"
        rf"[^。！？；;\n]{{{MIN_NEGATIVE_BOUNDARY_TAIL_CHARS},{NEGATIVE_BOUNDARY_TAIL_CHARS}}}"
        r"|(?:(?:暂|尚|仍)?不|不宜)(?:直接)?(?:作为|用作)"
        rf"[^。！？，,；;\n]{{1,{NEGATIVE_BOUNDARY_BASIS_CHARS}}}(?:的)?(?:依据|凭证|证明|结论|定论|标准)"
        r"|(?:仅|只)(?:代表|反映|说明|用于|作为)"
        rf"[^。！？；;\n]{{{MIN_NEGATIVE_BOUNDARY_TAIL_CHARS},{NEGATIVE_BOUNDARY_RESTRICTION_CHARS}}}"
        r"|(?:(?:本次|本轮|上述|相关|该)?[^，,；;。！？\n]{0,10})?(?:仅|只)作(?:[工作内部初步阶段性]*参考|为[^。！？；;\n]{2,36})"
        r"|(?:具体(?:情况|效果|成效|进展|结果|结论|水平|状态|是否[^，,；;。\n]{1,12})?(?:仍|还|最终)|具体(?:情况|效果|成效|结果|结论|状态|是否[^，,；;。\n]{1,12})|(?:最终|整体)?(?:效果|成效|结论|结果|定论)(?:仍|还)?)(?:需|要|须)?以[^。！？，,；;\n]{1,28}为准"
        r"|(?:[^，,；;。！？\n]{0,24})(?:尚待|仍有待|有待)(?:在)?(?:后续|下一步)?[^。！？\n]{0,18}(?:进一步|持续)(?:检验|核实|验证|观察|评估|梳理|确认|研判|论证){1,2}"
        r")"
        r"(?=[，,；;。！？]|$)",
        "疑似作者追加的保护性尾句。优先删除该尾句并用前置定语写准范围；原材料业务事实、制度适用条款或用户指定条款按原意保留。仅为复核线索，不自动删除或阻止交付。",
    ),
    (
        "low",
        "stacked-hedging-prefix",
        r"拟建议|(?:拟提出|提出)[^。！？\n]{0,16}建议[：:][^。！？\n]{0,20}(?:一是|1\.|（一）)拟",
        "“拟”与“建议”语义重复，或总领句已交代建议性质后分项再次叠用“拟”；保留一处即可。",
    ),
    (
        "low",
        "archaic-official-term",
        r"(?:切切(?:此布)?|(?<![发公])此布(?=[。！？；;，,\s]|$)|仰即(?:遵照|查照)?|希即查照|顷接|近奉|左列|右列|顺颂商祺|台鉴|钧鉴|大鉴|为荷(?=[。！？；;，,\s]|$)|俯顺)",
        "疑似古旧公文或商业信函非常用语；现代法定公文一般改用平实规范表述，历史文献转写或指定旧模板按原样保留。",
    ),
    (
        "low",
        "hedge-fence-sitting",
        r"在某种程度上(?:可能|或许)?(?:会|将)?(?:产生|带来|造成|存在)一定(?:的)?(?:影响|偏差|作用|制约)|取决于多种(?:因素|条件)(?:的)?综合(?:作用|影响)",
        "疑似空泛骑墙式叠甲；有真实制约时直写具体前提与边界，否则删去。",
    ),
]

# 未决与保护性状态句按段落复核：单个独立状态句不报，仅尾部附加或同段重复提示 low。
PROTECTIVE_STATE_PATTERNS: list[PatternSpec] = [
    (
        "low",
        "protective-negative-inference",
        r"(?:尚|仍|还|目前|现阶段|暂)?(?:不能|无法|不足以|不宜|(?:尚|仍|还)?难以)"
        r"(?:(?:直接)?(?:据此|由此))?"
        r"(?:(?:直接|充分|准确|全面)地?)?"
        r"(?:对[^，,；;。！？\n]{1,16})?"
        rf"(?:推定|推论|推断|外推|判断|认定|说明|证明|得出|确定|比较|评估|"
        r"开展[^。！？\n]{0,18}分析|"
        rf"形成[^。！？\n]{{0,{PROTECTIVE_DECISION_OBJECT_CHARS}}}(?:结论|决定|意见|安排)|"
        rf"作为[^。！？\n]{{0,{PROTECTIVE_BASIS_OBJECT_CHARS}}}依据)",
        "疑似作者追加的保护性推断或依据限定。默认优先删除该尾句；原材料业务事实或用户指定条款按原意保留，并用准确阶段、依据和程度改写原句。仅为复核线索，不自动删除或阻止交付。",
    ),
    (
        "low",
        "unresolved-conclusion-tail",
        rf"(?:尚未|仍未|暂未|还未|尚不|未(?!对|就|经|按|在))[^。！？\n]{{0,{UNRESOLVED_SUBJECT_CHARS}}}"
        rf"(?:形成|作出)[^。！？\n]{{0,{UNRESOLVED_RESULT_CHARS}}}(?:结论|定论|决定|意见|安排)"
        r"(?=[，,；;。！？]|$)",
        "疑似在未决事项后追加保护性续句。默认优先删除该尾句；原材料业务事实或用户指定条款按原意保留，并用准确阶段、依据和程度改写原句。仅为复核线索，不自动删除或阻止交付。",
    ),
]

DELIVERY_MODES = ("generic", "draft-body", "review-only", "gap-note-allowed")
DELIVERY_BODY_ONLY_LABELS = {"delivery-boilerplate"}

# 程序控制阈值集中命名，便于区分“流程判断”与正则内部的局部长度上限。
EXCERPT_CONTEXT_CHARS = 28
QUOTE_LOOKAHEAD_LINES = 8
ATTACHMENT_LOOKBACK_LINES = 5
FRONTMATTER_METADATA_LOOKAHEAD_LINES = 7
EXPECTED_THREE_PART_COUNT = 3
MIN_THREE_PART_ITEM_CHARS = 30
MIN_TOKEN_SOURCE_CHARS = 12
DUPLICATE_NGRAM_SIZES = (2, 3)
MIN_DUPLICATE_PARAGRAPH_CHARS = 60
MIN_DUPLICATE_SHARED_TOKENS = 18
MIN_DUPLICATE_TOKEN_RATIO = 0.42
MIN_CROSS_SECTION_SHARED_TOKENS = 22
MIN_CROSS_SECTION_TOKEN_RATIO = 0.55
DUPLICATE_MATCH_PREVIEW_TOKENS = 6
EXPLANATORY_TAIL_WINDOW_PARAGRAPHS = 5
EXPLANATORY_TAIL_MIN_MATCHES = 3
MIN_EXPLANATORY_TAIL_PARAGRAPH_CHARS = 45
EXPLANATORY_TAIL_MAX_PURPOSE_CHARS = 52
EXPLANATORY_TAIL_MAX_QUALIFIER_CHARS = 8
MIN_UNRESOLVED_STATE_CHAIN_ITEMS = 3
PLAIN_SECTION_HEADING_MAX_CHARS = 32
TITLE_SCAN_LINES = 12
MIN_TITLE_CHARS = 4
MAX_TITLE_CHARS = 90
PROJECT_CARD_CONSECUTIVE_FIELDS = 3
PROJECT_CARD_TOTAL_FIELDS = 4
FREQUENT_LIST_MARKER_COUNT = 8
CODE_FENCE_MATCH_PREVIEW_CHARS = 20
ATTACHMENT_NUMBER_ITEM_PATTERN = re.compile(r"^\s*[0-9]+[.)]\s+")
FENCE_MARKER_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\r\n]*)$")
JSON_INDENT = 2
EXIT_SUCCESS = 0
EXIT_STRICT_FINDING = 1
EXIT_INPUT_ERROR = 2

# 扫描输入与 DOCX 读取的资源上限：超限按输入错误处理，不静默截断。
MAX_SCAN_CHARS = 300_000
DOCX_MAX_PART_BYTES = 20 * 1024 * 1024
DOCX_MAX_TOTAL_BYTES = 60 * 1024 * 1024
DOCX_MAX_COMPRESSION_RATIO = 100
DOCX_MAX_HEADER_FOOTER_PARTS = 50
DOCX_DTD_NEEDLES = (
    b"<!doctype",
    b"<\x00!\x00d\x00o\x00c\x00t\x00y\x00p\x00e",
    b"\x00<\x00!\x00d\x00o\x00c\x00t\x00y\x00p\x00e",
)

# 同名标签的重叠去重只回看最近若干跨度，避免单行命中很多时的二次方检查。
SPAN_DEDUP_WINDOW = 64

# 结构检查的成对比较预算：超过整篇两两阈值后改用固定滑窗，保持有界。
DUPLICATE_FULL_PAIRWISE_LIMIT = 200
DUPLICATE_COMPARE_WINDOW = 20

# 同一数字加单位出现在多个段落时只给结构线索，不判断主旨或事实。
NUMBER_UNIT_PATTERN = re.compile(
    r"(?<!\d)\d+(?:\.\d+)?\s?"
    r"(?:万元|亿元|万|亿|元|%|％|人次|人|次|个|项|套|台|张|份|吨|公斤|平方米|公里|小时|架|辆|批)"
)
MIN_NUMBER_PARAGRAPH_REPEATS = 3
NUMBER_REPEAT_MAX_FINDINGS = 5

# 未决与保护性状态句只在尾部附加或同段重复时提示 low。
PROTECTIVE_STATE_MIN_PARAGRAPH_MATCHES = 2
PROTECTIVE_STATE_TAIL_WINDOW_CHARS = 20
PROTECTIVE_STATE_TAIL_PATTERN = re.compile(
    r"(?:[，,；;]|但(?:是)?)[^。！？!?\n]{0,12}$"
)

# 对比骨架聚合：同一骨架出现 3 次以上才给一条 low。
PAIRED_SKELETON_MIN_COUNT = 3

# 常规机关公文高频规范惯用语：偶用属正常公文语感，同篇重复 3 次及以上才给一条 low。
OFFICIAL_IDIOM_TERMS: tuple[str, ...] = (
    "高度重视",
    "充分发挥",
    "不断提升",
    "持续推进",
    "提供有力支撑",
    "奠定坚实基础",
    "再上新台阶",
)
OFFICIAL_IDIOM_OVERUSE_THRESHOLD = 3
OFFICIAL_IDIOM_PARAGRAPH_THRESHOLD = 3
JINXING_CLUSTER_WINDOW_CHARS = 120
JINXING_LONG_OR_STATUTORY_THRESHOLD = 4
DECIMAL_OUTLINE_HEADING_PATTERN = re.compile(
    r"^\d+(?:\.\d+)+[ \t]+(?!万元|亿元|万|亿|元|%|％|人|次|个|项|套|台|吨|米|公里|小时)[\u4e00-\u9fffⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]"
)
STATUTORY_ARTICLE_LINE_PATTERN = re.compile(r"^第[一二三四五六七八九十百零0-9]+条(?:\s|　|$)")
DECIMAL_SUBHEADING_CHAPTER_RE = re.compile(
    r"^\s*(\d+)\.\d+(?:\.\d+)*[ \t]+(?!万元|亿元|万|亿|元|倍|%|％|人|次|个|项|套|台|吨|米|公里|小时)[\u4e00-\u9fffⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]"
)
DECIMAL_CHAPTER_HEADING_RE = re.compile(r"^\s*(\d+)\.[ \t]+[\u4e00-\u9fff]{1,20}\s*$")
CN_NUMBER_LEADING_HEADING_RE = re.compile(r"^\s*\d+(?:\.\d+)*[ \t\u00a0]+[\u4e00-\u9fff]")
CN_NUMBER_CAPTION_RE = re.compile(r"^\s*(?:表|图)\d+(?:\.\d+)*[ \t\u00a0]+[\u4e00-\u9fff]")
CN_NUMBER_DATELINE_RE = re.compile(r"^\s*[\u4e00-\u9fff]{2,12}[ \t\u00a0]+\d{4}-\d{2}-\d{2}\s*$")
CN_NUMBER_META_LINE_RE = re.compile(r"^\s*(?:日期|时间|来源|发布时间|地址|备案号|网站标识码|索引号|文号)[：:]")
TIER_THRESHOLD_RE = re.compile(
    r"(?<![一二三四五六七八九十百千零\d])([一二三四五六七八九十百千零\d]{1,16}(?:\.\d{1,4})?)[ \t]{0,4}((?:人|万元|亿元|元|倍|%|％|日|小时)(?:以上|以下))"
)
CONDITIONAL_DUTY_TAIL_RE = re.compile(
    r"^[^。！？；;\n]{0,16}的[，,]\s*[\u4e00-\u9fff]{0,10}(?:应当|应|须|必须|可以|由|按照|参照)"
)
LEXICAL_DE_WORDS_RE = re.compile(r"目的|的确|标的")

# 输出到人读终端时统一转义的控制、零宽和双向字符。
UNSAFE_OUTPUT_PATTERN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)

WORD_MAIN_NAMESPACES = {
    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}",
    "{http://purl.oclc.org/ooxml/wordprocessingml/main}",
}
MARKUP_COMPATIBILITY_NAMESPACE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

FORMAT_PATTERNS: list[PatternSpec] = [
    ("medium", "halfwidth-punctuation", r"[\u4e00-\u9fff][,;:!?][\u4e00-\u9fff]", "中文正文中通常改用全角标点。"),
    ("medium", "mixed-brackets", r"（[^（）()\n]{1,30}\)|\([^（）()\n]{1,30}）", "括号全半角混配，正式中文正文应统一使用全角括号“（）”。"),
    ("medium", "non-hex-docno-brackets", r"[\u4e00-\u9fff]{1,6}\s*[\[(【（]20\d{2}[\])】）]\s*第?0?\d+号|〔20\d{2}〕(?:第\d+|0\d+)号", "发文字号年份应使用六角括号“〔〕”，序号不加“第”且不补零（如“××发〔2026〕5号”）。"),
    ("low", "ascii-ellipsis-dash", r"[\u4e00-\u9fff]\s*(?:\.{3,}|-{3,})\s*[\u4e00-\u9fff]", "中文正文中省略号应使用“……”，破折号应使用“——”，避免使用半角“...”或“---”。"),
    ("medium", "jiezhi-date-misuse", r"截止(?=(?:20\d{2}年|\d{1,2}月|\d{1,2}日|目前|当前|年底|月底|今日))", "“截止”后一般不直接接时间点；表截至某时点改用“截至”，或改为“××日截止”。"),
    ("medium", "jiezhi-redundancy", r"截至到|截止至", "“截至”已含“到”义，“截止”不宜直接接“至”；请改用“截至……”或“截止到……”。"),
    ("medium", "approx-number-stack", r"(?:(?<![节签预履违])约|大约|近|将近|超过|不足|多达)[ \t]{0,2}[一二三四五六七八九十百千万亿\d]{1,16}(?:\.\d{1,4})?[ \t]{0,2}(?:(?:人次|个|项|名|人|家|户|件|次|处|台|套|年|月|日|天|小时|万|亿|万元|亿元|元|公里|平方米|吨|%|％)[ \t]{0,2})?(?:左右|上下(?!游|级|限|午|文|半|班|车|岗|船|楼|梯|台|山|坡|水|岸|道)|余(?!额|款|量|热|粮|地|缺|震|波|党|毒|生|力|隙|温|威|音|韵|暇|存|留))", "概数词“约/近/超过”与“左右/上下/余”不宜叠用（如忌“约100万元左右”），请保留其一。"),
    ("medium", "multiple-decrease", r"(?:减少|下降|降低|缩减|压缩|回落|减幅|降幅)(?:了|达|超|约|近)?[ \t]{0,2}[一二三四五六七八九十\d]{1,12}(?:\.\d{1,4})?[ \t]{0,2}倍", "公文中倍数只能用于增加，下降或减少应改用百分数或分数（如“下降50%”或“减半”）。"),
    ("low", "reversed-doc-citation", r"[\u4e00-\u9fff]{1,8}〔\d{4}〕\d{1,6}号[）)]?[ \t]{0,2}《[^》\n]{2,40}》", "正式公文援引文件通常先引标题全称再括注发文字号（如“《……》（××〔2026〕×号）”）。"),
    ("medium", "confusable-bushu", r"布署", "公文规范用词为“部署”，请将“布署”改为“部署”。"),
    ("medium", "confusable-official-typo", r"担误|(?:维护|保障|保护|侵害|侵犯|损害)(?:(?!(?:机关|部门|政府|行政(?:机关|部门|主体|执法)|国家|法院|检察院))[\u4e00-\u9fff]){0,14}合法权力(?!(?:机关|范围|边界|清单|运行))|(?:公民|人民(?!法院|检察院|政府|代表大会|银行|警察|武装|军队|解放军)|群众|职工|员工|劳动者|消费者|商户|个体户|经营者|企业|当事人|个人)(?:(?!(?:机关|部门|政府|行政(?:机关|部门|主体|执法)|国家|法院|检察院))[\u4e00-\u9fff]){0,12}合法权力(?!(?:机关|范围|边界|清单|运行))|一如即往|再接再励|迫不急待|不径而走|按步就班|走头无路|融汇贯通|穿流不息|(?:招聘|招募|征集|寻物|寻人|遗失|征稿|搬迁|迁址)启示(?!录|了|着|我|人们|大家|出)|度过难关|渡过(?:节日|假期|春节|国庆|中秋|周末)|(?:生活|日常|基本)必须品|权利寻租|峻工|防讯|振灾|签暑|部暑|必竟|即然|汇萃|默守成规|一愁莫展|名符其实|甘败下风|变本加利|直接了当|竭泽而鱼|循规蹈距|提纲挈冷|滥芋充数|金榜提名|松驰|震憾|气慨|登陆(?:系统|平台|网站|官网|账号|后台|门户|政务服务|小程序|APP)|(?:来函|来文|请示|报告|函件|建议|提案)收息|享受权力|权力(?:与|和|、)?义务|(?:招标|投标|公开|政府|参与)竟(?:标|争|聘|拍|价)|(?:岗位|人员|内部|公开)竟聘|(?:不公平|公平)竟争", "疑似常见公文错别字或固定词混用，请按语境核改。"),
    ("low", "date-leading-zero", r"(?:20\d{2}年0[1-9]月|(?:20\d{2}年\d{1,2}月|\d{1,2}月)0[1-9]日)", "正式公文日期的月、日一般不补零（如“2026年9月5日”）。"),
    ("low", "missing-subject-through-make", r"(?:^|[。！？；;，,])\s*(?:通过|经过|随着)[^。！？；;\n]{2,28}[，,]\s*(?:使|让)(?=[\u4e00-\u9fff])", "核对“通过/经过……，使……”是否缺少主语；删去“通过”或“使”通常更通顺。"),
    ("low", "number-grouping-comma", r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", "确认正式中文材料中是否应取消千位分隔符。"),
    ("low", "cn-number-space", r"[\u4e00-\u9fff][ \u00a0]+\d|\d[ \u00a0]+[\u4e00-\u9fff]", "检查中文和数字之间是否误加空格。"),
    ("medium", "emoji-marker", r"[\U0001F300-\U0001FAFF]", "正式公文正文避免使用 Emoji。"),
    (
        "low",
        "markdown-bold",
        (
            r"(?:\*\*(?!\s)[^*\n]{1,80}?(?<!\s)\*\*"
            r"|(?<![\w_])__(?!\s)[^_\n]{1,80}?(?<!\s)__(?![\w_]))"
        ),
        "正式公文正文不要用 Markdown 加粗标记；改为普通小标题或正文。",
    ),
    # 星号分支避开带空白的乘式，下划线分支保留词内标识符。
    (
        "low",
        "markdown-emphasis",
        (
            r"(?:(?<!\*)\*(?![\s*])[^*\n]{1,80}?(?<![\s*])\*(?!\*)"
            r"|(?<![\w_])_(?![\s_])[^_\n]{1,80}?(?<![\s_])_(?![\w_]))"
        ),
        "正式公文正文不要用 Markdown 斜体标记；改为普通正文。",
    ),
    ("low", "markdown-heading", r"^\s*#{1,6}\s+", "正式公文正文不要用 Markdown 标题标记；改为普通小标题或正文。"),
    ("low", "western-bullet", r"^\s*(?:[-*+•●◆◇★✅☑]|[0-9]+[.)])\s+", "中文正式正文避免频繁使用西式项目符号或 1. 2. 编号；必要清单可保留。"),
]

# 面向约 2k-5k 字正式材料的低风险经验线，只提示术语过度集中，不作为硬失败或自动改写依据。
REPEAT_TERMS: dict[str, int] = {
    "边界": 4,  # 合规、职责和测算说明常用词，4 次起提示是否重复限定。
    "底座": 6,  # 技术材料可合理多次出现，阈值高于一般空泛词。
    "闭环": 2,  # 高频治理热词，隐患/监督管理专境外重复出现提示改为全过程管理或具体落实反馈机制。
    "赋能": 3,  # 近年数字/人工智能政策文偶见 1-2 次，3 次起提示改为支持、助力或具体作用。
    "生态": 4,  # 产业和平台材料常用词，4 次起提示是否泛化。
    "抓手": 2,  # 高频治理热词，常规短稿重复出现提示改为着力点、载体或具体举措。
    "收口": 2,  # 职场黑话，重复出现提示改为汇总、收尾或结项。
    "拉齐": 2,  # 职场黑话，重复出现提示改为统一标准或协同衔接。
    "颗粒度": 2,  # 职场黑话，重复出现提示改为细化或精细化水平。
    "打法": 2,  # 职场黑话，重复出现提示改为具体做法或工作举措。
    "破局": 2,  # 职场黑话，重复出现提示改为突破或解决难点。
    "底层逻辑": 2,  # 职场黑话，重复出现提示改为内在规律或基本原则。
    "全链路": 2,  # 职场黑话，重复出现提示改为全过程或全链条。
    "倒逼": 2,  # 偏口语行话，重复出现提示改为推动或促进。
    "矩阵": 3,  # 组织和传播材料常用词，3 次起提示是否堆概念。
    "多措并举": 2,  # 空泛并举套话，重复出现提示改为具体举措。
    "靶向发力": 2,  # 抽象黑话，重复出现提示改为具体对象与动作。
    "立体化": 2,  # 空泛形容词，重复出现提示改成实际措施。
    "打通最后一公里": 2,  # 套话，重复出现提示改为具体衔接事项。
    "形成合力": 3,  # 结尾套话，高频出现提示写出明确分工协同。
}

JINXING_VERB_PATTERN = re.compile(r"(?<![推促增改演渐循迈奋昂精急激并])进行(?:了|过)?(?![中时曲到至前后了的])[\u4e00-\u9fff]{2,6}")
JINXING_PARAGRAPH_THRESHOLD = 3
STACKED_DE_CLAUSE_THRESHOLD = 4
BOOK_TITLE_SPAN_PATTERN = re.compile(r"《[^》\n]+》")
CLAUSE_SPLIT_PATTERN = re.compile(r"[，,。！？；;：\n]+")

# 重复段落检测用的通用低信息词。不要放入“数据、系统、平台、服务、管理、实施、保障”等实义领域词。
DUPLICATE_GENERIC_TOKENS = {
    "项目",
    "工作",
    "建设",
    "方案",
    "情况",
    "相关",
    "进行",
    "通过",
    "形成",
    "推进",
    "落实",
    "有效",
    "积极",
    "全面",
    "持续",
    "推动",
    "完善",
    "确保",
}

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}

EXPLANATORY_TAIL_PATTERN = re.compile(
    rf"为[^。！？；\n]{{2,{EXPLANATORY_TAIL_MAX_PURPOSE_CHARS}}}"
    rf"提供(?:了)?[^。！？；\n]{{0,{EXPLANATORY_TAIL_MAX_QUALIFIER_CHARS}}}"
    r"(?:基础|依据|支撑|保障|条件)[。！？]?\s*$"
)
PLAIN_SECTION_HEADING_PATTERN = re.compile(
    rf"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十0-9]+[章节]|"
    rf"[（(][一二三四五六七八九十0-9]+[）)])[^。！？!?；;：:]{{1,{PLAIN_SECTION_HEADING_MAX_CHARS}}}$"
)
UNRESOLVED_PREDICATE_PATTERN = re.compile(
    r"(?:尚未|仍未|暂未|还未|未能|尚无|仍无|暂无)\s*(?=[\u4e00-\u9fff])"
)
SOURCE_EXCERPT_PREFIX_PATTERN = re.compile(
    r"^[^：:\n]{0,60}(?:原文|原句|引文|引用|待审核(?:片段|内容|原稿)?|用户原话|用户引语)(?:如下)?[ \t]{0,4}[：:]"
)


def docx_zero_font_finding(
    path: Path, run: ElementTree.Element, part: str, run_number: int, line: int,
) -> Finding | None:
    """只检查有文字运行的直接字号，不展开样式继承或历史格式。"""

    namespace = run.tag.rsplit("}", 1)[0] + "}"
    if namespace not in WORD_MAIN_NAMESPACES:
        return None
    text = "".join(item.text or "" for item in run.findall(f"{namespace}t"))
    properties = run.find(f"{namespace}rPr")
    if not text.strip() or properties is None:
        return None
    hidden = properties.find(f"{namespace}vanish")
    if hidden is not None and hidden.get(f"{namespace}val", "true").lower() not in {"0", "false", "off"}:
        return None
    if not any(
        re.fullmatch(r"0+", size.get(f"{namespace}val", "").strip())
        for size in properties.findall(f"{namespace}sz")
    ):
        return None
    return Finding(
        path=str(path), line=line, severity="high", label="docx-zero-font-size",
        match=f"{part} 第 {run_number} 个文本运行：w:sz=0",
        excerpt=f"{' '.join(text.split())[:80]}｜显式字号为 0（半磅单位），相应字符可能不可见；按模板核对字号并渲染复核。",
    )


def dtd_payload_present(data: bytes) -> bool:
    """检查 DTD 声明：按 UTF-8/ASCII 与 UTF-16 小端、大端字节形式分别匹配。"""

    lowered = data.lower()
    return any(needle in lowered for needle in DOCX_DTD_NEEDLES)


def docx_content_elements(root: ElementTree.Element) -> Iterable[ElementTree.Element]:
    """每个 AlternateContent 只取首个有可提取文字的 Choice，否则取 Fallback。

    这是文本提取策略，不模拟 Word 对 Requires 扩展的渲染支持。自底向上处理嵌套
    备选内容，再迭代遍历选中分支，避免反复扫描子树或依赖 Python 递归深度。
    """

    has_text: set[ElementTree.Element] = set()
    selected: dict[ElementTree.Element, ElementTree.Element | None] = {}
    for elem in reversed(list(root.iter())):
        children = list(elem)
        if elem.tag == f"{MARKUP_COMPATIBILITY_NAMESPACE}AlternateContent":
            choices = [child for child in children if child.tag == f"{MARKUP_COMPATIBILITY_NAMESPACE}Choice"]
            fallback = elem.find(f"{MARKUP_COMPATIBILITY_NAMESPACE}Fallback")
            default = fallback if fallback is not None else next(iter(choices), None)
            branch = next((child for child in choices if child in has_text), default)
            selected[elem] = branch
            children = [branch] if branch is not None else []
        if (elem.tag.rsplit("}", 1)[-1] == "t" and (elem.text or "").strip()) or any(
            child in has_text for child in children
        ):
            has_text.add(elem)

    pending = [root]
    while pending:
        elem = pending.pop()
        yield elem
        if elem in selected:
            branch = selected[elem]
            if branch is not None:
                pending.append(branch)
        else:
            pending.extend(reversed(elem))


def run_is_hidden(run: ElementTree.Element) -> bool:
    """判断单个文本运行是否标记了 Word 隐藏文字（w:vanish）。"""

    namespace = run.tag.rsplit("}", 1)[0] + "}" if "}" in run.tag else ""
    if namespace not in WORD_MAIN_NAMESPACES:
        return False
    properties = run.find(f"{namespace}rPr")
    if properties is None:
        return False
    hidden = properties.find(f"{namespace}vanish")
    return hidden is not None and hidden.get(f"{namespace}val", "true").lower() not in {"0", "false", "off"}


def _safe_read_docx_part(
    zf: zipfile.ZipFile,
    name: str,
    total_budget: list[int] | None,
    *,
    label: str = "DOCX 部件",
) -> bytes:
    """Bounded streaming read of a DOCX ZIP member, immune to spoofed Central Directory sizes."""
    info = zf.getinfo(name)
    if info.file_size > DOCX_MAX_PART_BYTES or (
        info.compress_size and info.file_size / info.compress_size > DOCX_MAX_COMPRESSION_RATIO
    ):
        raise InputReadError(f"{label}过大或压缩比异常: {name}")
    try:
        with zf.open(info, "r") as stream:
            raw = stream.read(DOCX_MAX_PART_BYTES + 1)
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, OSError) as exc:
        raise InputReadError(f"{label}解压损坏或受加密保护: {name}") from exc
    if len(raw) > DOCX_MAX_PART_BYTES:
        raise InputReadError(f"{label}实际大小超过限制: {name}")
    if info.compress_size and len(raw) / info.compress_size > DOCX_MAX_COMPRESSION_RATIO:
        raise InputReadError(f"{label}压缩比异常: {name}")
    if total_budget is not None:
        total_budget[0] += len(raw)
        if total_budget[0] > DOCX_MAX_TOTAL_BYTES:
            raise InputReadError(f"{label}解压总量超过上限: {name}")
    if dtd_payload_present(raw):
        raise InputReadError(f"{label}含不安全 DTD 声明，拒绝解析: {name}")
    return raw


def _resolve_docx_rel_parts(zf: zipfile.ZipFile, part_names: set[str]) -> dict[str, list[str]]:
    """Discover DOCX story parts (comments/header/footer/footnotes/endnotes) from OOXML relationships plus default names."""
    buckets: dict[str, list[str]] = {
        "comments": [],
        "header": [],
        "footer": [],
        "footnotes": [],
        "endnotes": [],
    }
    rel_suffix_map = {
        "/comments": "comments",
        "/header": "header",
        "/footer": "footer",
        "/footnotes": "footnotes",
        "/endnotes": "endnotes",
    }

    def _add(kind: str, target_part: str) -> None:
        if target_part in part_names and target_part not in buckets[kind]:
            buckets[kind].append(target_part)

    rel_files = sorted(
        name for name in part_names if name.endswith(".rels") and (name == "_rels/.rels" or name.startswith("word/_rels/"))
    )
    priority_rels = [n for n in ("_rels/.rels", "word/_rels/document.xml.rels") if n in rel_files]
    rel_files = priority_rels + [n for n in rel_files if n not in priority_rels]
    if len(rel_files) > 200:
        raise InputReadError(f"DOCX 关系部件数量超过安全上限（>200），拒绝静默截断跳过: {len(rel_files)}")
    rel_budget = [0]
    for rel_name in rel_files:
        raw = _safe_read_docx_part(zf, rel_name, rel_budget, label="DOCX 关系部件")
        try:
            rel_root = ElementTree.fromstring(raw)
        except ElementTree.ParseError as exc:
            raise InputReadError(f"DOCX 关系部件 XML 损坏，拒绝静默跳过: {rel_name}") from exc
        base_dir = "" if rel_name == "_rels/.rels" else posixpath.dirname(posixpath.dirname(rel_name))
        for elem in rel_root.iter():
            if elem.tag.rsplit("}", 1)[-1] != "Relationship":
                continue
            if (elem.get("TargetMode") or "").lower() == "external":
                continue
            rel_type = elem.get("Type") or ""
            target = (elem.get("Target") or "").strip()
            if not target:
                continue
            matched_kind = next((k for suf, k in rel_suffix_map.items() if rel_type.endswith(suf)), None)
            if matched_kind is None:
                continue
            resolved = posixpath.normpath(target.lstrip("/")) if target.startswith("/") else posixpath.normpath(posixpath.join(base_dir, target))
            if not resolved.startswith(".."):
                _add(matched_kind, resolved)

    # Fallback default naming patterns when relationships omit optional auxiliary files
    for name in sorted(part_names):
        if re.fullmatch(r"word/comments[^/]*\.xml", name):
            _add("comments", name)
        elif re.fullmatch(r"word/header[^/]*\.xml", name):
            _add("header", name)
        elif re.fullmatch(r"word/footer[^/]*\.xml", name):
            _add("footer", name)
        elif re.fullmatch(r"word/footnotes[^/]*\.xml", name):
            _add("footnotes", name)
        elif re.fullmatch(r"word/endnotes[^/]*\.xml", name):
            _add("endnotes", name)
    return buckets


def read_docx(
    path: Path,
    scope: str = "all",
    *,
    format_findings: list[Finding] | None = None,
    skip_hidden: bool = False,
) -> str:
    """读取全部检查部件，或仅读取用于正文篇幅统计的主文档。

    读取前检查部件大小、压缩比和解压总量，拒绝含 DTD 的部件；--format 时仅统计
    批注、修订和隐藏文字数量，不修改文件。skip_hidden=True 时跳过 w:vanish 隐藏运行
    正文，避免隐藏文字混入可见篇幅统计。
    """

    pieces: list[str] = []
    line_number = 1
    if scope not in {"main-document", "all"}:
        raise ValueError(f"unsupported DOCX scope: {scope}")
    total_bytes = 0
    residue = {"comments": 0, "insertions": 0, "deletions": 0, "hidden": 0}
    count_residue = format_findings is not None
    try:
        with zipfile.ZipFile(path) as zf:
            part_names = set(zf.namelist())
            if "word/document.xml" not in part_names:
                raise InputReadError(f"DOCX 缺少主文档内容: {path}")
            rel_parts = _resolve_docx_rel_parts(zf, part_names)
            comment_part_set = set(rel_parts["comments"])
            xml_names = ["word/document.xml"]
            if scope == "all":
                note_parts = rel_parts["header"] + rel_parts["footer"]
                if len(note_parts) > DOCX_MAX_HEADER_FOOTER_PARTS:
                    raise InputReadError(f"DOCX 页眉页脚部件过多: {len(note_parts)}")
                xml_names.extend(note_parts)
                xml_names.extend(rel_parts["footnotes"])
                xml_names.extend(rel_parts["endnotes"])
                xml_names.extend(rel_parts["comments"])
            elif count_residue and rel_parts["comments"]:
                xml_names.extend(rel_parts["comments"])
            total_budget = [0]
            for name in dict.fromkeys(xml_names):
                if name not in part_names:
                    continue
                data = _safe_read_docx_part(zf, name, total_budget, label="DOCX 部件")
                root = ElementTree.fromstring(data)
                if format_findings is not None and name == "word/document.xml":
                    format_findings.extend(_scan_docx_tables_from_root(root, str(path)))
                if name in comment_part_set:
                    if count_residue:
                        for elem in docx_content_elements(root):
                            tag = elem.tag.rsplit("}", 1)[-1]
                            namespace = elem.tag.rsplit("}", 1)[0] + "}" if "}" in elem.tag else ""
                            if namespace in WORD_MAIN_NAMESPACES and tag == "comment":
                                residue["comments"] += 1
                    continue
                run_number = 0
                hidden_run_children: set[ElementTree.Element] = set()
                in_table_cell_elems: set[ElementTree.Element] = set()
                gongwen_title_br_elems: set[ElementTree.Element] = set()
                if name == "word/document.xml":
                    for tbl_elem in root.iter():
                        if tbl_elem.tag.rsplit("}", 1)[-1] == "tbl":
                            for sub in tbl_elem.iter():
                                in_table_cell_elems.add(sub)
                    for p_elem in root.iter():
                        if p_elem.tag.rsplit("}", 1)[-1] != "p":
                            continue
                        p_ns = p_elem.tag.rsplit("}", 1)[0] + "}" if "}" in p_elem.tag else ""
                        ppr = p_elem.find(f"{p_ns}pPr")
                        pstyle = ppr.find(f"{p_ns}pStyle") if ppr is not None else None
                        if pstyle is not None and pstyle.get(f"{p_ns}val") == "GongwenTitle":
                            for sub in p_elem.iter():
                                if sub.tag.rsplit("}", 1)[-1] == "br":
                                    gongwen_title_br_elems.add(sub)
                for elem in docx_content_elements(root):
                    tag = elem.tag.rsplit("}", 1)[-1]
                    namespace = elem.tag.rsplit("}", 1)[0] + "}" if "}" in elem.tag else ""
                    if count_residue and namespace in WORD_MAIN_NAMESPACES:
                        if tag == "ins":
                            residue["insertions"] += 1
                        elif tag == "del":
                            residue["deletions"] += 1
                        elif tag == "vanish" and elem.get(f"{namespace}val", "true").lower() not in {"0", "false", "off"}:
                            residue["hidden"] += 1
                        elif tag == "comment":
                            residue["comments"] += 1
                    if tag == "r":
                        run_number += 1
                        if skip_hidden and run_is_hidden(elem):
                            for child_tag in ("t", "br", "tab", "noBreakHyphen"):
                                hidden_run_children.update(elem.findall(f"{namespace}{child_tag}"))
                        if format_findings is not None:
                            finding = docx_zero_font_finding(path, elem, name, run_number, line_number)
                            if finding is not None:
                                format_findings.append(finding)
                    if tag == "t" and elem.text:
                        if skip_hidden and elem in hidden_run_children:
                            continue
                        pieces.append(elem.text.replace("\u2060", ""))
                        line_number += elem.text.count("\n")
                    elif tag == "noBreakHyphen":
                        if skip_hidden and elem in hidden_run_children:
                            continue
                        pieces.append("-")
                    elif tag == "br":
                        if skip_hidden and elem in hidden_run_children:
                            continue
                        if elem in gongwen_title_br_elems:
                            continue
                        pieces.append("\n")
                        line_number += 1
                    elif tag == "tr":
                        if pieces and pieces[-1] != "\n":
                            pieces.append("\n")
                            line_number += 1
                    elif tag == "tc":
                        if pieces and pieces[-1] not in ("\n", "\t"):
                            pieces.append("\t")
                    elif tag == "p":
                        if pieces:
                            if elem in in_table_cell_elems:
                                if pieces[-1] not in ("\n", "\t"):
                                    pieces.append(" ")
                            else:
                                pieces.append("\n")
                                line_number += 1
                    elif tag == "tab":
                        if skip_hidden and elem in hidden_run_children:
                            continue
                        pieces.append("\t")
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError) as exc:
        diag = diagnose_ooxml_file(path, expected="docx")
        raise InputReadError(diag or f"文件损坏或不是有效 DOCX: {path}") from exc
    except ElementTree.ParseError as exc:
        raise InputReadError(f"DOCX 内部 XML 无法解析: {path}") from exc
    if count_residue and any(residue.values()):
        details = [
            f"{label} {residue[key]} 处"
            for key, label in (
                ("comments", "批注"), ("insertions", "修订插入"),
                ("deletions", "修订删除"), ("hidden", "隐藏文字"),
            )
            if residue[key]
        ]
        format_findings.append(
            Finding(
                path=str(path), line=1, severity="low", label="docx-review-residue",
                match="、".join(details),
                excerpt="DOCX 中含批注、修订或隐藏文字痕迹；对外报送或公开发布前核对数量并由用户决定处理范围，脚本不自动清除。",
            )
        )
    return "".join(pieces)


def scan_docx_public_aux_parts(
    path: Path,
    *,
    include_headers_footers: bool = True,
    include_notes: bool = True,
    include_hidden_main: bool = True,
) -> list[Finding]:
    """对外公开模式（--public）单独扫描 DOCX 批注、修订删除(<w:delText>)、隐藏文字(<w:vanish>)、脚注尾注、页眉页脚与文档属性(core/app/custom)中的未脱敏隐私/密级信息，不污染正文文风与字数。"""

    findings: list[Finding] = []
    seen_aux: set[tuple[str, str]] = set()

    def _scan_labeled_text(raw_text: str, tag_label: str, part_basename: str) -> None:
        cleaned = raw_text.strip()
        if not cleaned:
            return
        part_source = prepare_scan_source(cleaned, "draft-body")
        for hit in public_release_leak_findings(str(path), part_source):
            dedup_key = (hit.label, hit.match)
            if dedup_key in seen_aux:
                continue
            seen_aux.add(dedup_key)
            findings.append(
                Finding(
                    path=hit.path,
                    line=hit.line,
                    severity=hit.severity,
                    label=hit.label,
                    match=hit.match,
                    excerpt=f"[{tag_label} {part_basename}] {hit.excerpt}",
                )
            )

    def _extract_del_and_hidden(root: ElementTree.Element, *, want_hidden: bool) -> tuple[str, str]:
        del_lines: list[str] = []
        hidden_lines: list[str] = []
        for elem in docx_content_elements(root):
            tag = elem.tag.rsplit("}", 1)[-1]
            if tag == "p":
                has_del = False
                pre_del_chunks: list[str] = []
                del_only_chunks: list[str] = []
                for sub in elem.iter():
                    st = sub.tag.rsplit("}", 1)[-1]
                    if st == "del":
                        has_del = True
                        for d_el in sub.iter():
                            if d_el.tag.rsplit("}", 1)[-1] == "delText" and d_el.text:
                                del_only_chunks.append(d_el.text)
                if has_del:
                    if del_only_chunks:
                        del_lines.append("".join(del_only_chunks))
                    # Reconstruct pre-revision paragraph (non-<w:ins> <w:t> + <w:delText>) to catch partial tracked edits of phones/IDs
                    ins_desc: set[ElementTree.Element] = set()
                    for sub in elem.iter():
                        if sub.tag.rsplit("}", 1)[-1] == "ins":
                            ins_desc.update(sub.iter())
                    for sub in elem.iter():
                        st = sub.tag.rsplit("}", 1)[-1]
                        if st == "delText" and sub.text:
                            pre_del_chunks.append(sub.text)
                        elif st == "t" and sub.text and sub not in ins_desc:
                            pre_del_chunks.append(sub.text)
                    if pre_del_chunks:
                        del_lines.append("".join(pre_del_chunks))
                if want_hidden:
                    p_hid: list[str] = []
                    for r_el in elem.iter():
                        if r_el.tag.rsplit("}", 1)[-1] == "r" and run_is_hidden(r_el):
                            for child in r_el:
                                ct = child.tag.rsplit("}", 1)[-1]
                                if ct in ("t", "delText") and child.text:
                                    p_hid.append(child.text)
                    if p_hid:
                        hidden_lines.append("".join(p_hid))
        return "\n".join(del_lines), "\n".join(hidden_lines)

    try:
        with zipfile.ZipFile(path) as zf:
            part_names = set(zf.namelist())
            rel_parts = _resolve_docx_rel_parts(zf, part_names)
            aux_parts: list[tuple[str, str]] = []
            for cname in rel_parts["comments"]:
                aux_parts.append((cname, "批注"))
            if include_notes:
                for fn in rel_parts["footnotes"]:
                    aux_parts.append((fn, "脚注"))
                for en in rel_parts["endnotes"]:
                    aux_parts.append((en, "尾注"))
            if include_headers_footers:
                hf_all = [(n, "页眉") for n in rel_parts["header"]] + [(n, "页脚") for n in rel_parts["footer"]]
                if len(hf_all) > 50:
                    raise InputReadError(f"DOCX 页眉/页脚部件数量超过安全上限（>50），无法完成公开脱敏核查: {path}")
                aux_parts.extend(hf_all)
            for prop_name in sorted(n for n in part_names if n.startswith("docProps/") and n.endswith(".xml")):
                prop_zh = {
                    "docProps/core.xml": "文档属性",
                    "docProps/app.xml": "文档扩展属性",
                    "docProps/custom.xml": "文档自定义属性",
                }.get(prop_name, "文档属性")
                aux_parts.append((prop_name, prop_zh))

            parsed_cache: dict[str, ElementTree.Element] = {}
            total_aux_budget = [0]

            def _read_xml_part(part_name: str) -> ElementTree.Element:
                if part_name in parsed_cache:
                    return parsed_cache[part_name]
                data = _safe_read_docx_part(zf, part_name, total_aux_budget, label="DOCX 辅助部件")
                try:
                    parsed_cache[part_name] = ElementTree.fromstring(data)
                except ElementTree.ParseError as exc:
                    raise InputReadError(f"DOCX 辅助部件 XML 损坏，无法完成公开脱敏核查: {part_name}") from exc
                return parsed_cache[part_name]

            # 1. Scan auxiliary XML parts (comments / notes / headers / footers / docProps — relationship-aware, no fixed filename lock-in)
            seen_part_names: set[str] = set()
            for name, label_zh in aux_parts:
                if name in seen_part_names:
                    continue
                seen_part_names.add(name)
                root = _read_xml_part(name)
                part_pieces: list[str] = []
                if name.startswith("docProps/"):
                    for elem in root.iter():
                        if elem.text and elem.text.strip():
                            part_pieces.append(elem.text.strip() + "\n")
                else:
                    for elem in docx_content_elements(root):
                        tag = elem.tag.rsplit("}", 1)[-1]
                        if tag in ("t", "delText") and elem.text:
                            part_pieces.append(elem.text)
                        elif tag in ("p", "br"):
                            if part_pieces and not part_pieces[-1].endswith("\n"):
                                part_pieces.append("\n")
                _scan_labeled_text("".join(part_pieces), label_zh, Path(name).name)

            # 2. Scan tracked deletions (<w:delText>) and hidden text (<w:vanish>) across all story parts (rel-discovered + default)
            story_parts: list[str] = []
            if "word/document.xml" in part_names:
                story_parts.append("word/document.xml")
            hf_story_parts = rel_parts["header"] + rel_parts["footer"]
            if len(hf_story_parts) > 50:
                raise InputReadError(f"DOCX 页眉/页脚部件数量超过安全上限（>50），无法完成公开脱敏核查: {path}")
            for kind_k in ("comments", "footnotes", "endnotes", "header", "footer"):
                for part_n in rel_parts[kind_k]:
                    if part_n not in story_parts:
                        story_parts.append(part_n)
            for name in story_parts:
                root = _read_xml_part(name)
                want_hidden = include_hidden_main if name == "word/document.xml" else True
                del_text, hid_text = _extract_del_and_hidden(root, want_hidden=want_hidden)
                if del_text:
                    _scan_labeled_text(del_text, "修订删除文本", Path(name).name)
                if hid_text:
                    _scan_labeled_text(hid_text, "隐藏文字", Path(name).name)

            # 3. Scan w:author attributes across ALL word/*.xml parts (document, styles, comments*, custom headers/footers, notes, etc.)
            all_word_xml = sorted(
                n for n in part_names if n.startswith("word/") and n.endswith(".xml") and not n.startswith("word/_rels/")
            )
            if len(all_word_xml) > 120:
                raise InputReadError(f"DOCX word XML 部件数量超过安全上限（>120），无法完成公开脱敏核查: {path}")
            for name in all_word_xml:
                root = _read_xml_part(name)
                author_vals: list[str] = []
                for elem in root.iter():
                    for attr_k, attr_v in elem.attrib.items():
                        if attr_k.rsplit("}", 1)[-1] == "author" and attr_v and attr_v.strip():
                            author_vals.append(attr_v.strip())
                if author_vals:
                    _scan_labeled_text("\n".join(dict.fromkeys(author_vals)) + "\n", "批注/修订作者", Path(name).name)
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, OSError) as exc:
        raise InputReadError(f"无法读取 DOCX 辅助部件进行公开脱敏核查: {path}") from exc
    return findings


def read_text(
    path_arg: str,
    encoding: str | None,
    *,
    docx_scope: str = "all",
    docx_format_findings: list[Finding] | None = None,
    docx_skip_hidden: bool = False,
) -> tuple[str, str]:
    """读取文本；docx_scope 与 docx_skip_hidden 仅影响 DOCX，默认保持全包检查行为。"""

    if path_arg == "-":
        if hasattr(sys.stdin, "buffer"):
            try:
                raw_stdin = read_limited_bytes(None, label="<stdin>")
            except ValueError as exc:
                raise InputReadError(str(exc)) from exc
            stdin_encs = [encoding] if encoding else ["utf-8-sig", "utf-8"]
            for enc in stdin_encs:
                if not enc:
                    continue
                try:
                    return "<stdin>", raw_stdin.decode(enc)
                except UnicodeDecodeError:
                    continue
                except LookupError as exc:
                    raise InputReadError(f"不支持的文本编码: {enc}: <stdin>") from exc
            raise InputReadError(f"标准输入包含非法编码字节（期望 {', '.join(stdin_encs)}），请转换编码或显式传 --encoding")
        text_stdin = sys.stdin.read()
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text_stdin):
            raise InputReadError("标准输入包含非法 UTF-8 字节序列，请转换编码后重试")
        return "<stdin>", text_stdin.lstrip("\ufeff")

    path = Path(path_arg)
    try:
        if path.suffix.lower() == ".docx":
            return str(path), read_docx(
                path,
                scope=docx_scope,
                format_findings=docx_format_findings,
                skip_hidden=docx_skip_hidden,
            )
        if path.suffix.lower() in {".doc", ".wps", ".rtf", ".pdf", ".xls", ".xlsx", ".ppt", ".pptx"}:
            diag = diagnose_ooxml_file(path, expected="docx")
            if diag:
                raise InputReadError(diag)
        try:
            raw = read_limited_bytes(path, label=str(path))
        except ValueError as exc:
            raise InputReadError(str(exc)) from exc
    except InputReadError:
        raise
    except FileNotFoundError as exc:
        raise InputReadError(f"文件不存在: {path}") from exc
    except PermissionError as exc:
        raise InputReadError(f"无权限读取文件: {path}") from exc
    except OSError as exc:
        raise InputReadError(f"无法读取文件: {path}: {exc}") from exc

    encodings = [encoding] if encoding else ["utf-8-sig", "utf-8", "gb18030"]
    for enc in encodings:
        if not enc:
            continue
        try:
            return str(path), raw.decode(enc)
        except UnicodeDecodeError:
            continue
        except LookupError as exc:
            raise InputReadError(f"不支持的文本编码: {enc}: {path}") from exc
    diag = diagnose_ooxml_file(path, expected="docx")
    if diag:
        raise InputReadError(diag)
    raise InputReadError(f"无法按文本编码解码文件（{', '.join(encodings)}）: {path}")


def excerpt(line: str, start: int, end: int) -> str:
    left = max(0, start - EXCERPT_CONTEXT_CHARS)
    right = min(len(line), end + EXCERPT_CONTEXT_CHARS)
    value = line[left:right].strip()
    return re.sub(r"\s+", " ", value)


def printable(value: str) -> str:
    """把控制、零宽和双向字符转成可见转义，避免人读输出被终端序列利用。"""

    return UNSAFE_OUTPUT_PATTERN.sub(lambda match: f"\\u{ord(match.group()):04x}", value)


def inline_code_spans(line: str) -> list[tuple[int, int]]:
    """返回 Markdown 行内代码范围，供普通豁免和交付残留检查共用。"""
    spans: list[tuple[int, int]] = []
    idx = 0
    while True:
        left = line.find("`", idx)
        if left == -1:
            break
        right = line.find("`", left + 1)
        if right == -1:
            break
        spans.append((left, right + 1))
        idx = right + 1
    return spans


def inside_inline_code(line: str, start: int, end: int) -> bool:
    """匹配内容完全位于 Markdown 行内代码范围时返回 True。"""
    return any(left <= start and end <= right for left, right in inline_code_spans(line))


def quote_positions(line: str, mark: str) -> list[int]:
    """一次顺序扫描收集某引号在一行内的全部位置，避免逐次回扫后缀。"""

    positions: list[int] = []
    position = line.find(mark)
    while position != -1:
        positions.append(position)
        position = line.find(mark, position + 1)
    return positions


def next_quote_position(positions: list[int], cursor: int, start: int) -> tuple[int, int]:
    """在已排序位置表上线性推进游标，返回（位置或 -1，新游标）。"""

    while cursor < len(positions) and positions[cursor] < start:
        cursor += 1
    if cursor < len(positions):
        return positions[cursor], cursor
    return -1, cursor


def quoted_spans_by_line(lines: list[str]) -> list[list[tuple[int, int]]]:
    """返回各行引文范围；引号位置预计算后按游标推进，单行开销为线性。"""

    pairs = {"“": "”", "‘": "’", '"': '"'}
    quote_marks = set(pairs) | set(pairs.values())
    result: list[list[tuple[int, int]]] = []
    active_close: str | None = None
    for line_index, line in enumerate(lines):
        positions = {mark: quote_positions(line, mark) for mark in quote_marks}
        cursors = {mark: 0 for mark in quote_marks}
        spans: list[tuple[int, int]] = []
        idx = 0
        while idx < len(line):
            if active_close is not None:
                right, cursors[active_close] = next_quote_position(
                    positions[active_close], cursors[active_close], idx
                )
                if right == -1:
                    spans.append((idx, len(line)))
                    idx = len(line)
                else:
                    spans.append((idx, right + 1))
                    idx = right + 1
                    active_close = None
                continue

            candidates: list[tuple[int, str]] = []
            for mark in pairs:
                position, cursors[mark] = next_quote_position(positions[mark], cursors[mark], idx)
                if position != -1:
                    candidates.append((position, mark))
            if not candidates:
                break
            left, left_mark = min(candidates)
            close_mark = pairs[left_mark]
            right, cursors[close_mark] = next_quote_position(
                positions[close_mark], cursors[close_mark], left + 1
            )
            if right == -1:
                future_close = False
                for future in lines[line_index + 1 : line_index + 1 + QUOTE_LOOKAHEAD_LINES]:
                    if not future.strip():
                        break
                    if close_mark in future:
                        future_close = True
                        break
                if future_close:
                    spans.append((left, len(line)))
                    active_close = close_mark
                    idx = len(line)
                else:
                    idx = left + 1
            else:
                spans.append((left, right + 1))
                idx = right + 1
        result.append(spans)
    return result


def inside_spans(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(left <= start and end <= right for left, right in spans)


def span_starts(spans: list[tuple[int, int]]) -> list[int]:
    """取跨度起点列表；跨度按起点有序且互不重叠。"""

    return [left for left, _right in spans]


def inside_sorted_spans(
    spans: list[tuple[int, int]], starts: list[int], start: int, end: int,
) -> bool:
    """有序、互不重叠跨度的包含判断；按起点二分定位候选区间。"""

    index = bisect_right(starts, start) - 1
    return index >= 0 and end <= spans[index][1]


def explicitly_attributed_quote(
    source: ScanSource,
    line_index: int,
    start: int,
    end: int,
    quoted_spans: list[tuple[int, int]] | None = None,
    quoted_starts: list[int] | None = None,
) -> bool:
    """Only protect the quote opened directly by a source attribution."""
    spans = quoted_spans if quoted_spans is not None else source.quoted_spans[line_index]
    if quoted_starts is not None:
        index = bisect_right(quoted_starts, start) - 1
        span = spans[index] if index >= 0 and end <= spans[index][1] else None
    else:
        span = next((item for item in spans if item[0] <= start and end <= item[1]), None)
    if span is None:
        return False
    left, _right = span
    origin = line_index
    # A continued quote has a span beginning at zero; trace that same span
    # back to its opener rather than inheriting every quote in the paragraph.
    while origin >= 0:
        line = source.lines[origin]
        if left < len(line) and line[left] in {'“', '‘', '"'}:
            prefix = line[:left]
            attribution = SOURCE_EXCERPT_PREFIX_PATTERN.match(prefix)
            return bool(attribution and not prefix[attribution.end():].strip())
        if left != 0 or origin == 0 or line_index - origin >= QUOTE_LOOKAHEAD_LINES:
            return False
        origin -= 1
        prior = source.quoted_spans[origin]
        if not prior or prior[-1][1] != len(source.lines[origin]):
            return False
        left = prior[-1][0]
    return False


def spans_overlap(first: tuple[int, int], second: tuple[int, int]) -> bool:
    """两个命中区间存在共同字符时返回 True。"""

    return first[0] < second[1] and second[0] < first[1]


class SpanDeduper:
    """同名标签的重叠去重；只回看最近窗口，保证单行命中很多时开销有界。"""

    def __init__(self) -> None:
        self._recent: dict[str, deque[tuple[int, int]]] = {}

    def overlaps(self, label: str, span: tuple[int, int]) -> bool:
        recent = self._recent.get(label)
        if recent is None:
            recent = self._recent[label] = deque(maxlen=SPAN_DEDUP_WINDOW)
        elif any(spans_overlap(span, prior) for prior in recent):
            return True
        recent.append(span)
        return False


def attachment_boundary_line(
    lines: list[str], index: int, boundary: dict[int, int] | None = None,
) -> int:
    """返回 index 起向前第一个既非空行也非编号行的行号；无则 -1。

    boundary 按行号缓存回溯结果，连续编号行共享同一终点，避免重复向前走。
    """

    cursor = index
    walked: list[int] = []
    while cursor >= 0:
        if boundary is not None and cursor in boundary:
            cursor = boundary[cursor]
            break
        line = lines[cursor]
        if line.strip() and not ATTACHMENT_NUMBER_ITEM_PATTERN.match(line):
            break
        walked.append(cursor)
        cursor -= 1
    if boundary is not None:
        for visited in walked:
            boundary[visited] = cursor
    return cursor


ANCHOR_H2_LEAD_RE = re.compile(r"^\s*（[一二三四五六七八九十]+）")
ANCHOR_NUMBER_LEAD_RE = re.compile(
    r"(?:(?:名单|清单|对象|目录)|(?:名单|清单|对象|人员|公示|明细|目录)如下)[：:。]?\s*$"
)
ANCHOR_NEGATIVE_RECEIPT_RE = re.compile(r"尚未|暂未|没有收到|未收到|未提交|未报送|未形成|无此")
ATTACHMENT_HEADER_RE = re.compile(r"^[ \t]{0,8}附件(?:[ \t]{0,4}[一二三四五六七八九十0-9]{1,6})?[ \t]{0,4}[：:]")


ANCHOR_H1_STOP_RE = re.compile(r"^\s*(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十百]+[章节])")
ANCHOR_COLON_LEAD_RE = re.compile(
    r"(?:通知|事项|要求|意见|安排|决定|公告|通报|答复|分工|说明|措施|具体|重点|要点|原则|标准|条件|步骤|流程|方式|办法|如下)\s*[：:]\s*$"
)
PERIOD_NUMBER_ITEM_RE = re.compile(r"^\s*([1-9][0-9]?)\.\s+\S")


def is_attachment_number_item(
    lines: list[str], line_index: int, line: str, boundary: dict[int, int] | None = None,
) -> bool:
    """附件标题、一级/二级小标题、公文引出冒号行或名单领起行后的规范数字编号（1. 2. ...）视为合理格式。"""
    if not ATTACHMENT_NUMBER_ITEM_PATTERN.match(line):
        return False
    window = lines[max(0, line_index - ATTACHMENT_LOOKBACK_LINES) : line_index]
    if any(ATTACHMENT_HEADER_RE.match(item) for item in window):
        return True
    cursor = attachment_boundary_line(lines, line_index - 1, boundary)
    if cursor >= 0:
        anchor = lines[cursor].strip()
        if ATTACHMENT_HEADER_RE.match(anchor) or ANCHOR_H2_LEAD_RE.search(anchor):
            return True
        if (
            len(anchor) <= 32
            and not ANCHOR_NEGATIVE_RECEIPT_RE.search(anchor)
            and bool(ANCHOR_NUMBER_LEAD_RE.search(anchor))
        ):
            return True

    # GB/T 9704 规范数字序号“1. 2. ...”位于“（一）”二级标题、“一、”一级标题或公文引出冒号行（如“通知如下：”）之下，
    # 即使中间隔有引导段/多段展开，只要本节从“1.”起序亦予豁免（不设 40 行硬截断）
    m_cur = PERIOD_NUMBER_ITEM_RE.match(line)
    if m_cur:
        cur_num = int(m_cur.group(1))
        saw_one = cur_num == 1
        min_seen = cur_num
        scan_back = line_index - 1
        steps = 0
        while scan_back >= 0 and steps < 250:
            prev = lines[scan_back].strip()
            scan_back -= 1
            if not prev:
                continue
            steps += 1
            if ANCHOR_H2_LEAD_RE.match(prev) or ANCHOR_H1_STOP_RE.match(prev):
                return saw_one
            if ANCHOR_COLON_LEAD_RE.search(prev) and not ANCHOR_NEGATIVE_RECEIPT_RE.search(prev):
                if saw_one:
                    return True
                break
            m_prev = PERIOD_NUMBER_ITEM_RE.match(prev)
            if m_prev:
                pnum = int(m_prev.group(1))
                if pnum == 1:
                    saw_one = True
                    min_seen = 1
                elif pnum < min_seen:
                    min_seen = pnum
                elif pnum >= cur_num and not saw_one:
                    # Repeated same number (e.g. 9. 9. 9.) without an earlier 1. is not an ordered GB/T sequence
                    break
    return False


def external_note_heading(line: str) -> re.Match[str] | None:
    """只识别标准提示标题或明确标注正文外的旧标题，保留普通业务章节。"""
    stripped = line.strip()
    if not stripped:
        return None
    heading_prefix = (
        r"^(?:#{1,6}[ \t]{0,4})?"
        r"(?P<number>(?:[一二三四五六七八九十百0-9]{1,6}[、.．)][ \t]{0,4})|"
        r"(?:[（(][一二三四五六七八九十百0-9]{1,6}[）)][ \t]{0,4})|"
        r"(?:第[一二三四五六七八九十百0-9]{1,6}(?:章|节)[ \t]{0,4}))?"
        r"(?:[（(【\[][ \t]{0,4})?"
    )
    heading_end = r"(?=[ \t]{0,4}(?:[：:]|[）)】\]]?$))"
    explicit_note_start = re.compile(
        heading_prefix
        + r"(?:文后提示|待核提示|核对提示|影响正式报送的待确认事项|待用户确认事项|补充以下信息后(?:，文章会更完整)?|正文外待确认|正文外提示)"
        + heading_end
    )
    internal_banner_start = re.compile(
        r"^(?P<number>)【以下为(?:内部)?核对提示[^】]{0,28}】$"
    )
    contextual_trailing_tip = re.compile(
        heading_prefix
        + r"(?:提示|补充提醒)(?=[ \t]{0,4}[：:])"
    )
    marked_legacy_note_start = re.compile(
        heading_prefix
        + r"(?:文后提示|待确认事项|风险提醒|核验提示|补充信息|需补充信息|待补充事项|需确认事项)"
        r"[ \t]{0,4}[（(【\[][ \t]{0,4}(?:正文外(?:[ \t]{0,4}[，,、][ \t]{0,4}供用户确认)?|供用户确认)[ \t]{0,4}[）)】\]]"
        + heading_end
    )
    wrapped_standard_note_start = re.compile(
        heading_prefix
        + r"(?P<emphasis>\*{1,3}|_{1,3})文后提示[：:]?(?P=emphasis)"
        r"(?:[ \t]{0,4}[）)】\]])?(?:[ \t]{0,4}[：:]|$)"
    )
    hit = (
        internal_banner_start.search(stripped)
        or explicit_note_start.search(stripped)
        or marked_legacy_note_start.search(stripped)
        or wrapped_standard_note_start.search(stripped)
    )
    if hit is not None:
        return hit
    tip_hit = contextual_trailing_tip.search(stripped)
    if tip_hit is not None and re.search(
        r"待补|待核|【待补|缺项|占位|拟生成|参考样稿|供参考|本稿|初稿|草稿|成稿|"
        r"(?:材料|来料|原稿|您|用户)(?:中[^。\n]{0,16})?(?:暂|尚)?未(?:提供|说明|明确|给出)|"
        r"(?:暂|尚)?未提供[^。\n]{0,8}(?:具体|相关)?(?:数据|日期|文号|金额|落款|人名|信息)[^。\n]{0,10}(?:暂|待|留空|略|补)|"
        r"(?:我|所|AI|模型)?生成的?(?:稿件|文稿|内容)|"
        r"(?:核对|核实|审校|修改)后(?:再|视需要)?(?:使用|印发|报送|报审|发布|提交|改为|调整)|"
        r"正式(?:报送|报审|印发|发文|发布)前|"
        r"(?:补齐|补填|补充|核对|核实|确认|替换)[^。\n]{0,8}(?:落款日期|成文日期|发文字号|主送机关|报送单位|文号|落款|数据|金额|占位|缺项)|"
        r"文中[^。\n]{0,12}(?:请|待|核|补|替)|正文按原表述|想改得更贴近|补一句",
        stripped,
    ):
        return tip_hit
    meta_explain_hit = re.compile(
        heading_prefix + r"(?:材料处理说明|修改说明|说明一下|说明)(?=[ \t]{0,4}[：:])"
    ).search(stripped)
    if meta_explain_hit is not None and re.search(
        r"(?:来料|材料|题目)[^。\n]{0,10}未(?:提供|随来料提供|给出)|正文仅列出|由你给的简称规范|请与实际[^。\n]{0,10}核对|"
        r"发文字号请按|按会议纪要惯例|如需保留[^。\n]{0,16}请告诉我|"
        r"开场白里我写的是|把这两句删掉|篇幅会略(?:少|多)于|请替换为本市名称|旧数作废|材料处理说明",
        stripped,
    ):
        return meta_explain_hit
    return None


def fence_marker_length(line: str) -> int:
    """Return the length of a valid opening fence marker, or zero."""
    is_marker, marker = fence_marker_transition(None, line)
    return len(marker) if is_marker and marker is not None else 0


def fence_marker_transition(current_marker: str | None, line: str) -> tuple[bool, str | None]:
    """Recognize a fence boundary only when it can open or close the current fence."""
    match = FENCE_MARKER_PATTERN.fullmatch(line)
    if match is None:
        return False, current_marker
    marker, suffix = match.groups()
    if current_marker is None:
        if marker[0] == "`" and "`" in suffix:
            return False, None
        return True, marker
    if marker[0] == current_marker[0] and len(marker) >= len(current_marker) and not suffix.strip(" \t"):
        return True, None
    return False, current_marker


def body_lines(lines: list[str]) -> list[str]:
    """返回文末明确文后提示区之前的正文行；仅允许在文末尾部（剩余非空行 ≤ 7 且其后无正文大节/条文/结语/落款日期）截断，避免正文前部夹带导致漏检。"""
    result: list[str] = []
    fence_marker: str | None = None
    seen_nonempty = 0
    _later_body_re = re.compile(
        r"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十百零〇0-9]+[章节条]|"
        r"\d{4}年\d{1,2}月\d{1,2}日$|"
        r"(?:妥否，请批示|特此通知|特此报告|特此函告|特此复函|此复|请予批复)[。]?$)"
    )
    for idx, line in enumerate(lines):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            result.append(line)
            continue
        if fence_marker is None and external_note_heading(line) and seen_nonempty >= 1:
            tail = [ln.strip() for ln in lines[idx + 1 :] if ln.strip()]
            has_later_body = any(_later_body_re.match(ln) for ln in tail)
            max_tail = 20 if re.match(r"^【以下为(?:内部)?核对提示", line.strip()) else 7
            if len(tail) <= max_tail and not has_later_body:
                break
        if line.strip():
            seen_nonempty += 1
        result.append(line)
    return result


def is_frontmatter_delimiter(lines: list[str], line_index: int, line: str) -> bool:
    """扫描 Markdown 源文件时识别 YAML frontmatter 分隔线。"""
    if line.strip() != "---":
        return False
    if line_index == 0:
        return any(
            re.match(r"^\s*(?:name|title|description|metadata|version):", item)
            for item in lines[1 : 1 + FRONTMATTER_METADATA_LOOKAHEAD_LINES]
        )
    if lines and lines[0].strip() == "---" and "---" not in [item.strip() for item in lines[1:line_index]]:
        return any(re.match(r"^\s*(?:name|title|description|metadata|version):", item) for item in lines[1:line_index])
    return False


def frontmatter_delimiter_indices(lines: list[str]) -> set[int]:
    """一次扫描得到 YAML frontmatter 分隔线行号，避免逐行回看前缀。"""

    result: set[int] = set()
    if not lines or lines[0].strip() != "---":
        return result
    if any(
        re.match(r"^\s*(?:name|title|description|metadata|version):", item)
        for item in lines[1 : 1 + FRONTMATTER_METADATA_LOOKAHEAD_LINES]
    ):
        result.add(0)
    for index in range(1, len(lines)):
        if lines[index].strip() != "---":
            continue
        if any(re.match(r"^\s*(?:name|title|description|metadata|version):", item) for item in lines[1:index]):
            result.add(index)
        break
    return result


def supported_three_part_listing(snippet: str) -> bool:
    parts = re.split(
        r"一是|二是|三是",
        snippet,
        maxsplit=EXPECTED_THREE_PART_COUNT,
    )
    if len(parts) < EXPECTED_THREE_PART_COUNT + 1:
        return False
    for part in parts[1 : EXPECTED_THREE_PART_COUNT + 1]:
        content = re.split(r"；|。|\n", part, maxsplit=1)[0]
        compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", content)
        if len(compact) < MIN_THREE_PART_ITEM_CHARS:
            return False
    return True


def paragraph_blocks(lines: list[str]) -> list[tuple[int, str, int]]:
    blocks: list[tuple[int, str, int]] = []
    current: list[str] = []
    start_line = 1
    section_id = 0
    fence_marker: str | None = None

    def flush_current() -> None:
        nonlocal current
        if current:
            blocks.append((start_line, "\n".join(current), section_id))
            current = []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            flush_current()
            section_id += 1
            continue
        if fence_marker is not None:
            continue
        if not stripped:
            flush_current()
            continue
        if stripped.startswith(("#", "|")):
            flush_current()
            section_id += 1
            continue
        if (
            DECIMAL_OUTLINE_HEADING_PATTERN.match(stripped)
            and len(re.sub(r"\s+", "", stripped)) <= 45
            and not stripped.endswith(("。", "！", "？", "；", ";"))
        ):
            flush_current()
            section_id += 1
            continue
        if re.match(r"^\s*(?:[-*]|\d+[.)、])\s+", stripped):
            flush_current()
            continue
        heading_body = plain_section_heading_body(stripped)
        if heading_body is not None:
            flush_current()
            section_id += 1
            if not heading_body:
                continue
            stripped = heading_body
        elif STATUTORY_ARTICLE_LINE_PATTERN.match(stripped):
            # 法条分条分段但保持同节，避免同章内同等义务实质重复被抬高阈值漏检。
            flush_current()
        elif re.match(r"^(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十0-9]+[）)])", stripped):
            # 编号正文分段但不换节，仍可比对相邻或隔段的实质重复。
            flush_current()
        if not current:
            start_line = idx
        current.append(stripped)
        if stripped.endswith(("。", "！", "？")):
            flush_current()
    flush_current()
    return blocks


def _normalized_tier_thresholds(text: str) -> set[str]:
    """统一中/阿数字后再提取分级阈值，避免“十人以上”与“10人以上”漏过复核。"""

    out: set[str] = set()
    for num_str, unit in TIER_THRESHOLD_RE.findall(text):
        if re.fullmatch(r"\d+(?:\.\d+)?", num_str):
            norm = str(float(num_str)).rstrip("0").rstrip(".") if "." in num_str else str(int(num_str))
        else:
            parsed = chinese_numeral_to_int(num_str)
            norm = str(parsed) if parsed is not None else num_str
        out.add(f"{norm}{unit}")
    return out


STATUTORY_LIABILITY_RE = re.compile(
    r"违反本|有下列情形|由[\u4e00-\u9fff]{2,18}(?:主管部门|部门|机关|人民政府)|"
    r"责令(?:限期)?改正|责令重新开展|继续开展|认定[^。\n]{0,12}无效|予以纠正|另行确定|撤销合同|按照下列情况处理|"
    r"处[\u4e00-\u9fff\d]+(?:以上|以下)?罚款|依法给予处分|依法追究|构成犯罪的|予以警告|没收违法所得|吊销"
)
STATUTORY_SUBITEM_PREFIX_RE = re.compile(r"^（[一二三四五六七八九十]+）")
STATUTORY_AUTHORITY_CLAUSE_RE = re.compile(
    r"应当报[\u4e00-\u9fff]{2,16}批准|负责统筹协调|依据职责开展|监督管理工作|不得自行开展|由[\u4e00-\u9fff]{2,12}负责"
)


def is_distinct_statutory_boilerplate(prev_text: str, text: str, ratio: float) -> bool:
    """豁免实质内容不同的法定列举、法律责任/分权审批对称条文与分级标准（阈值数字不同）的模板相似。"""

    prev_s = prev_text.lstrip()
    curr_s = text.lstrip()
    prev_m = STATUTORY_ARTICLE_LINE_PATTERN.match(prev_s)
    curr_m = STATUTORY_ARTICLE_LINE_PATTERN.match(curr_s)
    prev_body = STATUTORY_ARTICLE_LINE_PATTERN.sub("", prev_s).strip()
    curr_body = STATUTORY_ARTICLE_LINE_PATTERN.sub("", curr_s).strip()
    if prev_m and curr_m and prev_m.group(0).strip() != curr_m.group(0).strip() and prev_body != curr_body:
        if STATUTORY_LIABILITY_RE.search(prev_body) and STATUTORY_LIABILITY_RE.search(curr_body) and ratio < 0.88:
            return True
        lead_a = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", prev_body)[:18]
        lead_b = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", curr_body)[:18]
        if lead_a and lead_b and ratio < 0.78:
            if SequenceMatcher(None, lead_a, lead_b).ratio() < 0.55:
                return True
    # 同一法条内不同编号的对称处理项（如财政部令第94号第31/32条的（二）尚未签订 vs（三）已经签订）
    prev_sub = STATUTORY_SUBITEM_PREFIX_RE.match(prev_s)
    curr_sub = STATUTORY_SUBITEM_PREFIX_RE.match(curr_s)
    if (
        prev_sub
        and curr_sub
        and prev_sub.group(0) != curr_sub.group(0)
        and prev_s != curr_s
        and ratio < 0.85
        and STATUTORY_LIABILITY_RE.search(prev_s)
        and STATUTORY_LIABILITY_RE.search(curr_s)
    ):
        return True
    # 同一规章内无“第X条”前缀的多款对称分权/审批条文（如“修复馆藏…”vs“复制、拓印馆藏…”，“国家网信部门…”vs“地方网信部门…”）
    if (
        prev_body != curr_body
        and ratio < 0.88
        and STATUTORY_AUTHORITY_CLAUSE_RE.search(prev_body)
        and STATUTORY_AUTHORITY_CLAUSE_RE.search(curr_body)
    ):
        head_a = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", prev_body)[:8]
        head_b = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", curr_body)[:8]
        if head_a and head_b and (head_a[:4] != head_b[:4] or SequenceMatcher(None, head_a, head_b).ratio() < 0.65):
            return True
    # 典型问题/案例公开通报中并列列举不同自然人或不同单位的同类违规段落（开篇主体不同但定性处理句式相近）
    case_head_re = re.compile(r"^([^\n。！？；;]{3,36}?)(?:违规|违法|违纪|涉嫌|政绩观)")
    case_tail_re = re.compile(r"(?:违规|违法|违纪|被开除|移送检察机关|立案查处|行政处罚|等问题。)")
    if (
        prev_body != curr_body
        and ratio < 0.85
        and case_tail_re.search(prev_body)
        and case_tail_re.search(curr_body)
    ):
        ma = case_head_re.match(prev_body)
        mb = case_head_re.match(curr_body)
        if ma and mb:
            subj_a = re.sub(r"[^\u4e00-\u9fff]", "", ma.group(1))
            subj_b = re.sub(r"[^\u4e00-\u9fff]", "", mb.group(1))
            if subj_a and subj_b and SequenceMatcher(None, subj_a, subj_b).ratio() < 0.40:
                return True
    prev_tiers = _normalized_tier_thresholds(prev_text)
    curr_tiers = _normalized_tier_thresholds(text)
    return bool(prev_tiers and curr_tiers and prev_tiers != curr_tiers)


def content_tokens(text: str) -> set[str]:
    compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
    if len(compact) < MIN_TOKEN_SOURCE_CHARS:
        return set()
    tokens = {
        compact[index : index + size]
        for size in DUPLICATE_NGRAM_SIZES
        for index in range(len(compact) - size + 1)
    }
    return {token for token in tokens if token not in DUPLICATE_GENERIC_TOKENS}


def duplicate_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """比对同节重复与高相似跨节复述（如总述预演）；整篇两两比较有上限，超长稿用滑窗保持有界。"""

    prepared: list[tuple[int, str, int, set[str]]] = []
    for line_no, text, section in paragraph_blocks(lines):
        if len(text) < MIN_DUPLICATE_PARAGRAPH_CHARS:
            continue
        stripped_p = text.strip()
        is_short_title = (
            line_no == 1
            and len(stripped_p) <= 64
            and not re.search(r"[，,。！？；;]", stripped_p)
        )
        is_short_att = (
            stripped_p.startswith(("附件：", "附件:"))
            and len(stripped_p) <= 60
            and not re.search(r"[，,。！？；;]", stripped_p)
        )
        if is_short_title or is_short_att:
            continue
        if (stripped_p.startswith("“") and stripped_p.endswith("”")) or (
            stripped_p.startswith('"') and stripped_p.endswith('"')
        ):
            continue
        tokens = content_tokens(text)
        if tokens:
            prepared.append((line_no, text, section, tokens))
    if len(prepared) <= DUPLICATE_FULL_PAIRWISE_LIMIT:
        pairs = (
            (first, second)
            for first in range(len(prepared))
            for second in range(first + 1, len(prepared))
        )
    else:
        pairs = (
            (first, second)
            for second in range(len(prepared))
            for first in range(max(0, second - DUPLICATE_COMPARE_WINDOW), second)
        )
    same_section_best: dict[int, tuple[float, int, set[str]]] = {}
    cross_section_best: dict[int, tuple[float, int, set[str]]] = {}
    for first, second in pairs:
        prev_line, prev_text, prev_section, prev_tokens = prepared[first]
        line_no, text, section, tokens = prepared[second]
        shared = prev_tokens & tokens
        ratio = len(shared) / len(prev_tokens | tokens)
        if is_distinct_statutory_boilerplate(prev_text, text, ratio):
            continue
        if section == prev_section:
            if len(shared) < MIN_DUPLICATE_SHARED_TOKENS:
                continue
            if ratio < MIN_DUPLICATE_TOKEN_RATIO:
                continue
            current = same_section_best.get(second)
            if current is None or ratio > current[0]:
                same_section_best[second] = (ratio, first, shared)
        else:
            if len(shared) < MIN_CROSS_SECTION_SHARED_TOKENS:
                continue
            if ratio < MIN_CROSS_SECTION_TOKEN_RATIO:
                continue
            current = cross_section_best.get(second)
            if current is None or ratio > current[0]:
                cross_section_best[second] = (ratio, first, shared)
    findings: list[Finding] = []
    for second, (_ratio, first, shared) in sorted(same_section_best.items()):
        prev_line = prepared[first][0]
        line_no = prepared[second][0]
        gap = second - first - 1
        distance = "相邻段" if gap == 0 else f"中间隔 {gap} 段"
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="medium",
                label="adjacent-duplicate-matter",
                match=";".join(sorted(shared)[:DUPLICATE_MATCH_PREVIEW_TOKENS]),
                excerpt=f"与前面约第 {prev_line} 行（{distance}）事项重叠较高；检查是否为同一组事实多处回说。",
            )
        )
    for second, (_ratio, first, shared) in sorted(cross_section_best.items()):
        if second in same_section_best:
            continue
        prev_line = prepared[first][0]
        line_no = prepared[second][0]
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="cross-section-duplicate-matter",
                match=";".join(sorted(shared)[:DUPLICATE_MATCH_PREVIEW_TOKENS]),
                excerpt=f"与前节约第 {prev_line} 行文字重叠较高（疑似总述预演或跨章照搬复述）；若非必要承接摘要，建议合在一处写清。",
            )
        )
    return findings


def is_plain_section_heading(text: str) -> bool:
    """识别不带 Markdown 标记的中文章节标题。"""

    compact = re.sub(r"\s+", "", text)
    return bool(PLAIN_SECTION_HEADING_PATTERN.fullmatch(compact))


def plain_section_heading_body(text: str) -> str | None:
    """返回独立短标题后的空串或一级接排标题后的正文；普通列举返回 None。"""

    if is_plain_section_heading(text):
        return ""
    # 括号编号接排通常也是事项列举，不仅凭编号切断同节比对。
    prefix = re.match(r"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十0-9]+[章节])", text)
    if prefix is None:
        return None
    parts = re.split(r"[。：:]", text, maxsplit=1)
    if len(parts) == 2 and parts[1].strip() and is_plain_section_heading(parts[0]):
        # 独立短标题可以有并列词；接排时含列举、分句标点的首句仍按正文保守处理。
        if re.search(r"[，,、]", parts[0][prefix.end():]):
            return None
        return parts[1].strip()
    return None


def explanatory_tail_cluster_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """定位相邻事项段反复以“为……提供……”解释作用的结构。"""

    findings: list[Finding] = []
    window: list[tuple[int, re.Match[str] | None]] = []
    current_section: int | None = None

    for line_no, text, section_id in paragraph_blocks(lines):
        if current_section != section_id:
            current_section = section_id
            window = []

        compact = re.sub(r"\s+", "", text)
        if is_plain_section_heading(compact):
            window = []
            continue
        if len(compact) < MIN_EXPLANATORY_TAIL_PARAGRAPH_CHARS:
            continue

        window.append((line_no, EXPLANATORY_TAIL_PATTERN.search(compact)))
        if len(window) > EXPLANATORY_TAIL_WINDOW_PARAGRAPHS:
            window.pop(0)

        matches = [(item_line, match) for item_line, match in window if match is not None]
        if len(matches) < EXPLANATORY_TAIL_MIN_MATCHES:
            continue

        match_lines = [str(item_line) for item_line, _ in matches]
        last_line, last_match = matches[-1]
        if last_match is None:
            continue
        findings.append(
            Finding(
                path=path_label,
                line=last_line,
                severity="low",
                label="explanatory-tail-cluster",
                match=last_match.group(0),
                excerpt=(
                    f"最近 {len(window)} 个实质段中有 {len(matches)} 个使用同类解释性句尾"
                    f"（约第 { '、'.join(match_lines) } 行）；检查是否反复补充意义或用途，"
                    "各句确有独立事实作用时可保留。"
                ),
            )
        )
        # 一个成簇区间只提示一次；后续段落重新累计，避免相邻滑窗重复报警。
        window = []

    return findings


def duplicate_title_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """定位交付稿开头附近逐字重复的标题。"""
    title_ending = re.compile(
        r"(?:通知|通告|报告|请示|函|意见|决定|方案|说明|纪要|公告|公示|通报)(?:[（(][^）)\n]{1,20}[）)])?$"
    )
    nonempty = [
        (line_no, re.sub(r"\s+", "", line))
        for line_no, line in enumerate(lines[:TITLE_SCAN_LINES], start=1)
        if line.strip()
    ]
    for index in range(1, len(nonempty)):
        previous_line, previous = nonempty[index - 1]
        line_no, current = nonempty[index]
        if (
            current != previous
            or not MIN_TITLE_CHARS <= len(current) <= MAX_TITLE_CHARS
            or not title_ending.search(current)
        ):
            continue
        return [
            Finding(
                path=path_label,
                line=line_no,
                severity="high",
                label="duplicate-title",
                match=current,
                excerpt=f"与第 {previous_line} 行标题重复；成品正文只保留一次标题。",
            )
        ]
    return []


def protective_tail_context(text: str, start: int) -> bool:
    """判断匹配是否位于逗号或“但”之后的尾部附加句。

    尾部模式最多 12 字加标记，取匹配前 20 字窗口即可；窗口内的句末标点由
    字符类自然排除，不做前缀回扫。
    """

    window = text[max(0, start - PROTECTIVE_STATE_TAIL_WINDOW_CHARS):start]
    return bool(PROTECTIVE_STATE_TAIL_PATTERN.search(window))


def state_paragraph_blocks(lines: list[str]) -> list[tuple[int, str]]:
    """未决状态句的段落视图：空行分段，跳过代码围栏，保留列表项和标题行。"""

    blocks: list[tuple[int, str]] = []
    current: list[str] = []
    start = 1
    fence_marker: str | None = None

    def flush() -> None:
        nonlocal current
        if current:
            blocks.append((start, "\n".join(current)))
            current = []

    for index, line in enumerate(lines, start=1):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker or fence_marker is not None:
            flush()
            continue
        if not line.strip():
            flush()
            continue
        if not current:
            start = index
        current.append(line.strip())
    flush()
    return blocks


OVERUSED_SAFE_WORD_RULES: tuple[tuple[str, int, float], ...] = (
    ("逐项", 4, 3.5),
    ("环节", 4, 3.5),
    ("同步", 4, 3.5),
    ("到位", 4, 3.5),
    ("及时", 4, 3.5),
    ("进一步", 5, 6.0),
)
OVERUSED_SAFE_WORD_MIN_CHARS = 400
OVERUSED_SAFE_WORD_CLUSTER_MIN_COUNT = 7
OVERUSED_SAFE_WORD_CLUSTER_MIN_RATE = 8.0


def overused_safe_word_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """稳妥型高频模型词超频检测（仅 low，单次/常规使用零误报）。"""

    full_body = "\n".join(source.lines_to_scan)
    nonws_len = len(re.sub(r"\s+", "", full_body))
    if nonws_len < OVERUSED_SAFE_WORD_MIN_CHARS:
        return []
    findings: list[Finding] = []
    counts: dict[str, int] = {}
    first_lines: dict[str, int] = {}
    for word, min_cnt, min_rate in OVERUSED_SAFE_WORD_RULES:
        cnt = full_body.count(word)
        counts[word] = cnt
        if cnt == 0:
            continue
        for line_no, line in enumerate(source.lines_to_scan, start=1):
            if word in line:
                first_lines[word] = line_no
                break
        rate = cnt * 1000.0 / nonws_len
        if cnt >= min_cnt and rate >= min_rate:
            advice = (
                f"“{word}”全篇高频出现 {cnt} 次（{rate:.1f} 次/千字），建议改用具体业务动词或直接写明结果，避免稳妥型安全词连段刷屏。"
            )
            findings.append(
                Finding(
                    path=path_label,
                    line=first_lines.get(word, 1),
                    severity="low",
                    label="overused-safe-word",
                    match=f"{word}×{cnt}",
                    excerpt=advice,
                )
            )
    if not findings:
        total_cnt = sum(counts.values())
        cluster_rate = total_cnt * 1000.0 / nonws_len
        if total_cnt >= OVERUSED_SAFE_WORD_CLUSTER_MIN_COUNT and cluster_rate >= OVERUSED_SAFE_WORD_CLUSTER_MIN_RATE:
            top_items = sorted(((c, w) for w, c in counts.items() if c > 0), reverse=True)[:4]
            detail = "、".join(f"{w}×{c}" for c, w in top_items)
            first_line = min(first_lines.values()) if first_lines else 1
            findings.append(
                Finding(
                    path=path_label,
                    line=first_line,
                    severity="low",
                    label="overused-safe-word",
                    match=detail,
                    excerpt=(
                        f"稳妥型安全词集群偏密（合计 {total_cnt} 次，{cluster_rate:.1f} 次/千字：{detail}），"
                        "建议改用具体实动词或落定结果表述。"
                    ),
                )
            )
    return findings


def protective_state_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """未决或保护性状态句：单句不报，尾部附加或同段重复才提示 low。"""

    compiled = [
        (severity, label, re.compile(pattern), advice)
        for severity, label, pattern, advice in PROTECTIVE_STATE_PATTERNS
    ]
    findings: list[Finding] = []
    for block_start, block_text in state_paragraph_blocks(source.lines_to_scan):
        matches: list[tuple[int, CompiledPattern, re.Match[str]]] = []
        newline_positions = [
            position for position, character in enumerate(block_text) if character == "\n"
        ]
        for pattern in compiled:
            _severity, label, regex, _advice = pattern
            for match in regex.finditer(block_text):
                matches.append((match.start(), pattern, match))
        if not matches:
            continue
        matches.sort(key=lambda item: item[0])
        distinct_states = 0
        covered_end = -1
        for start, _pattern, match in matches:
            if start >= covered_end:
                distinct_states += 1
            covered_end = max(covered_end, match.end())
        repeated = distinct_states >= PROTECTIVE_STATE_MIN_PARAGRAPH_MATCHES
        for start, pattern, match in matches:
            if not repeated and not protective_tail_context(block_text, start):
                continue
            severity, label, _regex, advice = pattern
            if label == "protective-negative-inference" and CONDITIONAL_DUTY_TAIL_RE.match(
                block_text[start:]
            ):
                continue
            findings.append(
                Finding(
                    path=path_label,
                    line=block_start + bisect_right(newline_positions, start - 1),
                    severity=severity,
                    label=label,
                    match=match.group(0),
                    excerpt=f"{excerpt(block_text, match.start(), match.end())} | {advice}",
                )
            )
    return findings


def project_card_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """定位连续字段行形成的项目卡片式摘要。"""

    findings: list[Finding] = []
    card_pattern = re.compile(r"^\s*(?:[-*]\s*)?(?:项目名称|项目单位|建设单位|实施单位|采购单位|建设周期|实施周期|服务期限|建设内容|采购内容|服务内容|总投资|预算金额|经费预算|资金来源|项目地点)\s*[：:]")
    streak = 0
    streak_start = 1
    total = 0
    first_line = 1
    for line_no, line in enumerate(lines, start=1):
        if card_pattern.search(line):
            if streak == 0:
                streak_start = line_no
            streak += 1
            total += 1
            if total == 1:
                first_line = line_no
            if streak == PROJECT_CARD_CONSECUTIVE_FIELDS:
                findings.append(
                    Finding(
                        path=path_label,
                        line=streak_start,
                        severity="low",
                        label="project-card-summary",
                        match="card-fields",
                        excerpt="连续字段行使摘要或项目概况像项目卡片；必要时改为连续正式正文。",
                    )
                )
        elif line.strip():
            streak = 0
    if total >= PROJECT_CARD_TOTAL_FIELDS and not any(
        item.label == "project-card-summary" for item in findings
    ):
        findings.append(
            Finding(
                path=path_label,
                line=first_line,
                severity="low",
                label="project-card-summary",
                match="card-fields",
                excerpt="字段行较多，检查摘要或项目概况是否像项目卡片。",
            )
        )

    return findings


def necessity_listing_findings(path_label: str, text: str) -> list[Finding]:
    """定位必要性章节中缺少事实支撑的三段式罗列。"""

    match = re.search(
        r"(?:^|\n)\s*(?:[一二三四五六七八九十]+、)?[^。\n]{0,18}必要性[^。\n]*(?:\n|$)"
        r"[\s\S]{0,700}一是[\s\S]{0,220}二是[\s\S]{0,220}三是[\s\S]{0,220}",
        text,
    )
    if match and not supported_three_part_listing(match.group(0)):
        line = text[: match.start()].count("\n") + 1
        return [
            Finding(
                path=path_label,
                line=line,
                severity="medium",
                label="necessity-listing",
                match="一是/二是/三是",
                excerpt="必要性章节像论点罗列；必要时补足事实依据、工作影响和事项落点。",
            )
        ]
    return []


def structured_smell_findings(path_label: str, text: str, lines: list[str]) -> list[Finding]:
    """汇总彼此独立的结构异味检查。"""

    return (
        project_card_findings(path_label, lines)
        + necessity_listing_findings(path_label, text)
        + explanatory_tail_cluster_findings(path_label, lines)
    )


@dataclass(frozen=True)
class ScanSource:
    """一次扫描中保持不变的文本视图。"""

    lines: list[str]
    body_only_lines: list[str]
    lines_to_scan: list[str]
    text_to_scan: str
    quoted_spans: list[list[tuple[int, int]]]


@dataclass(frozen=True)
class CompiledPatternSets:
    """按使用阶段分组的已编译规则，避免用一个万能字典跨阶段传递。"""

    primary: list[CompiledPattern]
    delivery_absolute: list[CompiledPattern]
    delivery_fence: list[CompiledPattern]


def prepare_scan_source(text: str, delivery_mode: str) -> ScanSource:
    """建立正文、正文外区域和引文范围等稳定视图。"""

    lines = text.splitlines() or [text]
    body_only = body_lines(lines)
    lines_to_scan = lines if delivery_mode in {"draft-body", "review-only"} else body_only
    return ScanSource(
        lines=lines,
        body_only_lines=body_only,
        lines_to_scan=lines_to_scan,
        text_to_scan="\n".join(lines_to_scan),
        quoted_spans=quoted_spans_by_line(lines),
    )


def compile_patterns(patterns: Iterable[PatternSpec]) -> list[CompiledPattern]:
    """统一编译规则，保持规则原有顺序。"""

    return [
        (severity, label, re.compile(pattern), advice)
        for severity, label, pattern, advice in patterns
    ]


def prepare_pattern_sets(
    include_format: bool,
    delivery_mode: str,
    allow_markdown: bool = False,
) -> CompiledPatternSets:
    """按通用扫描、交付区扫描和代码围栏扫描准备规则。"""

    stage_patterns = DRAFT_BODY_PATTERNS if delivery_mode in {"draft-body", "gap-note-allowed"} else []
    format_patterns = FORMAT_PATTERNS if include_format else []
    if allow_markdown:
        format_patterns = [
            item
            for item in format_patterns
            if item[1] not in {"markdown-bold", "markdown-emphasis", "markdown-heading"}
        ]
        format_patterns = [
            (severity, label, r"^\s*[•●◆◇★✅☑]\s+", advice)
            if label == "western-bullet" else (severity, label, pattern, advice)
            for severity, label, pattern, advice in format_patterns
        ]
    primary_patterns = PATTERNS + format_patterns
    if delivery_mode in {"draft-body", "gap-note-allowed"}:
        primary_patterns += DELIVERY_PATTERNS
    primary_patterns += stage_patterns

    absolute_patterns = [
        item
        for item in PATTERNS
        if item[1] in {"thought-leak", "viewpoint-risk", "side-commentary"}
    ]
    absolute_patterns += [
        item
        for item in DELIVERY_PATTERNS
        if item[1] != "material-reading-narration" and item[1] not in DELIVERY_BODY_ONLY_LABELS
    ]
    fence_patterns = [
        item
        for item in PATTERNS
        if item[1] in {"thought-leak", "viewpoint-risk", "side-commentary"}
    ] + DELIVERY_PATTERNS + stage_patterns
    return CompiledPatternSets(
        primary=compile_patterns(primary_patterns),
        delivery_absolute=compile_patterns(absolute_patterns),
        delivery_fence=compile_patterns(fence_patterns),
    )


def finding_from_match(
    path_label: str,
    line_no: int,
    line: str,
    pattern: CompiledPattern,
    match: re.Match[str],
) -> Finding:
    """把一次正则命中转换为稳定的 Finding。"""

    severity, label, _regex, advice = pattern
    return Finding(
        path=path_label,
        line=line_no,
        severity=severity,
        label=label,
        match=match.group(0),
        excerpt=f"{excerpt(line, match.start(), match.end())} | {advice}",
    )


def unexpected_external_note_findings(
    path_label: str,
    source: ScanSource,
    delivery_mode: str,
) -> list[Finding]:
    """只交付正文时，定位正文后仍残留的说明区。"""

    if delivery_mode != "draft-body" or len(source.body_only_lines) >= len(source.lines):
        return []
    note_line = len(source.body_only_lines) + 1
    return [
        Finding(
            path=path_label,
            line=note_line,
            severity="high",
            label="unexpected-external-note",
            match=source.lines[note_line - 1].strip(),
            excerpt="只交付正文的模式不应附待确认、风险、自证或其他正文外说明。",
        )
    ]


def external_note_boundary_findings(
    path_label: str,
    source: ScanSource,
    delivery_mode: str,
    allow_markdown: bool = False,
) -> list[Finding]:
    """允许文后提示时，检查提示没有黏入正文结构。"""

    if delivery_mode != "gap-note-allowed" or len(source.body_only_lines) >= len(source.lines):
        return []
    note_index = len(source.body_only_lines)
    note_line = note_index + 1
    heading = source.lines[note_index].strip()
    findings: list[Finding] = []
    note_heading = external_note_heading(heading)
    if note_heading is not None and note_heading.group("number"):
        findings.append(
            Finding(
                path=path_label,
                line=note_line,
                severity="high",
                label="external-note-boundary",
                match=heading,
                excerpt="正文外提示不得沿用正文层级序号；完整结束正文后另起无编号提示标题。",
            )
        )
    if note_index > 0 and source.lines[note_index - 1].strip():
        findings.append(
            Finding(
                path=path_label,
                line=note_line,
                severity="high",
                label="external-note-boundary",
                match=heading,
                excerpt="正文与文后提示之间应保留空行，避免提示黏入正文末段。",
            )
        )
    prior_nonempty = next(
        (line.strip() for line in reversed(source.lines[:note_index]) if line.strip()),
        "",
    )
    if re.fullmatch(r"-{3,}", prior_nonempty) and not allow_markdown:
        findings.append(
            Finding(
                path=path_label,
                line=note_line,
                severity="high",
                label="external-note-boundary",
                match=prior_nonempty,
                excerpt="正文外提示使用独立标题和空行分区，不用 Markdown 横线包装。",
            )
        )
    return findings


def postscript_heading_format_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """提示区独立分离后仍提示标准标题的 Markdown 包装。"""
    note_index = len(source.body_only_lines)
    if note_index >= len(source.lines):
        return []
    heading = source.lines[note_index]
    findings: list[Finding] = []
    emphasis = re.search(r"(?P<mark>\*{1,3}|_{1,3})文后提示(?P=mark)", heading)
    markdown_heading = re.match(r"^\s*#{1,6}\s*", heading)
    for match, label in (
        (emphasis, "markdown-bold" if emphasis and len(emphasis.group("mark")) > 1 else "markdown-emphasis"),
        (markdown_heading, "markdown-heading"),
    ):
        if match:
            findings.append(
                Finding(
                    path=path_label,
                    line=note_index + 1,
                    severity="low",
                    label=label,
                    match=match.group(0),
                    excerpt="文后提示标题使用普通文本，去掉 Markdown 加粗、斜体或标题标记。",
                )
            )
    return findings


def fence_findings(
    path_label: str,
    line_no: int,
    line: str,
    patterns: list[CompiledPattern],
) -> list[Finding]:
    """在代码围栏内部按指定规则扫描；围栏本身由上层处理。"""

    findings: list[Finding] = []
    seen = SpanDeduper()
    for pattern in patterns:
        _severity, label, regex, _advice = pattern
        for match in regex.finditer(line):
            span = (match.start(), match.end())
            if seen.overlaps(label, span):
                continue
            findings.append(finding_from_match(path_label, line_no, line, pattern, match))
    return findings


STATUTORY_SCOPE_SENTENCE_PATTERN = re.compile(
    r"(?:本(?:办法|规定|制度|细则|规程|条例|合同|协议)(?:所称|适用|仅|不)|"
    r"不替代(?:国家|有关|现行|相关)[^。！？\n]{0,28}(?:监管|管理|安全|许可|法律|法规|标准|规定)|"
    r"(?:本笔|该笔|本次|上述)?(?:专项资金|专项经费|资金|经费|款项|补贴|补助|费用|本证明|证明|介绍信|委托书|授权书|授权委托书|本函|本批复|本凭证)[^。！？；;\n]{0,16}(?:仅|只)(?:用于|作为|限用于)|"
    r"(?:具体(?:时间|地点|日程|名单|安排|标准|金额|批次|报到|事项|方案|要求|流程|地址|方式)|"
    r"最终(?:补助|资助|录用|入选|结算|核定|中标|成交|发放)?(?:名单|金额|价格|标准|结果))[^。！？；;\n]{0,10}"
    r"(?:仍|还)?(?:需|须)?以[^。！？；;\n]{1,28}(?:另行通知|补充通知|正式通知|公告|公示|合同|协议|审定|核定|评审|实际签约|实际结算|财政|主管部门)[^。！？；;\n]{0,8}为准)"
)


def is_statutory_scope_clause(line: str, start: int, end: int) -> bool:
    """仅当命中片段所在的同一分句本身在陈述制度/合同适用或法定不替代规则时豁免。"""

    while start < end and line[start] in "，,；; \t":
        start += 1
    seps = ("。", "！", "？", "；", ";")
    sent_left = max(line.rfind(sep, 0, start) for sep in seps)
    sent_start = sent_left + 1 if sent_left != -1 else 0
    sent_ends = [pos for sep in seps if (pos := line.find(sep, end)) != -1]
    sent_end = min(sent_ends) if sent_ends else len(line)
    clause = line[sent_start:sent_end]
    return bool(STATUTORY_SCOPE_SENTENCE_PATTERN.search(clause))


CROSS_LINE_SUGGESTION_HEADING_PATTERN = re.compile(
    r"(?:^|\n)[ \t]*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)?[^。\n]{0,14}(?:建议|拟采取|下步建议|工作建议)[：:]?\s*\n[ \t]*(?:一是|1\.|（一）)拟"
)
SPEAKER_ATTRIBUTION_SUGGESTION_PATTERN = re.compile(
    r"(?:与会(?:人员|代表|专家)|代表|委员|专家|群众|企业|受访(?:者|单位|企业))建议"
)


def cross_line_stacked_hedging_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """检查建议类小标题或总领行与下一行分项叠用“拟”的情况（排除会议发言归属行）。"""

    findings: list[Finding] = []
    text = source.text_to_scan
    for match in CROSS_LINE_SUGGESTION_HEADING_PATTERN.finditer(text):
        lead_line = match.group(0).strip().splitlines()[0]
        if SPEAKER_ATTRIBUTION_SUGGESTION_PATTERN.search(lead_line):
            continue
        line_no = text[: match.start()].count("\n") + (2 if match.group(0).startswith("\n") else 1)
        snippet = re.sub(r"\s+", " ", match.group(0).strip())
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="stacked-hedging-prefix",
                match=snippet,
                excerpt="小标题或总领句已交代建议性质，下一行分项无需再次叠用“拟”；保留一处即可。",
            )
        )
    return findings


def decimal_outline_chapters(lines: list[str]) -> set[str]:
    """返回确有“N.1 / N.2”短小标题支撑的十进制顶层章号集合（排除带句号的金额正文）。"""

    chapters: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if len(stripped) > 40 or re.search(r"[。！？；;]", stripped):
            continue
        match = DECIMAL_SUBHEADING_CHAPTER_RE.match(stripped)
        if match:
            chapters.add(match.group(1))
    return chapters


def is_decimal_outline_chapter_heading(
    line: str,
    decimal_chapters: set[str],
) -> bool:
    if not decimal_chapters:
        return False
    match = DECIMAL_CHAPTER_HEADING_RE.match(line)
    return bool(match and match.group(1) in decimal_chapters)


def is_exempt_cn_number_space(line: str, start: int, end: int) -> bool:
    """豁免行首十进制/数字标题、图表题、表格对齐行、备案号及网页日期时间中的常规分隔空格。"""

    stripped = line.strip()
    # Markdown pipe-table row or multi-column space-aligned table row (non-prose)
    if "|" in stripped and stripped.count("|") >= 2:
        return True
    if not stripped.endswith(("。", "！", "？")) and len(re.findall(r"(?:[ \t\u00a0]{2,}|\t)", stripped)) >= 2:
        return True
    if len(stripped) <= 40 and not re.search(r"[。！？；;]", stripped):
        lead = CN_NUMBER_LEADING_HEADING_RE.match(line)
        if lead and lead.start() <= start and end <= lead.end():
            return True
    if not stripped.endswith(("。", "！", "？")):
        cap = CN_NUMBER_CAPTION_RE.match(line)
        if cap and cap.start() <= start and end <= cap.end():
            return True
    if CN_NUMBER_DATELINE_RE.match(line) or (
        not re.search(r"[。！？]", stripped) and CN_NUMBER_META_LINE_RE.match(line)
    ):
        return True
    local = line[max(0, start - 6) : min(len(line), end + 6)]
    if re.search(r"(?:ICP备|公网安备)[ \t\u00a0]+\d", local):
        return True
    if re.search(r"\d{1,2}日[ \t\u00a0]+\d{1,2}:\d{2}", local):
        return True
    # 新闻电头（如“本报讯 2019年…”“新华社北京7月15日电 2026年…”）后的常规分隔空格；必须命中显式通讯社/报刊电头前缀，绝不豁免“收到来电 3次”
    wire = re.match(
        r"^[ \t\u00a0]*(?:本报|本网|本刊|新华社|中新社|人民网|央视网|[\u4e00-\u9fff]{1,6}(?:日报|晚报|晨报|时报|电视台|广播电台))"
        r"[^\n，,。！？；;：:]{0,14}(?:讯|电)[ \t\u00a0]+\d",
        line,
    )
    if wire and start >= wire.start() and end <= wire.end():
        return True
    # 无句末标点的两段式中文新闻主标题（如“水源地整治总体过半 5省份完成率低于50%”）：仅限单处分隔空格、非指令正文句且不含并列计数“及/和/并/与”
    if (
        len(stripped) <= 36
        and not re.search(r"[，,。！？；;：:]", stripped)
        and len(re.findall(r"[ \t\u00a0]+", stripped)) == 1
        and not re.match(r"^(?:请|应|须|需|拟|现|已|各|经|据|按|收|报|发|将|把|对|为)", stripped)
        and not re.search(r"(?<!\d)\d{1,8}[\u4e00-\u9fff]{1,3}[及和并与]", stripped)
        and re.match(r"^[\u4e00-\u9fff“”《》]{4,}[ \t\u00a0]+\d+[\u4e00-\u9fff0-9.%％]{2,}$", stripped)
    ):
        return True
    return False


def plain_line_findings(
    path_label: str,
    source: ScanSource,
    line_index: int,
    line: str,
    patterns: list[CompiledPattern],
    delivery_mode: str,
    attachment_boundary: dict[int, int] | None = None,
    decimal_chapters: set[str] | None = None,
) -> list[Finding]:
    """扫描普通正文行，并处理引用、附件编号和检查依据例外。"""

    findings: list[Finding] = []
    seen = SpanDeduper()
    inline_spans = inline_code_spans(line)
    inline_starts = span_starts(inline_spans)
    quoted_spans = source.quoted_spans[line_index]
    quoted_starts = span_starts(quoted_spans)
    for pattern in patterns:
        _severity, label, regex, _advice = pattern
        for match in regex.finditer(line):
            if inside_sorted_spans(inline_spans, inline_starts, match.start(), match.end()):
                continue
            if delivery_mode == "review-only" and inside_sorted_spans(
                quoted_spans, quoted_starts, match.start(), match.end()
            ):
                continue
            if label == "delivery-explanation" and explicitly_attributed_quote(
                source, line_index, match.start(), match.end(), quoted_spans, quoted_starts
            ):
                continue
            if label == "reading-process-narration" and inside_sorted_spans(
                quoted_spans, quoted_starts, match.start(), match.end()
            ):
                continue
            if label == "unfinished-reason-placeholder" and explicitly_attributed_quote(
                source, line_index, match.start(), match.end(), quoted_spans, quoted_starts
            ):
                continue
            if label == "thought-leak" and "AI" in match.group(0):
                pre_ctx = line[max(0, match.start() - 16) : match.start()]
                if re.search(r"(?:严禁|禁止|不得|杜绝|防范|规范|治理|审核|核实|识别|治理|监管|报送)", pre_ctx):
                    continue
            if label == "reversed-doc-citation":
                m_txt_cit = match.group(0)
                if "）" in m_txt_cit or ")" in m_txt_cit:
                    if match.start() >= 2 and line[match.start() - 2 : match.start()] in ("》（", "》("):
                        continue
            if label in {"multiple-decrease", "confusable-official-typo"} and inside_sorted_spans(
                quoted_spans, quoted_starts, match.start(), match.end()
            ):
                pre_ctx_md = line[max(0, match.start() - 18) : match.start()]
                post_ctx_md = line[match.end() : min(len(line), match.end() + 14)]
                if re.search(r"(?:忌|禁用|不能|不宜|不得|误用|错用|误写(?:为|成)?|避免|批评|不要写|不应写|不要用|不应使用|切忌|禁止写|而非|而不是|不是)", pre_ctx_md):
                    continue
                if re.search(r"^[”’\"']?\s*(?:应?改为|修正为|更正为|系误写|属误写|为错别字|系错别字|有误|不对|错误)", post_ctx_md):
                    continue
            if label in {"markdown-bold", "markdown-emphasis"} and match.group(0).startswith("*"):
                # 豁免“张*、李*”“张*明同志、李*华同志”“江城**公司、临江**集团”及同行多处脱敏手机号/身份证/住址（如 138****2198、110101********7758）跨分隔符误连
                m_txt = match.group(0)
                inner = m_txt.strip("*")
                # 1. Pre-check numeric/address redaction masks (e.g. 138****2198, 110101********7758, 翠竹花园****)
                _redaction_star_re = re.compile(
                    r"(?:\d{2,6}\*{2,12}[\dXx]{2,4}|[\u4e00-\u9fff0-9]\*{3,12}(?=[、，,。；;：:\s\t）)\]|]|$))"
                )
                redaction_spans = [rm.span() for rm in _redaction_star_re.finditer(line)]
                if redaction_spans:
                    m_open = match.start()
                    m_close = match.end() - 1
                    open_in_mask = any(rs <= m_open < re_ for rs, re_ in redaction_spans)
                    close_in_mask = any(rs <= m_close < re_ for rs, re_ in redaction_spans)
                    if open_in_mask or close_in_mask:
                        continue
                prev_is_cn = match.start() > 0 and "\u4e00" <= line[match.start() - 1] <= "\u9fff"
                next_tail = line[match.end() :]
                next_ch = next_tail[0] if next_tail else ""
                next_is_cn_or_sep = (not next_ch) or ("\u4e00" <= next_ch <= "\u9fff") or (next_ch in "、，,。；;：: \t等及与和）)]】")
                _org_tail_re = re.compile(
                    r"^(?:公司|集团|有限|企业|银行|医院|学校|中学|小学|大学|学院|社区|街道|单位|中心|分局|支队|大队|处|室|科|所|站|厂|矿|场|店|行|社|局|委|厅|部)"
                )
                if prev_is_cn and next_is_cn_or_sep and inner:
                    if inner[0] in "、，,。；;：: \t）)]】":
                        continue
                    _conj_fixed_2 = {
                        "和解", "和谐", "和平", "合同", "合计", "合并", "合作", "合理", "合规", "合法", "合格", "合适",
                        "同事", "同行", "同意", "同步", "同时", "同等", "同级", "同类", "同学", "同志", "及时", "及其", "与会", "或者",
                    }
                    if inner not in _conj_fixed_2 and re.fullmatch(
                        r"[与和及或同跟](?:欧阳|司马|诸葛|上官|皇甫|端木|慕容|公孙|夏侯|东方|尉迟|长孙|司徒|司空|令狐|宇文|南宫|闻人|百里|呼延|[\u4e00-\u9fff])",
                        inner,
                    ):
                        continue
                    if re.search(r"[、，,和与及]", inner) and len(inner) <= 18:
                        parts_m = re.split(r"[、，,和与及]", inner, maxsplit=1)
                        if len(parts_m) == 2 and parts_m[0] and parts_m[1]:
                            if m_txt.startswith("**"):
                                if (
                                    len(parts_m[0]) <= 4
                                    and len(parts_m[1]) <= 4
                                    and (
                                        next_tail.startswith(parts_m[0])
                                        or (bool(_org_tail_re.match(parts_m[0])) and bool(_org_tail_re.match(next_tail)))
                                    )
                                ):
                                    continue
                            else:
                                if (
                                    len(parts_m[0]) <= 4
                                    and len(parts_m[1]) <= 3
                                    and re.fullmatch(r"[\u4e00-\u9fff]+", parts_m[0])
                                    and re.fullmatch(r"[\u4e00-\u9fff]+", parts_m[1])
                                ):
                                    continue
            if label == "unfinished-placeholder" and match.group(0) == "XX":
                # 豁免突发事件应急预案中的法定模板占位（如“应对XX事件应急工作领导小组”）
                head_sample = "\n".join(source.lines[:20])
                local_ctx = line[max(0, match.start() - 6) : match.end() + 8]
                if "应急预案" in head_sample and re.search(r"(?:应对|处置)XX事件|XX突发事件", local_ctx):
                    continue
            if label == "inflated-elevation-tail":
                # 豁免人民代表大会年度《政府工作报告》法定报告语体
                head_15 = "\n".join(source.lines[:15])
                if "政府工作报告" in head_15 and "各位代表" in head_15:
                    continue
            if label == "unfinished-entity-placeholder":
                context = "\n".join(source.lines[max(0, line_index - 1):line_index + 1])
                if inside_sorted_spans(quoted_spans, quoted_starts, match.start(), match.end()):
                    continue
                if re.search(r"脱敏|匿名|化名|隐去|模板|保留占位", context):
                    continue
            if label == "western-bullet" and (
                is_attachment_number_item(source.lines, line_index, line, attachment_boundary)
                or is_decimal_outline_chapter_heading(line, decimal_chapters or set())
            ):
                continue
            if label == "cn-number-space" and is_exempt_cn_number_space(
                line, match.start(), match.end()
            ):
                continue
            if label == "negative-boundary-tail" and (
                is_statutory_scope_clause(line, match.start(), match.end())
                or bool(
                    re.match(
                        r"^[，,；;]*不代表[^。！？；;\n]{0,10}(?:利益|人民|群众|立场|方向)",
                        match.group(0),
                    )
                )
                or bool(
                    re.search(
                        r"不意味着[^。！？；;\n]{1,32}[，,]\s*而是",
                        match.group(0),
                    )
                )
                or bool(
                    re.search(
                        r"(?:并|仍|尚|暂)?不构成[^。！？；;\n]{0,12}(?:犯罪|违法|违纪|侵权|违约|事故|隐患|正当防卫|立项条件|法定)",
                        match.group(0),
                    )
                )
            ):
                continue
            span = (match.start(), match.end())
            if seen.overlaps(label, span):
                continue
            findings.append(finding_from_match(path_label, line_index + 1, line, pattern, match))
    return findings


def format_marker_findings(
    path_label: str,
    lines: list[str],
    line_index: int,
    line: str,
    allow_markdown: bool = False,
    frontmatter_lines: set[int] | None = None,
) -> list[Finding]:
    """定位代码围栏和 Markdown 横线；不处理围栏内部正文。"""

    if allow_markdown:
        return []
    line_no = line_index + 1
    stripped = line.strip()
    if fence_marker_length(line):
        return [
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="markdown-code-fence",
                match=stripped[:CODE_FENCE_MATCH_PREVIEW_CHARS],
                excerpt="正式公文正文不要用 Markdown 代码块包裹；交付正文应直接呈现。",
            )
        ]
    if re.fullmatch(r"\s*-{3,}\s*", line) and not (
        line_index in frontmatter_lines
        if frontmatter_lines is not None
        else is_frontmatter_delimiter(lines, line_index, line)
    ):
        return [
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="markdown-horizontal-rule",
                match=stripped,
                excerpt="正式公文正文和改稿说明之间不要用 Markdown 横线 `---` 分隔；需要说明时用简短正文外提示。",
            )
        ]
    return []


def primary_line_findings(
    path_label: str,
    source: ScanSource,
    pattern_sets: CompiledPatternSets,
    include_format: bool,
    delivery_mode: str,
    allow_markdown: bool = False,
    attachment_boundary: dict[int, int] | None = None,
    decimal_chapters: set[str] | None = None,
) -> list[Finding]:
    """完成正文逐行扫描；不承担正文外复核和全文统计。"""

    findings: list[Finding] = []
    inline_patterns = pattern_sets.delivery_absolute + [
        pattern for pattern in pattern_sets.primary if pattern[1] in DELIVERY_BODY_ONLY_LABELS
    ]
    frontmatter_lines = frontmatter_delimiter_indices(source.lines_to_scan) if include_format else None
    fence_marker: str | None = None
    for line_index, line in enumerate(source.lines_to_scan):
        line_no = line_index + 1
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            if include_format:
                findings.extend(
                    format_marker_findings(
                        path_label,
                        source.lines_to_scan,
                        line_index,
                        line,
                        allow_markdown=allow_markdown,
                        frontmatter_lines=frontmatter_lines,
                    )
                )
            continue
        if include_format:
            findings.extend(
                format_marker_findings(
                    path_label,
                    source.lines_to_scan,
                    line_index,
                    line,
                    allow_markdown=allow_markdown,
                    frontmatter_lines=frontmatter_lines,
                )
            )
        if fence_marker is not None:
            patterns = pattern_sets.primary if include_format else []
            if not include_format and delivery_mode in {"draft-body", "gap-note-allowed"}:
                patterns = pattern_sets.delivery_fence
            findings.extend(fence_findings(path_label, line_no, line, patterns))
            continue
        findings.extend(
            plain_line_findings(
                path_label,
                source,
                line_index,
                line,
                pattern_sets.primary,
                delivery_mode,
                attachment_boundary,
                decimal_chapters=decimal_chapters,
            )
        )
        if delivery_mode in {"draft-body", "gap-note-allowed"} and line_index < len(source.body_only_lines):
            # 行内代码保留普通技术内容豁免；已知身份、推理和制作残留仍给出复核线索。
            for left, right in inline_code_spans(line):
                findings.extend(
                    fence_findings(path_label, line_no, line[left + 1 : right - 1], inline_patterns)
                )
    return findings


def delivery_section_findings(
    path_label: str,
    source: ScanSource,
    patterns: list[CompiledPattern],
    delivery_mode: str,
) -> list[Finding]:
    """复核模式和允许缺项模式下，单独扫描正文外区域。"""

    if delivery_mode not in {"review-only", "gap-note-allowed"}:
        return []

    findings: list[Finding] = []
    start_index = 0 if delivery_mode == "review-only" else len(source.body_only_lines)
    fence_marker: str | None = None
    for zero_index, line in enumerate(source.lines[start_index:], start=start_index):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            continue
        if fence_marker is not None and delivery_mode == "review-only":
            continue
        inline_spans = inline_code_spans(line)
        inline_starts = span_starts(inline_spans)
        quoted_spans = source.quoted_spans[zero_index]
        quoted_starts = span_starts(quoted_spans)
        for pattern in patterns:
            _severity, label, regex, _advice = pattern
            if delivery_mode == "gap-note-allowed" and label == "constraint-self-certification":
                continue
            for match in regex.finditer(line):
                if inside_sorted_spans(inline_spans, inline_starts, match.start(), match.end()):
                    continue
                if inside_sorted_spans(quoted_spans, quoted_starts, match.start(), match.end()):
                    continue
                findings.append(
                    finding_from_match(path_label, zero_index + 1, line, pattern, match)
                )
    return findings


def frequent_list_marker_findings(
    path_label: str,
    lines: list[str],
    allow_markdown: bool = False,
    attachment_boundary: dict[int, int] | None = None,
    decimal_chapters: set[str] | None = None,
) -> list[Finding]:
    """按全文数量定位过密的西式项目符号。"""

    if decimal_chapters is None:
        decimal_chapters = decimal_outline_chapters(lines)
    pattern = r"^\s*[•●◆◇★✅☑]\s+" if allow_markdown else r"^\s*(?:[-*+•●◆◇★✅☑]|[0-9]+[.)])\s+"
    western_list_count = sum(
        1
        for line_index, line in enumerate(lines)
        if re.match(pattern, line)
        and not is_attachment_number_item(lines, line_index, line, attachment_boundary)
        and not is_decimal_outline_chapter_heading(line, decimal_chapters)
    )
    if western_list_count < FREQUENT_LIST_MARKER_COUNT:
        return []
    return [
        Finding(
            path=path_label,
            line=1,
            severity="low",
            label="frequent-list-markers",
            match=str(western_list_count),
            excerpt="正文中西式项目符号或 1. 2. 编号较多；确认是否可改为中文条款或自然段。",
        )
    ]


ECO_NON_ENV_PATTERN = re.compile(
    r"(?<!政治)生态(?!环境|保护|文明|修复|治理|安全|系统|产品|补偿|红线|监测|环保|警务|林业|农业|湿地|流域|廊道|屏障|效益|功能|空间|评估|区|旅游|优势|绿色|宜居|涵养|岸线|流量|补水|搬迁|移民|退耕|护林|防沙|净水|治水|林|草|河|湖|海|湾|山|岛)"
)


def official_idiom_overuse_findings(
    path_label: str,
    source: ScanSource,
    delivery_mode: str,
) -> list[Finding]:
    """常规公文惯用语聚合：同词全文 ≥3 次或单段集中堆砌不同惯用语 ≥3 次才提示 low。"""

    compiled = [(term, re.compile(re.escape(term))) for term in OFFICIAL_IDIOM_TERMS]
    counts = {term: 0 for term in OFFICIAL_IDIOM_TERMS}
    first: dict[str, tuple[int, str]] = {}
    para_findings: list[tuple[int, str, list[str]]] = []
    para_hits: list[tuple[int, int, str, str]] = []
    fence_marker: str | None = None

    def flush_para() -> None:
        if len(para_hits) >= OFFICIAL_IDIOM_PARAGRAPH_THRESHOLD:
            para_hits.sort(key=lambda item: (item[0], item[1]))
            terms_used: list[str] = []
            for _ln, _pos, trm, _ex in para_hits:
                if trm not in terms_used:
                    terms_used.append(trm)
            para_findings.append((para_hits[0][0], para_hits[0][3], terms_used))
        para_hits.clear()

    nonempty_count = sum(1 for ln in source.lines_to_scan if ln.strip())
    blank_count = sum(1 for ln in source.lines_to_scan if not ln.strip())
    single_newline_paras = path_label.lower().endswith(".docx") and nonempty_count >= 4 and blank_count == 0

    for line_index, line in enumerate(source.lines_to_scan):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            flush_para()
            continue
        if fence_marker is not None:
            continue
        if not line.strip():
            flush_para()
            continue
        if single_newline_paras:
            flush_para()
        inline_spans = inline_code_spans(line)
        inline_starts = span_starts(inline_spans)
        quoted_spans = source.quoted_spans[line_index]
        quoted_starts = span_starts(quoted_spans)
        for term, regex in compiled:
            for match in regex.finditer(line):
                if inside_sorted_spans(inline_spans, inline_starts, match.start(), match.end()):
                    continue
                if delivery_mode == "review-only" and inside_sorted_spans(
                    quoted_spans, quoted_starts, match.start(), match.end()
                ):
                    continue
                sample = excerpt(line, match.start(), match.end())
                counts[term] += 1
                if term not in first:
                    first[term] = (line_index + 1, sample)
                para_hits.append((line_index + 1, match.start(), term, sample))
    flush_para()

    findings: list[Finding] = []
    overused_terms: set[str] = set()
    for term in OFFICIAL_IDIOM_TERMS:
        if counts[term] < OFFICIAL_IDIOM_OVERUSE_THRESHOLD:
            continue
        overused_terms.add(term)
        line_no, sample = first[term]
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="empty-filler",
                match=term,
                excerpt=(
                    f"`{term}` 在正文重复出现 {counts[term]} 次（首处：{sample}）；"
                    "常规公文偶用可保留，反复出现建议改为具体机制、事项、时限或成果。"
                ),
            )
        )
    for line_no, sample, terms_used in para_findings:
        if len(terms_used) < OFFICIAL_IDIOM_PARAGRAPH_THRESHOLD:
            continue
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="empty-filler",
                match=" / ".join(terms_used[:OFFICIAL_IDIOM_PARAGRAPH_THRESHOLD]),
                excerpt=(
                    f"同段集中叠加 {len(terms_used)} 处空泛惯用语（{sample}）；"
                    "建议保留实质行动、主体或结果，删去堆叠套话。"
                ),
            )
        )
    return findings


def repeat_term_findings(
    path_label: str,
    text_or_source: str | ScanSource,
    delivery_mode: str = "generic",
) -> list[Finding]:
    """按各术语独立阈值定位全文高频复述（review-only 自动豁免引文内重复词）。"""

    if isinstance(text_or_source, ScanSource):
        if delivery_mode == "review-only":
            line_quotes = quoted_spans_by_line(text_or_source.lines_to_scan)
            masked_lines = [
                _mask_non_prose_spans(line, qspans)
                for line, qspans in zip(text_or_source.lines_to_scan, line_quotes)
            ]
            text = "\n".join(masked_lines)
        else:
            text = text_or_source.text_to_scan
    else:
        text = text_or_source

    findings: list[Finding] = []
    for term, threshold in REPEAT_TERMS.items():
        count = len(ECO_NON_ENV_PATTERN.findall(text)) if term == "生态" else text.count(term)
        if count >= threshold:
            findings.append(
                Finding(
                    path=path_label,
                    line=1,
                    severity="low",
                    label="term-overuse",
                    match=term,
                    excerpt=f"`{term}` 出现 {count} 次；建议将部分表述替换为更具体的事项、主体或办理要素。",
                )
            )
    return findings


def paired_skeleton_findings(
    path_label: str, source: ScanSource, delivery_mode: str,
) -> list[Finding]:
    """同一对比骨架全文聚合：单处出现只作复核线索，3 次以上给一条 low。"""

    compiled = [(name, re.compile(pattern)) for name, pattern in PAIRED_SUMMARY_SKELETONS]
    counts = {name: 0 for name, _regex in compiled}
    first: dict[str, tuple[int, str]] = {}
    fence_marker: str | None = None
    for line_index, line in enumerate(source.lines_to_scan):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker or fence_marker is not None:
            continue
        inline_spans = inline_code_spans(line)
        inline_starts = span_starts(inline_spans)
        quoted_spans = source.quoted_spans[line_index]
        quoted_starts = span_starts(quoted_spans)
        for name, regex in compiled:
            for match in regex.finditer(line):
                if inside_sorted_spans(inline_spans, inline_starts, match.start(), match.end()):
                    continue
                if delivery_mode == "review-only" and inside_sorted_spans(
                    quoted_spans, quoted_starts, match.start(), match.end()
                ):
                    continue
                counts[name] += 1
                if name not in first:
                    first[name] = (line_index + 1, excerpt(line, match.start(), match.end()))
    findings: list[Finding] = []
    for name, _regex in compiled:
        if counts[name] < PAIRED_SKELETON_MIN_COUNT:
            continue
        line_no, sample = first[name]
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                severity="low",
                label="paired-summary",
                match=name,
                excerpt=f"对比骨架“{name}”在正文出现 {counts[name]} 次（首处：{sample}）；{PAIRED_SUMMARY_ADVICE}",
            )
        )
    return findings


def repeated_number_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """同一数字加单位出现在多个段落时给结构线索，不判断主旨或事实。"""

    occurrences: dict[str, list[int]] = {}
    for line_no, text, _section in paragraph_blocks(lines):
        compact = re.sub(r"\s+", "", text)
        for number in sorted(set(NUMBER_UNIT_PATTERN.findall(compact))):
            occurrences.setdefault(number, []).append(line_no)
    findings: list[Finding] = []
    for number, line_numbers in occurrences.items():
        if len(line_numbers) < MIN_NUMBER_PARAGRAPH_REPEATS:
            continue
        preview = "、".join(str(item) for item in line_numbers[:6])
        findings.append(
            Finding(
                path=path_label,
                line=line_numbers[0],
                severity="low",
                label="number-paragraph-repeat",
                match=number,
                excerpt=(
                    f"同一数字“{number}”出现在 {len(line_numbers)} 个段落（约第 {preview} 行）；"
                    "仅作结构复核线索，同一数字在多段重复出现不代表主旨有误或事实有误。"
                ),
            )
        )
        if len(findings) >= NUMBER_REPEAT_MAX_FINDINGS:
            break
    return findings


def unresolved_state_chain_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """同句未决谓语聚类只给复核线索，不判断独立状态是否冗余。"""
    lines: list[str] = []
    for line_index, line in enumerate(source.body_only_lines):
        characters = list(line)
        for start, end in source.quoted_spans[line_index]:
            characters[start:end] = " " * (end - start)
        masked = "".join(characters)
        attribution = SOURCE_EXCERPT_PREFIX_PATTERN.match(masked)
        if source.quoted_spans[line_index] and attribution:
            masked = " " * attribution.end() + masked[attribution.end() :]
        if not masked.lstrip().startswith("```"):
            masked = re.sub(r"`[^`]*`", lambda match: " " * len(match.group(0)), masked)
        lines.append("" if masked.lstrip().startswith(">") else masked)

    findings: list[Finding] = []
    for line_no, paragraph, _section in paragraph_blocks(lines):
        quoted = any(
            source.quoted_spans[index]
            for index in range(line_no - 1, line_no + paragraph.count("\n"))
        )
        if SOURCE_EXCERPT_PREFIX_PATTERN.match(paragraph) and not quoted:
            continue
        for sentence in re.finditer(r"[^。！？!?]+(?:[。！？!?]|$)", paragraph):
            clauses = re.split(r"[，,；;、]", sentence.group(0))
            pending = [
                clause.strip()
                for clause in clauses
                if not re.search(r"[:：|\t]", clause) and UNRESOLVED_PREDICATE_PATTERN.search(clause)
            ]
            if len(pending) < MIN_UNRESOLVED_STATE_CHAIN_ITEMS:
                continue
            content_start = sentence.start() + len(sentence.group(0)) - len(sentence.group(0).lstrip())
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no + paragraph[:content_start].count("\n"),
                    severity="low",
                    label="unresolved-state-chain",
                    match="，".join(re.sub(r"\s+", " ", clause) for clause in pending),
                    excerpt=(
                        f"同一句中有 {len(pending)} 项未决谓语；核对是否只是上游未定带出的重复下游状态。"
                        "各项有独立事实或办理作用时可保留，不据此判错或自动删除。"
                    ),
                )
            )
    return findings


def chinese_numeral_to_int(text: str) -> int | None:
    """将常见公文中文序号（一至九百九十九）转为整数；无法解析返回 None。"""

    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    units = {"十": 10, "百": 100}
    if not text or any(ch not in digits and ch not in units for ch in text):
        return None
    total, current = 0, 0
    for ch in text:
        if ch in digits:
            current = digits[ch]
        else:
            unit = units[ch]
            if current == 0:
                current = 1
            total += current * unit
            current = 0
    if current > 0 and len(text) >= 2 and text[-2] == "百":
        total += current * 10
    else:
        total += current
    return total if total > 0 else None


_NON_HEADING_ENUM_PREFIX_RE = re.compile(
    r"^\s*(?:一、二(?:季度|月份|年级|批次|阶段|期|等奖|类)|1、2(?:月份|季度))"
)


def numbering_sequence_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """检测一级标题（一、）、二级标题（（一））、三级序号（1.）、条款（第一条）及章节（第一章）的跳号或重号。"""

    findings: list[Finding] = []
    heading_re = re.compile(r"^\s*([一二三四五六七八九十]+)、\s*\S")
    h2_re = re.compile(r"^\s*（([一二三四五六七八九十]+)）\s*\S")
    h3_re = re.compile(r"^\s*([1-9][0-9]?)\.\s*\S")
    article_re = re.compile(r"^\s*第([一二三四五六七八九十百零〇]+)条(?:\s|　|[\u4e00-\u9fff]|$)")
    article_amend_re = re.compile(
        r"^\s*第[一二三四五六七八九十百零〇]+条(?:第[一二三四五六七八九十]+款)?(?:第[一二三四五六七八九十]+项)?"
        r"\s*(?:修改为|删去|删除|增加|改为|调整为|废止)"
    )
    chapter_re = re.compile(r"^\s*第([一二三四五六七八九十百零〇]+)章(?:\s|　|$)")
    att_hdr_re = re.compile(r"^[ \t]{0,8}附件(?:[ \t]{0,4}[一二三四五六七八九十0-9]{1,6})?[ \t]{0,4}[：:]")

    for label, pattern, kind_name in (
        ("numbering-sequence-gap", heading_re, "一级标题序号"),
        ("numbering-sequence-gap", article_re, "条款号"),
        ("numbering-sequence-gap", chapter_re, "章节号"),
    ):
        prev_num: int | None = None
        for idx, line in enumerate(lines):
            if pattern is heading_re and _NON_HEADING_ENUM_PREFIX_RE.match(line):
                continue
            if pattern is article_re and article_amend_re.match(line):
                continue
            m = pattern.match(line)
            if not m:
                continue
            num = chinese_numeral_to_int(m.group(1))
            if num is None:
                continue
            # 多份并列独立稿件重新从“一/第一”开始属于正常重置
            if num == 1 and prev_num is not None and prev_num >= 2:
                prev_num = 1
                continue
            if prev_num is not None and num != prev_num + 1:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label=label,
                        match=m.group(0).strip(),
                        excerpt=f"{kind_name}疑似不连续（前项为第 {prev_num} 项，本项为第 {num} 项）；请核对是否跳号或重号。",
                    )
                )
            prev_num = num

    # 作用域内检测二级标题“（一）（二）……”（遇一级标题/章/条自动重置）
    prev_h2: int | None = None
    for idx, line in enumerate(lines):
        if heading_re.match(line) or chapter_re.match(line) or article_re.match(line):
            prev_h2 = None
            continue
        m2 = h2_re.match(line)
        if not m2:
            continue
        num = chinese_numeral_to_int(m2.group(1))
        if num is None:
            continue
        if num == 1 and prev_h2 is not None and prev_h2 >= 2:
            prev_h2 = 1
            continue
        if prev_h2 is not None and num != prev_h2 + 1:
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="numbering-sequence-gap",
                    match=m2.group(0).strip()[:24],
                    excerpt=f"二级标题序号疑似不连续（前项为第 {prev_h2} 项，本项为第 {num} 项）；请核对是否跳号或重号。",
                )
            )
        prev_h2 = num

    # 作用域内检测三级序号“1. 2. ……”（遇一级/二级标题、附件行、章/条自动重置；排除小数如 1.5万元）
    prev_h3: int | None = None
    decimal_amt_re = re.compile(r"^\s*\d+\.\d")
    for idx, line in enumerate(lines):
        if heading_re.match(line) or h2_re.match(line) or chapter_re.match(line) or article_re.match(line):
            prev_h3 = None
            continue
        if att_hdr_re.match(line):
            # “附件：1. ……”起始为第 1 项
            m_att1 = re.search(r"[：:]\s*([1-9][0-9]?)\.\s*\S", line)
            prev_h3 = int(m_att1.group(1)) if m_att1 else None
            continue
        if decimal_amt_re.match(line):
            continue
        m3 = h3_re.match(line)
        if not m3:
            continue
        num = int(m3.group(1))
        if num == 1 and prev_h3 is not None and prev_h3 >= 2:
            prev_h3 = 1
            continue
        if prev_h3 is not None and num != prev_h3 + 1:
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="numbering-sequence-gap",
                    match=m3.group(0).strip()[:24],
                    excerpt=f"三级序号疑似不连续（前项为第 {prev_h3} 项，本项为第 {num} 项）；请核对是否跳号或重号。",
                )
            )
        prev_h3 = num
    return findings


def title_and_signoff_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """检测标题语意重复、落款与成文日期间多余空行、附件名原始后缀泄漏。"""

    findings: list[Finding] = []
    lines = source.lines_to_scan
    # 1. 标题语意重复（仅查首个非空行；自动拼接外部 Word 梯形断行形成的两行主标题）
    _title_genre_tail_re = re.compile(
        r"(?:通知|请示|报告|意见|批复|通报|决定|决议|办法|方案|通告|公告|公示|纪要|函|说明|预案|细则|规程|规定|启事|启示|初报|续报|终报)(?:[（(][^）)]{1,8}[）)])?$"
    )
    first_title = ""
    title_idx = -1
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        first_title = s
        title_idx = idx
        if not _title_genre_tail_re.search(s) and not s.endswith(("。", "！", "？", "：", ":", "；")) and idx + 1 < len(lines):
            nxt = lines[idx + 1].strip()
            if (
                nxt
                and len(nxt) <= 22
                and not re.search(r"[。！？!?；;：:,，|]", nxt)
                and not re.match(r"^(?:[一二三四五六七八九十]+、|第[一二三四五六七八九十百]+[章节条])", nxt)
                and _title_genre_tail_re.search(nxt)
            ):
                first_title = s + nxt
                s = first_title
        if len(s) <= 64 and re.search(
            r"关于(?:请求(?:批准)?|请示)[^。\n]{0,60}的请示$|关于(?:上报|呈报)[^。\n]{0,60}的报告$|关于[^。\n]{0,60}的报告的请示$|的(通知|请示|报告|意见|决定|函|批复|通报)的\1$",
            s,
        ):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="title-redundancy",
                    match=s,
                    excerpt="标题存在语意重复（如“请求批准……的请示”或“报告的请示”）；请精简为规范文种标题。",
                )
            )
        if len(s) <= 64 and re.search(r"关于[^。\n]{0,60}(?:召开|开展|征集|公开|招募|招聘|举办|印发|报送|调整|寻物|寻人|迁址|搬迁|遴选|比选|注销|更正|放假|暂停)[^。\n]{0,60}的启示$", s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="title-qishi-typo",
                    match=s,
                    excerpt="事务性标题误用“启示”；公开征集或布告类应为“启事”，会议或工作部署应改用“通知”。",
                )
            )
        if len(s) <= 80 and re.search(r"的?请示报告(?:[（(][^）)\n]{1,12}[）)])?$", s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="title-mixed-qingshi-baogao",
                    match=s,
                    excerpt="公文主标题严禁混用“请示报告”；需审批请改用“请示”，仅汇报用“报告”，体量均大则拆为两件。",
                )
            )
        if len(s) <= 100 and re.search(r"(?:关于转发[^。\n]{0,40}关于转发|通知[》〉”\"'）】]*的通知$)", s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="title-forward-nesting",
                    match=s,
                    excerpt="转发类标题存在“关于转发……关于转发”或“通知的通知”多层套娃；纯转手直转核心原件，需并转上级意见时省去中间重复“关于”与“通知”、仅末留一个“的通知”。",
                )
            )
        break

    # 1b. 版记/行首旧称“抄报：”“抄发：”（GB/T 9704-2012 统一为“抄送：”）
    legacy_cc_re = re.compile(r"^\s*抄[报发]\s*[：:]")
    for idx, line in enumerate(lines):
        if legacy_cc_re.match(line):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="colophon-legacy-chaobao",
                    match=line.strip()[:30],
                    excerpt="现行国标 GB/T 9704 统一使用“抄送：”，已取消“抄报：”“抄发：”栏位，请改为“抄送：”。",
                )
            )

    # 1c. 单行未闭合中文括号或书名号（防法条/文号漏半边括号如“（财政部令第十六条”）
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s or len(s) < 6 or s.startswith(("|", "```")) or s.endswith(("…", "...")):
            continue
        paren_unbalanced = (s.count("（") + s.count("(")) != (s.count("）") + s.count(")"))
        book_unbalanced = s.count("《") != s.count("》")
        if paren_unbalanced or book_unbalanced:
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="unbalanced-bracket",
                    match=s[:36],
                    excerpt="本行存在未成对闭合的括号或书名号（常见于法条、令号或文号漏打半边括号），请核对补全。",
                )
            )

    # 1d. 向上/对外请示申请新增、追加或配套经费却自相矛盾或突兀夹带“不新增/我单位不增加××预算安排”等内务语
    full_txt = "\n".join(lines)
    budget_contra_re = re.compile(
        r"(?:我(?:单位|局|委|厅|办|中心|公司)?)?不(?:再)?(?:另行)?(?:新增|增加)[^。！？；;\n]{0,18}(?:作为专项资金|专项资金|专项经费|财政资金|预算安排|财政预算|经费预算|财政拨款预算)"
    )
    new_fund_req_re = re.compile(
        r"(?:申请|请示|恳请|拟请)[^。！？；;\n]{0,24}(?:追加|新增|安排|拨付|下达|补助|配套)[^。！？；;\n]{0,16}(?:配套|专项|财政|市本级|县本级)?(?:资金|经费|预算|款项)"
    )
    realloc_ctx_re = re.compile(r"结余|既有预算|原预算内|原盘子|内部统筹调剂|统筹调剂|不突破原批复")
    has_new_fund_req = bool(new_fund_req_re.search(full_txt))
    has_realloc_ctx = bool(realloc_ctx_re.search(full_txt))
    for idx, line in enumerate(lines):
        m_bc = budget_contra_re.search(line)
        if m_bc and ("作为专项资金" in m_bc.group(0) or (has_new_fund_req and not has_realloc_ctx)):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="budget-request-self-contradiction",
                    match=m_bc.group(0),
                    excerpt="对外/向上申请新增或配套款项时出现“不新增……专项资金”或“我单位不增加××预算安排”等自相矛盾/内务错位表述；单位内部预算安排无需在对外请款中突兀自证，仅既有结余内调剂时方可按来料说明“不再另行申请追加预算”。",
                )
            )

    # 1e. 请示件带圆括号联系人附注错排在落款/成文日期之前（GB/T 9704 §7.3.6 附注应排在成文日期之下）
    date_re_fuzhu = re.compile(r"^\s*\d{4}年\d{1,2}月\d{1,2}日\s*$")
    last_date_idx = -1
    for idx, line in enumerate(lines):
        if date_re_fuzhu.match(line):
            last_date_idx = idx
    if last_date_idx > 0 and re.search(r"妥否|请批示|请审批", "\n".join(lines[:last_date_idx])):
        contact_fuzhu_re = re.compile(r"^\s*（联系人[：:].+）\s*$")
        for idx in range(last_date_idx):
            if contact_fuzhu_re.match(lines[idx]):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="contact-fuzhu-before-signature",
                        match=lines[idx].strip()[:36],
                        excerpt="请示件圆括号联系人附注排在落款及成文日期之前；按 GB/T 9704 §7.3.6，附注应排在成文日期之下。",
                    )
                )

    # 1f. 印发/指令性通知或跨部门分工以“经××领导同意”替代《条例》第16条法定组织/会议研究授权
    head_txt = "\n".join(lines[:15])
    first_nonempty = next((ln.strip() for ln in lines if ln.strip()), "")
    is_directive_issuance = (
        bool(re.search(r"(?:关于印发|关于转发|关于批转|的通知|分工方案|工作要点|现印发给你们|现转发给你们|各(?:区|县|市|乡镇|街道)[^，。；\n]{0,12}政府)", head_txt))
        and not bool(re.search(r"(?:的请示|签报|呈批件|的报告)", first_nonempty))
    )
    if is_directive_issuance:
        leader_auth_re = re.compile(
            r"(?:已|已经|报)?经[^，。；\n]{0,12}(?:党委|市委|省委|区委|县委|政府|市政府|省政府|区政府|县政府|分管|主要)?领导(?:同志)?(?:同意|批准|圈阅)"
        )
        for idx, line in enumerate(lines):
            m_la = leader_auth_re.search(line)
            if m_la:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="leader-approval-not-institutional-auth",
                        match=m_la.group(0),
                        excerpt="正式印发通知/方案向下级政府或跨部门部署须依《条例》第16条经集体会议研究或本级组织/政府正式授权（如“经××政府同意”“已经××政府常务会议研究同意”），个人“领导同意”不构成法定发文权限，请核实决策程序并改由政府办印发或按组织授权行文。",
                    )
                )

    # 1g. 严厉接稿人反向校准（R11）：无主体模糊核验销号、相邻语词冗余、民生停水应急客服/汇报腔、滞后汇报段尾正面拔高打脸
    if re.search(r"(?:整改|销号|核验|督查通报)", full_txt):
        passive_verify_re = re.compile(
            r"(?<![局委办院站科处队组心所方师人长员会部厅署构])经(?:现场)?(?:复查|复核|核验)[，,][^。\n]{0,48}(?:销号|合格)"
        )
        for idx, line in enumerate(lines):
            m_pv = passive_verify_re.search(line)
            if m_pv:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="ungrounded-verification-actor",
                        match=m_pv.group(0)[:42],
                        excerpt="整改复查销号句隐去了核验主体（如“经现场复查……已按规定销号”），易被收稿方质疑为原执法人员自查自验；请按实写明核验组织单位或留【待核】，严禁擅自脑补原执法单位坐实自查自验，确无外部独立核验的勿在引言打包宣称“全部经独立核验销号”。",
                    )
                )

    redundancy_patterns = (
        (re.compile(r"现场[^，。；\n]{0,6}当场"), "“现场”与“当场”近距语义重复，删去其一更精干。"),
        (re.compile(r"拟申请[^。；\n]{0,40}拟申请"), "同句连用两次“拟申请”，建议精简去重。"),
        (re.compile(r"一根[^，。；\n]{0,14}管网"), "量词“一根”与集合名词“管网”搭配不当，宜改为“一根……主管”或“一段……管网”。"),
        (re.compile(r"(?:开展|推进)[^，。；\n]{0,18}(?:前期|审批|报批|竣工|验收|备案|登记|入库|环评|能评|用地|规划)?手续"), "动宾搭配不当：“手续”宜与“办理”搭配，请将“开展/推进……手续”改为“办理……手续”或“推进……前期工作”。"),
    )
    for idx, line in enumerate(lines):
        for r_pat, r_tip in redundancy_patterns:
            m_rd = r_pat.search(line)
            if m_rd:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="adjacent-phrase-redundancy",
                        match=m_rd.group(0)[:36],
                        excerpt=r_tip,
                    )
                )

    if re.search(r"(?:停水|停电|停气|爆管|抢修延期|恢复供水|恢复供电)", full_txt):
        pub_tone_re = re.compile(r"欢迎随时拨打|同步落实[^，。；\n]{0,8}保障措施")
        cold_outage_re = re.compile(r"原因[^。！？\n]{0,8}(?:尚不清楚|还不清楚|不明)|管道尚未修复|尚未修好|还没修好")
        for idx, line in enumerate(lines):
            m_pt = pub_tone_re.search(line)
            if m_pt:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="public-emergency-tone-mismatch",
                        match=m_pt.group(0),
                        excerpt="面向受影响居民/商户的应急停水停电延期说明宜用直白克制的服务语态，避免使用对上汇报腔（“同步落实×项保障措施”）或营销客服腔（“欢迎随时拨打”），建议改为“现提供以下应急取水服务”“请拨打”。",
                    )
                )
            m_co = cold_outage_re.search(line)
            if m_co:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="public-emergency-tone-mismatch",
                        match=m_co.group(0),
                        excerpt="突发停水停电停气报告/通报忌冷漠表述“原因尚不清楚/尚未修复”；应先按既有事实写明已启动应急处置或正在赶赴/组织排查抢修（严禁凭空编造“已到场”“开挖”等未发生进度），再将原因改写为“原因正加紧排查核实”或“尚未查明，正同步核查处置”。",
                    )
                )

    if re.search(r"(?:低于[^，。；\n]{0,14}(?:序时进度|预期|目标)|整体推进未达预期|进度严重滞后|推进未达预期)", full_txt):
        pos_filler_re = re.compile(r"(?:重点项目|投资|发展)?支撑作用初步显现|总体平稳有序|迈上新台阶")
        for idx, line in enumerate(lines):
            m_pf = pos_filler_re.search(line)
            if m_pf:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="lagging-report-positive-filler",
                        match=m_pf.group(0),
                        excerpt="整体进度滞后或未达预期的汇报中，局部数据段尾出现“支撑作用初步显现”等惯性正面拔高尾句，与核心滞后判断自相矛盾，建议直接删去。",
                    )
                )

    # 1h. 上行请示/报告误用平级敬称“贵室/贵局/贵委/贵厅/贵办/贵府”称呼上级机关
    if re.search(r"(?:的请示|的报告|情况报告|整改报告)\s*$", first_title):
        upward_gui_re = re.compile(r"贵(?:室|局|委|厅|办|府|部|院|署)")
        for idx, line in enumerate(lines):
            m_ug = upward_gui_re.search(line)
            if m_ug:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="upward-wrong-honorific-gui",
                        match=m_ug.group(0),
                        excerpt="上行请示或报告面向具备隶属/督导关系的上级机关时，禁用平级商洽称谓“贵室/贵局/贵委/贵办”，请直称上级机关全称或规范简称（如“市政府督查室”“市政府”）。",
                    )
                )

    # 1i. 复函/批复标题误留来文“商请/请示/呈请”导致主客倒置
    m_rt = re.search(r"关于(?:商请|请示|呈请).{2,42}的(?:复函|批复)\s*$", first_title)
    if m_rt and title_idx >= 0:
        findings.append(
            Finding(
                path=path_label,
                line=title_idx + 1,
                severity="medium",
                label="reply-title-copied-request-verb",
                match=m_rt.group(0)[:42],
                excerpt="复函或批复标题照搬了来文中的“商请/请示/呈请”字样导致主客倒置，请删去“商请/请示/呈请”（如改为“关于……的复函/批复”）。",
            )
        )

    # 1j. 整改语境“销号”笔误作“报销”（如“暂不申请销号……待全额追清后再按程序报销”）
    if "销号" in full_txt and not re.search(r"(?:差旅费|报销凭证|发票|费用报销|医疗报销|医保报销)", full_txt):
        bx_re = re.compile(r"(?:按程序|申请|办理|予以)报销")
        for idx, line in enumerate(lines):
            m_bx = bx_re.search(line)
            if m_bx:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="rectify-xiaohao-baoxiao-typo",
                        match=m_bx.group(0),
                        excerpt="审计/督查整改语境中出现“按程序报销/申请报销”，疑似“申请销号/报请销号”笔误，请核改。",
                    )
                )

    # 1k. 同篇函件/复函/批复内混用相同后缀的“你×”与“贵×”（如前称“你局”、后称“贵局”）
    if re.search(r"(?:的复函|的函|的批复)\s*$", first_title):
        ni_hits: dict[str, int] = {}
        gui_hits: dict[str, int] = {}
        pron_re = re.compile(r"(你|贵)(局|委|厅|办|部|院|署|府|单位|司|公司)")
        for idx, line in enumerate(lines):
            if idx == title_idx:
                continue
            unquoted = re.sub(r"“[^”]*”|《[^》]*》", "", line)
            for m_p in pron_re.finditer(unquoted):
                p_kind, p_unit = m_p.group(1), m_p.group(2)
                if p_kind == "你" and p_unit not in ni_hits:
                    ni_hits[p_unit] = idx + 1
                elif p_kind == "贵" and p_unit not in gui_hits:
                    gui_hits[p_unit] = idx + 1
        for p_unit in sorted(set(ni_hits) & set(gui_hits)):
            findings.append(
                Finding(
                    path=path_label,
                    line=max(ni_hits[p_unit], gui_hits[p_unit]),
                    severity="medium",
                    label="mixed-ni-gui-pronoun",
                    match=f"你{p_unit}/贵{p_unit}",
                    excerpt=f"同篇公文混用第二人称“你{p_unit}”与“贵{p_unit}”，正式发文应全篇统一称谓。",
                )
            )

    # 1l. 行政机关或政府报告不宜向同级监督机构派定常态核查或督查任务
    if not re.search(r"(?:纪委|监委|监察)", first_title):
        jw_task_re = re.compile(r"(?:由)?[省市县区乡镇]纪委(?:定期|每月|每季度|每周|负责|牵头|按月|按季)(?:对|开展|实施|督查|核查|检查)")
        for idx, line in enumerate(lines):
            m_jw = jw_task_re.search(line)
            if m_jw:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="gov-assigns-jiwei-task",
                        match=m_jw.group(0),
                        excerpt="人民政府或行政部门无权向同级监督执纪机关派定常态化核查或督查任务，宜改为“主动接受同级监督”或仅据实写明既往核查事实。",
                    )
                )

    # 1g. 高精度零误报权责与合规红线确定性机检（平级责成/对外部企业处分/国企前置研究替董事会批准/前置审核默示同意/基层加码/地方保护税收返还）
    has_review_dept_consult_hdr = bool(
        "征求" in full_txt[:400]
        and re.search(r"司法局|司法厅|财政局|财政厅|合法性审查|财政(?:资金)?评估", full_txt[:400])
    )
    auth_redline_rules = [
        (
            "medium",
            "peer-zecheng-command",
            re.compile(
                r"责成贵(?:单位|局|委|厅|办|部门|院|校|公司)"
                r"|贵(?:单位|局|委|厅|办)[^。！？\n]{0,36}不得无故缺席"
                r"|贵(?:单位|局|委|厅|办)[^。！？\n]{0,16}务必"
            ),
            "“贵局/贵单位”属平级不相隶属称谓，不可并用上对下指令词“责成”“务必”或“不得无故缺席”；平级商洽应改用“函”与“商请/请予支持”等平等协商语气。",
            True,
        ),
        (
            "medium",
            "chufen-on-external-enterprise",
            re.compile(r"(?:企业|培训机构|经营户|供应商|商户|有限公司)[^。！？\n]{0,32}给予(?:政务|行政|纪律)?处分"),
            "“处分”仅适用于机关及公职人员等内部管理对象，对外部市场主体或企业违规行为应依法给予“行政处罚”或移送有权机关查处。",
            True,
        ),
        (
            "medium",
            "soe-party-approve-board-decision",
            re.compile(r"经(?:集团|公司)?党委(?:会)?批准(?:实施|执行|投资|收购|担保|立项)"),
            "国有企业重大经营管理事项须分清治理三主体：前置研究讨论与董事会重大决策权各司其职，不宜写成由前置研究会议直接批准实施。",
            True,
        ),
        (
            "medium",
            "consult-deemed-consent-review-dept",
            re.compile(
                r"(?:司法局|司法厅|财政局|财政厅|合法性审查|财政(?:资金)?评估)[^。！？\n]{0,80}逾期(?:未|不)反馈[^。！？\n]{0,8}视为(?:无意见|同意)"
                if not has_review_dept_consult_hdr
                else r"逾期(?:未|不)反馈(?:的)?[，,]?视为(?:无意见|同意)"
            ),
            "面向司法（合法性审查）、财政前置审核部门及上级机关征求意见，严禁设定“逾期未反馈视为无意见/同意”默示条款。",
            True,
        ),
        (
            "medium",
            "grassroots-burden-overload",
            re.compile(r"(?:乡镇|街道|村委会|村（社区）|居委会)[^。！？\n]{0,50}(?:层层签订责任状|一票否决|每日零报告)"),
            "向乡镇、街道或村（社区）擅设层层签订责任状、一票否决或每日零报告，涉嫌违反基层减负红线，请核实是否有专门上位授权。",
            True,
        ),
        (
            "medium",
            "fair-competition-local-tax",
            re.compile(r"(?:应当|须)?在本市注册成立全资子公司|按[^，。；\n]{0,16}缴纳税收额[^，。；\n]{0,10}给予财政返还"),
            "无明示法律行政法规依据或国务院批准，强制要求外地机构在本地设立子公司或按纳税额给予财政返还涉嫌违反《公平竞争审查条例》。",
            True,
        ),
    ]
    for sev, lbl, pat, msg, enabled in auth_redline_rules:
        if not enabled:
            continue
        for idx, line in enumerate(lines):
            quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
            masked_ln = _mask_non_prose_spans(line, quoted)
            m_ar = pat.search(masked_ln)
            if m_ar:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity=sev,
                        label=lbl,
                        match=m_ar.group(0)[:48],
                        excerpt=msg,
                    )
                )

    # 1h. 签发人错排在主标题下方（GB/T 9704 §7.2.6：发文字号与签发人须排在主标题上方版头区）
    title_hdr_re = re.compile(r"^(?:关于.+|.{2,24}关于.+)(?:请示|报告|通知|函|意见|通报|批复)$")
    signer_hdr_re = re.compile(r"签发人[：:]\s*\S+")
    seen_title_hdr = False
    nonempty_seen = 0
    for idx, line in enumerate(lines):
        s_ln = line.strip()
        if not s_ln:
            continue
        nonempty_seen += 1
        if nonempty_seen > 8:
            break
        if title_hdr_re.match(s_ln):
            seen_title_hdr = True
        elif seen_title_hdr and signer_hdr_re.search(s_ln):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="signer-below-title",
                    match=s_ln[:48],
                    excerpt="发文字号与“签发人”排在主标题下方；按 GB/T 9704 §7.2.5/7.2.6，上行文发文字号与签发人须排在主标题上方版头区。",
                )
            )
            break

    # 1i. 报批程序倒置（先请常务会审定，又写印发前再征求各部门/县区意见修改报批）
    consult_after_app_re = re.compile(r"印发前[^。！？\n]{0,20}征求[^。！？\n]{0,36}意见[^。！？\n]{0,16}(?:修改完善后)?(?:按程序)?报批")
    for idx, line in enumerate(lines):
        m_ca = consult_after_app_re.search(line)
        if m_ca:
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="procedure-inversion-consult-after-approval",
                    match=m_ca.group(0)[:48],
                    excerpt="程序倒置：涉及多部门和下级政府的方案应先征求意见并协商一致，再提请政府常务会审定，不宜写成“先请审定、印发前再征求意见报批”。",
                )
            )

    # 2. 纯文本落款单位与成文日期间多余空行
    date_re = re.compile(r"^\s*\d{4}年\d{1,2}月\d{1,2}日\s*$")
    non_unit_prefix = re.compile(r"^(?:附件|特此|妥否|当否|以上|此复|此致|请予|一、|（一）|第[一二三四五六七八九十百]+[条章]|文后提示)")
    for idx, line in enumerate(lines):
        if not date_re.match(line):
            continue
        # 若日期行前紧跟 1~2 行空行，再往前是短落款单位行，则提示紧排
        j = idx - 1
        blanks = 0
        while j >= 0 and not lines[j].strip():
            blanks += 1
            j -= 1
        if 1 <= blanks <= 2 and j >= 0:
            unit = lines[j].strip()
            if (
                2 <= len(unit) <= 30
                and not re.search(r"[。！？!?；;：:,，]", unit)
                and not non_unit_prefix.match(unit)
                and not date_re.match(unit)
            ):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="low",
                        label="signoff-date-blank-line",
                        match=f"{unit} / {line.strip()}",
                        excerpt="纯文本落款单位与成文日期之间多空了行；建议连续两行紧排，中间不空行。",
                    )
                )

    # 3. 附件说明行及后续编号行保留了裸扩展名（如 .docx/.xlsx/.pdf），排除带链接/路径的办理要求
    att_re = re.compile(r"^\s*附件[：:]\s*(.+)$")
    att_cont_re = re.compile(r"^\s*\d+\.\s*\S")
    ext_re = re.compile(r"\.(?:docx?|xlsx?|pptx?|pdf|zip|rar)\b", re.IGNORECASE)
    in_att_block = False
    for idx, line in enumerate(lines):
        m = att_re.match(line)
        if m:
            in_att_block = True
            target = m.group(1)
        elif in_att_block and att_cont_re.match(line):
            target = line.strip()
        else:
            in_att_block = False
            continue
        if "http://" not in line and "https://" not in line and "/" not in target:
            em = ext_re.search(target)
            if em:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="low",
                        label="attachment-raw-extension",
                        match=line.strip()[:60],
                        excerpt="正文“附件：”说明建议转为规范题名并去掉文件后缀（如 .docx/.xlsx），下载或提交要求中再写完整文件名。",
                    )
                )
            if target.rstrip().endswith(("。", "；", ";", "，", ",")):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="low",
                        label="attachment-trailing-punct",
                        match=line.strip()[:60],
                        excerpt="正文“附件：”说明名称末尾按 GB/T 9704 不加标点符号。",
                    )
                )

    # 4. 层次序数写法误用（1、 / 一. / （一）、）及独立一级小标题末尾误加句号
    non_empty_lines, h1_positions = _numbered_h1_positions(lines)
    clause_list_mode = _is_numbered_clause_list(non_empty_lines, h1_positions)
    bad_marker_re = re.compile(r"^\s*(?:\d+、\S|[一二三四五六七八九十]+\.\s*[\u4e00-\u9fff]|（[一二三四五六七八九十]+）、)")
    standalone_h1_period_re = re.compile(r"^\s*[一二三四五六七八九十]+、[^。！？；;\n]{2,26}。\s*$")
    for idx, line in enumerate(lines):
        if _NON_HEADING_ENUM_PREFIX_RE.match(line):
            continue
        if bad_marker_re.match(line):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="low",
                    label="heading-marker-syntax",
                    match=line.strip()[:24],
                    excerpt="层次序数建议按 GB/T 9704 规范统一为“一、”“（一）”“1.”“（1）”，避免“1、”“一.”或“（一）、”。",
                )
            )
        elif not clause_list_mode and standalone_h1_period_re.match(line):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="low",
                    label="standalone-heading-period",
                    match=line.strip()[:30],
                    excerpt="独立成行的一级小标题末尾一般不加句号（段首领起句后接正文时保留句号）。",
                )
            )

    # 5. 文种与结语/用语错配、请示多头主送及叠床请批尾语
    title_clean = re.sub(r"[（(]第?\d+期[）)]$", "", first_title).strip()
    if title_clean and len(title_clean) <= 64 and not re.search(r"[，,。！？；;：:]", title_clean):
        is_report = title_clean.endswith(("的报告", "情况报告", "工作总结", "年度总结", "总结", "专报", "初报", "续报", "终报")) and "请示" not in title_clean
        is_notice = title_clean.endswith(("的通知", "的通告", "的公告", "的通报"))
        is_letter = title_clean.endswith(("的函", "复函", "答复"))
        is_minutes = title_clean.endswith("纪要")
        is_request = title_clean.endswith("的请示")

        if is_request:
            # 请示一文一主送核验（扫描标题后前 5 行首个以冒号结尾的主送机关行）
            single_agency_compounds = (
                "发展和改革委员会", "发展和改革委", "发展改革委",
                "工业和信息化厅", "工业和信息化局", "工业和信息化部",
                "自然资源和规划局", "自然资源和规划厅",
                "人力资源和社会保障厅", "人力资源和社会保障局", "人力资源和社会保障部",
                "住房和城乡建设厅", "住房和城乡建设局", "住房和城乡建设部",
                "文化和旅游厅", "文化和旅游局", "文化和旅游部",
                "科技和信息化局", "应急管理和安全生产",
            )
            agency_suffix_re = re.compile(r"(?:人民政府|政府|办公厅|办公室|委员会|委|厅|局|部|办|司|院|公司|集团|处|科|中心)$")
            for ridx in range(title_idx + 1, min(title_idx + 6, len(lines))):
                rline = lines[ridx].strip()
                if not rline:
                    continue
                if re.search(r"〔\d{4}〕\d+号$", rline):
                    continue
                if rline.endswith(("：", ":")) and len(rline) <= 60:
                    rec_body = rline[:-1].strip()
                    for comp in single_agency_compounds:
                        rec_body = rec_body.replace(comp, "某委")
                    parts = [p.strip() for p in re.split(r"[、，,]", rec_body) if p.strip()]
                    if len(parts) >= 2 and sum(1 for p in parts if agency_suffix_re.search(p)) >= 2:
                        findings.append(
                            Finding(
                                path=path_label,
                                line=ridx + 1,
                                severity="medium",
                                label="qingshi-multi-recipient",
                                match=rline[:48],
                                excerpt="请示须遵循一文一主送原则，不得多头主送两个及以上机关；如需相关部门知悉，应在版记抄送。",
                            )
                        )
                break

        if is_report or is_notice or is_letter or is_minutes or is_request:
            report_qingshi_re = re.compile(
                r"(?:妥否|当否)[，,]?\s*请批[示复]|请予(?:审批|批复|核准|批准)|"
                r"(?:^|[，,。；;\s])(?:特此请示|请(?:审批|批示|批复|核准|批准))(?=[。！？\s]|$)"
            )
            notice_qingshi_re = re.compile(
                r"^\s*(?:以上[^，,]{0,6}[，,])?(?:(?:妥否|当否)[，,]?\s*请批[示复]|特此请示|请批[示复])[。.]?\s*$"
            )
            letter_qingshi_re = re.compile(
                r"(?:^|[，,。；;\s])(?:以上[^，,]{0,6}[，,])?(?:(?:妥否|当否)[，,]?\s*请批[示复]|特此请示|请批示)(?=[。！？\s]|$)"
            )
            main_recipient_clean = ""
            for r_idx in range(title_idx + 1, min(title_idx + 6, len(lines))):
                r_cand = lines[r_idx].strip()
                if r_cand and re.match(r"^[^。！？；\n]{2,28}[：:]$", r_cand) and not r_cand.startswith("附件"):
                    main_recipient_clean = r_cand.rstrip("：:").strip()
                    break
            letter_baoqing_direct_re = re.compile(
                r"报请(?:贵|你)(?:单位|局|厅|委|部|办|司|院|行|公司)"
                r"|(?<![已曾正经])(?<!正在)(?<!曾向)(?<!已向)报请(?:审批|审定|批准|批示|核准|研究|同意|审阅)"
            )
            letter_baoqing_recip_re = (
                re.compile(rf"报请{re.escape(main_recipient_clean)}")
                if main_recipient_clean
                else None
            )
            minutes_bad_closer_re = re.compile(
                r"^\s*(?:特此通知|特此报告|特此请示|(?:妥否|当否)[，,]?\s*请批[示复])[。.]?\s*$"
            )
            request_bad_closer_re = re.compile(r"^\s*(?:特此通知|特此报告|特此函告)[。.]?\s*$")
            stacked_qingshi_re = re.compile(r"^\s*以上请示[，,]\s*(?:妥否|当否)[，,]?\s*请批示[。.]?\s*$")
            for idx in range(title_idx + 1, len(lines)):
                line = lines[idx]
                if not line.strip():
                    continue
                quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
                masked = _mask_non_prose_spans(line, quoted)
                if is_report and report_qingshi_re.search(masked):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="genre-closer-mismatch",
                            match=line.strip()[:32],
                            excerpt="报告/总结不带请批语或“特此请示”；如需请批请改用请示或另行行文。",
                        )
                    )
                    break
                if is_notice and notice_qingshi_re.match(masked):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="genre-closer-mismatch",
                            match=line.strip()[:32],
                            excerpt="下行通知/通报/公告结尾禁用上行请批语（如“妥否，请批示/特此请示”）。",
                        )
                    )
                    break
                if is_letter and (
                    (
                        title_clean.endswith("的函")
                        and (
                            letter_baoqing_direct_re.search(masked)
                            or (letter_baoqing_recip_re is not None and letter_baoqing_recip_re.search(masked))
                        )
                    )
                    or letter_qingshi_re.search(masked)
                ):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="genre-closer-mismatch",
                            match=line.strip()[:32],
                            excerpt="函件/答复禁用上行用语“报请/请批示/请批复”；改用“商请/函请/特此复函/盼复”。",
                        )
                    )
                    break
                if is_minutes and minutes_bad_closer_re.match(masked):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="genre-closer-mismatch",
                            match=line.strip()[:32],
                            excerpt="会议纪要一般自然收束，不带“特此通知/特此报告/请批示”。",
                        )
                    )
                    break
                if is_request and request_bad_closer_re.match(masked):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="genre-closer-mismatch",
                            match=line.strip()[:32],
                            excerpt="请示属上行文，结尾应使用“妥否，请批示。”等请批语，不应误用“特此通知/报告/函告”。",
                        )
                    )
                    break
                if is_request and stacked_qingshi_re.match(masked):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="low",
                            label="stacked-qingshi-closer",
                            match=line.strip()[:32],
                            excerpt="“以上请示，妥否，请批示”略显叠床，常规精简为“妥否，请批示。”即可。",
                        )
                    )
                    break
    # 6. 联系人行腰斩正文（夹在两段未说完正文正中间）、正文起草说明夹带及头尾写作元信息泄露
    contact_line_re = re.compile(r"^\s*联系人[：:]\s*\S")
    contact_ok_next_re = re.compile(
        r"^(?:特此|妥否|当否|以上|此复|此致|请予|盼复|附件|抄送|主送|电话|联系电话|手机|传真|电子?邮箱|地址|邮编|时间|地点|"
        r"一、|（一）|第[一二三四五六七八九十百]+[章节条]|（|[(【|]|[\d]{4}年)"
    )
    draft_status_body_re = re.compile(r"^\s*本稿(?:为|系|属)(?:征求意见稿|讨论稿|初稿|草稿)[^。\n]{0,60}待[^。\n]{0,24}(?:会签|反馈|确认|审定)")
    leading_meta_re = re.compile(
        r"^\s*(?:(?:讲话稿|本稿|全文|正文|目前|现稿)[^。\n]{0,20}约\d+字[^。\n]{0,28}(?:现稿|还差|增补|压缩|要求范围)"
        r"|(?:落款|标题|正文)中的[“\"']?××[^。\n]{0,16}(?:请替换|请按实际))"
    )
    trailing_meta_re = re.compile(
        r"^\s*(?:(?:全文|正文)(?:不含空白)?约\d+字[，,]?在(?:您)?要求(?:的)?范围内[。.]?$"
        r"|为满足篇幅[，,]我在(?:您|来料)[^。\n]{0,30}补了以下"
        r"|以下内容超出了(?:您|你)给的材料[，,]属于我补充的)"
    )
    nonempty_indices = [i for i, ln in enumerate(lines) if ln.strip()]
    first_two_idx = set(nonempty_indices[:2])
    last_tail_idx = set(nonempty_indices[-12:])
    for idx, line in enumerate(lines):
        s_line = line.strip()
        if not s_line:
            continue
        if contact_line_re.match(s_line) and "|" not in s_line:
            # Skip structured form blocks where previous non-empty line is also a short "字段：值" line
            prev_is_field = False
            for pi in range(idx - 1, -1, -1):
                ps = lines[pi].strip()
                if ps:
                    prev_is_field = bool(re.match(r"^[\u4e00-\u9fff]{2,8}[：:]", ps))
                    break
            if not prev_is_field:
                next_nonempty = [lines[ni].strip() for ni in range(idx + 1, len(lines)) if lines[ni].strip()]
                if next_nonempty:
                    ns_line = next_nonempty[0]
                    if (
                        (
                            (len(ns_line) >= 16 and "。" in ns_line)
                            or bool(re.match(r"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+\.(?!\d))", ns_line))
                        )
                        and not contact_ok_next_re.match(ns_line)
                        and not date_re.match(ns_line)
                    ):
                        findings.append(
                            Finding(
                                path=path_label,
                                line=idx + 1,
                                severity="medium",
                                label="mid-body-contact-line",
                                match=s_line[:40],
                                excerpt="“联系人”行夹在两段正文中间，宜移至正文末或作为附注置于成文日期下方。",
                            )
                        )
        if draft_status_body_re.match(s_line):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="body-draft-status-leak",
                    match=s_line[:40],
                    excerpt="正式文稿正文不应夹带“本稿为征求意见稿……待会签”等起草说明，应删去或另附起草说明。",
                )
            )
        if (idx in first_two_idx and leading_meta_re.match(s_line)) or (
            idx in last_tail_idx and trailing_meta_re.match(s_line)
        ):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="draft-meta-leak",
                    match=s_line[:40],
                    excerpt="正式成稿首尾不应夹带字数核算、改稿过程或补条交差说明，应直接输出纯净正文。",
                )
            )
    return findings


def calendar_and_pct_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """零误报数学级检测：无效公历日期（如2月29日非闰年、4/6/9/11月31日）与精确差值型百分点误用。"""

    findings: list[Finding] = []
    full_date_re = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日")
    full_date_wd_re = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日[ \t]{0,2}[（(]?[ \t]{0,2}(?:星期|周)([一二三四五六日天])[ \t]{0,2}[）)]?")
    wd_map = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
    wd_names = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
    md_only_re = re.compile(r"(?<!\d)(?<!年)(\d{1,2})月(\d{1,2})日")
    pct_diff_re = re.compile(
        r"(?:由|从)[^。！？；;\n]{0,14}?(\d+(?:\.\d+)?)\s*[%％]"
        r"[^。！？；;\n]{0,14}?(?:提高|提升|增长|增加|上升|下降|降低|回落)(?:至|到)\s*(\d+(?:\.\d+)?)\s*[%％]"
        r"[^。！？；;\n]{0,20}?(?:提高|提升|增长|增加|上升|下降|降低|减少|回落)(?:了)?\s*(\d+(?:\.\d+)?)\s*[%％]"
    )
    rate_cmp_pct_re = re.compile(
        r"(?:完成率|达标率|合格率|办结率|销号率|占比|比重)[^，。；\n]{0,12}比[^，。；\n]{1,10}?(?:同比|环比)?(?:增长|提高|提升|下降|降低|高|低)\s*(\d+(?:\.\d+)?)\s*[%％](?!点)"
    )
    for idx, line in enumerate(source.lines_to_scan):
        if not line.strip():
            continue
        quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
        masked = _mask_non_prose_spans(line, quoted)
        checked_spans: list[tuple[int, int]] = []
        for m in full_date_re.finditer(masked):
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            checked_spans.append((m.start(), m.end()))
            if not (1900 <= y <= 2100):
                continue
            bad = mo < 1 or mo > 12 or d < 1 or d > calendar.monthrange(y, mo)[1]
            if bad:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="high",
                        label="invalid-calendar-date",
                        match=m.group(0),
                        excerpt=f"无效日历日期“{m.group(0)}”（当月无该日或非闰年无2月29日）；请对照实际日历核正。",
                    )
                )
        for m in full_date_wd_re.finditer(masked):
            y, mo, d, wd_ch = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
            if not (1900 <= y <= 2100):
                continue
            dt = _safe_date(y, mo, d)
            if dt is not None and dt.weekday() != wd_map[wd_ch]:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="high",
                        label="date-weekday-mismatch",
                        match=m.group(0),
                        excerpt=f"日期与星期不符：“{y}年{mo}月{d}日”实际为{wd_names[dt.weekday()]}，非“星期{wd_ch}”；请对照日历核正。",
                    )
                )
        for m in md_only_re.finditer(masked):
            if any(s <= m.start() and m.end() <= e for s, e in checked_spans):
                continue
            mo, d = int(m.group(1)), int(m.group(2))
            if (mo in (4, 6, 9, 11) and d >= 31) or (mo == 2 and d >= 30) or d >= 32 or mo > 12 or mo == 0 or d == 0:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="high",
                        label="invalid-calendar-date",
                        match=m.group(0),
                        excerpt=f"无效日历日期“{m.group(0)}”（当月无该日）；请对照实际日历核正。",
                    )
                )
        for m in pct_diff_re.finditer(masked):
            a, b, c = float(m.group(1)), float(m.group(2)), float(m.group(3))
            diff = abs(b - a)
            rel = (diff / a * 100.0) if a > 0 else -1.0
            if diff >= 0.1 and abs(diff - c) <= 0.15 and (rel < 0 or abs(rel - c) >= 0.5):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx + 1,
                        severity="medium",
                        label="pct-vs-pp-misuse",
                        match=m.group(0)[:48],
                        excerpt=f"百分数之差（{a:g}%至{b:g}%）应表述为“{c:g}个百分点”，而非“{c:g}%”。",
                    )
                )
        for m in rate_cmp_pct_re.finditer(masked):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    severity="medium",
                    label="pct-vs-pp-misuse",
                    match=m.group(0)[:48],
                    excerpt=f"比率/占比横向或纵向比较差值一般应表述为“{m.group(1)}个百分点”，且横向跨地区对比不宜混用“同比”，请核实。",
                )
            )
    return findings


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        if 1900 <= y <= 2100:
            return date(y, m, d)
    except ValueError:
        return None
    return None


def _count_weekdays_inclusive(start: date, end: date) -> int:
    if end < start:
        return -1
    days = 0
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            days += 1
        cur += timedelta(days=1)
    return days


def _find_signoff_date(lines: list[str]) -> tuple[int, date] | None:
    """定位文末独立成行的成文日期（忽略附注与抄送行）。"""
    date_line_re = re.compile(r"^\s*(20\d{2})年(\d{1,2})月(\d{1,2})日\s*$")
    non_empty = [(idx, l.strip()) for idx, l in enumerate(lines) if l.strip()]
    for idx, text in reversed(non_empty[-10:]):
        m = date_line_re.match(text)
        if m:
            dt = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if dt is not None:
                return idx + 1, dt
    return None


def arithmetic_deadline_and_authority_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """高精度确定性硬逻辑核查：算账冲突、截止日早于落款日、任前公示不足5工作日、平级试用期、越权吊销执照及同段状态自相矛盾。"""

    findings: list[Finding] = []
    lines = source.lines_to_scan
    full_text = "\n".join(lines)

    # 1. 算账一致性核查（A: 总数+其中/中分项；B: 数量×单价=合计；C: 分项之和+合计；D: 完成数/总数=完成率%）
    units_pat = r"(?:亿元|万元|元|万人|人|名|项|个|座|户|家|台|套|条|亩|公里|处|件|辆|间|批|张)"
    num_approx_guard_re = re.compile(r"(?:以上|以下|约\d|左右|(?<!\d)\d{1,16}(?:\.\d{1,6})?多|(?<!\d)\d{1,16}(?:\.\d{1,6})?余|近\d|不低于|不超过|超过\d|超\d|至少\d)")
    qty_price_guard_re = re.compile(r"(?:约\d|左右|含税|另含|运费|折扣|优惠|核减|扣减)")
    partial_guard_re = re.compile(r"(?:等[，,。；;\s]|等\d|以上|以下|约\d|左右|(?<!\d)\d{1,16}(?:\.\d{1,6})?余|含\d|包括|不限于|超过\d|各\d|分别占|占比|同比增长|环比|较上年|分别增长|突破)")
    qty_item_re = re.compile(rf"(?<!\d)(\d{{1,16}}(?:\.\d{{1,6}})?)[ \t]{{0,4}}({units_pat})")
    total_where_re = re.compile(
        rf"(?<!\d)(\d{{1,16}}(?:\.\d{{1,6}})?)[ \t]{{0,4}}({units_pat})([^。！？；;\n]{{0,18}}?(?:[，,：:][ \t]{{0,4}}其中|中[，,：:])[^。！？\n]{{4,180}})"
    )
    qty_price_re = re.compile(
        r"(?<!\d)(\d{1,16}(?:\.\d{1,6})?)[ \t]{0,4}(台|套|件|辆|部|个|座|间|条|箱|批|名|人|亩|平方米|平米)"
        r"[^。！？；;\n]{0,30}?单价(?:为|约)?[ \t]{0,4}(\d{1,16}(?:\.\d{1,6})?)[ \t]{0,4}(万元|元)[ \t]{0,2}/[ \t]{0,2}\2"
        r"[^。！？；;\n]{0,30}?(?:合计|总计|共需|共计|总价|购置费|经费|费用|金额)(?:为|合计|共计)?[ \t]{0,4}(\d{1,16}(?:\.\d{1,6})?)[ \t]{0,4}(万元|元)"
    )
    rate_check_re = re.compile(
        r"(?:(?:共|总计|合计|交办|反馈|计划)[^，。；：\n]{0,12}?(\d+)\s*(项|个|户|家|座|处|件|条)|"
        r"(?<![\d已完成已整改已销号已办结已完工])(\d+)\s*(项|个|户|家|座|处|件|条)(?=(?:督查|交办|排查|抽查|重点|计划|改造|隐患)))"
        r"([^。！？\n]{0,36}?)(?:已完成|已销号|已整改|已办结|已完工|实际开放|仅完工)\s*(\d+)\s*(?:\2|\4)"
        r"[^。！？\n]{0,18}?(?:完成率|销号率|办结率|达标率|占比|进度)(?:为|达)?\s*(\d+(?:\.\d+)?)\s*[%％]"
    )
    items_then_total_re = re.compile(
        rf"([^。！？；;\n]{{4,140}}?)[，,]\s*(?:合计|共计|总计)(?:为)?\s*(\d+(?:\.\d+)?)\s*({units_pat})"
    )

    # 2. 未来行动截止日早于文末成文日期
    signoff_info = _find_signoff_date(lines)
    signoff_date = signoff_info[1] if signoff_info else None
    future_deadline_re = re.compile(
        r"(?:请|须|务必|务于|须于|应于|请于|请务于|请在)[^。！？；;\n]{0,14}?"
        r"(20\d{2})年(\d{1,2})月(\d{1,2})日[^。！？；;\n]{0,16}?"
        r"(?:前|之前|以前)[^。！？；;\n]{0,26}?(?:反馈|报送|提交|上报|回复|送达|报名|完成|汇总|寄出|交回|上传|发至|报我|反映|提出|申辩)"
    )
    past_tense_guard_re = re.compile(r"(?:已于|已完成|此前|原定|截至|补报|已报)")

    # 3. 任前公示不足法定 5 个工作日
    pub_range_re = re.compile(
        r"(20\d{2})年(\d{1,2})月(\d{1,2})日\s*(?:至|到|—|-|~)\s*(?:(20\d{2})年)?(?:(\d{1,2})月)?(\d{1,2})日"
    )
    pub_short_num_re = re.compile(r"任前公示[^。！？；;\n]{0,16}?(?:仅|为|共|期限|时长|期)?\s*(?<![\d月])([1-4])\s*(?:个工作日|天|日)(?!至|到|—|-|~)")

    # 4. 平级转任误设试用期
    same_level_re = re.compile(r"(?:平级转任|同级转任|平级调任|同级调整)")
    no_probation_re = re.compile(
        r"(?:不(?:设|新设|另设|另行设|再设|重复设|实行|再实行)(?:置)?|无|无需|免予)[^，。；\n]{0,4}试用期"
        r"|(?:原任职?|此前|先前|之前)?试用期(?:已满|满|期满|考核合格|结束|届满)"
    )
    enterprise_only_re = re.compile(r"(?:集团|公司|有限公司|股份|企业|厂|矿|银行|分行|支行)")
    party_gov_organ_re = re.compile(r"(?:市委|省委|区委|县委|党委|党组|人民政府|市政府|省政府|区政府|县政府|组织部|人事处|机关|厅|局|委|办公厅|办公室|市委办|市政府办|区委办|区政府办|县委办|县政府办|党办|政办)")
    is_enterprise_internal_doc = bool(enterprise_only_re.search(full_text[:300])) and not bool(
        party_gov_organ_re.search(full_text[:300])
    )
    is_renmian_publicity_doc = ("任前公示" in full_text or "任职公示" in full_text)

    # 5. 非市场监管/立法机关规范性文件擅设“吊销营业执照”
    non_amr_dept_re = re.compile(
        r"(?:体育|教育|文旅|文化和旅游|住建|住房和城乡建设|农业农村|水利|水务|卫健|卫生健康|交通|交通运输|民政|人社|人力资源和社会保障|商务|工信|工业和信息化|林业|园林|城管|城市管理|生态环境)(?:局|委|厅|办)"
    )
    amr_or_law_re = re.compile(r"(?:市场监管|市场监督管理|工商|人民代表大会|人大常委会|国务院令|移交市场监管|由市场监管)")

    # 6. 同段状态自相矛盾（未完/未开工/未评审/搜救/试运行 vs 全部销号/全面竣工/全面结束/正式竣工验收）
    pending_cue_re = re.compile(
        r"(?:(?:尚在|仍在|正在|尚未)(?:制定|编制|推进|改造|整改|施工|搜救|核查|开展|办理|研究)|"
        r"尚未完成(?:财政投资评审|审批|立项|招标|验收)|"
        r"预计(?:将于)?[^，。；\n]{0,10}开工|"
        r"仍有\s*\d+[^，。；\n]{0,16}(?:尚在|仍在|尚未|正在|未完成|失联))"
    )
    all_done_re = re.compile(
        r"(?:已全部完成整改销号|已全部整改销号|已全部完成|已全部办结|已全面结束|已全部整改到位|已全面竣工|已全面完成正式竣工验收)"
    )
    trial_unchecked_re = re.compile(
        r"(?:(?:局部|尚处于|仍处于)?试运行(?:阶段)?|"
        r"(?:压力测试|等保测评|安全测评|消防验收|专项验收)[^，。；\n]{0,8}尚未开展|"
        r"经(?:承建方|施工方|施工单位|开发商)自查)"
    )
    formal_accept_re = re.compile(r"(?:已通过正式竣工验收|已通过正式验收|已完成正式竣工验收|已全面完成正式竣工验收)")

    is_non_amr_doc = bool(non_amr_dept_re.search(full_text[:300]) or non_amr_dept_re.search(full_text[-200:])) and not bool(
        amr_or_law_re.search(full_text[:300])
    )

    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
        masked = _mask_non_prose_spans(line, quoted)
        line_no = idx + 1

        # 1A: 总数 + 其中/中分项
        for m in total_where_re.finditer(masked):
            head_ctx = masked[max(0, m.start() - 12) : m.start() + 14]
            if num_approx_guard_re.search(head_ctx):
                continue
            total_val = float(m.group(1))
            total_unit = m.group(2)
            tail = m.group(3)
            # 排除“在选定的3个试点社区中，新建养老站5个、托育点4个”类范围容器基数
            if re.search(r"中[，,：:]", tail) and "其中" not in tail and re.search(r"(?:在|对|从|于)[^，。；\n]{0,12}$", masked[max(0, m.start() - 14) : m.start()]):
                continue
            # 只截取“其中”或“中，”之后的明细子句（止于下一句号/分号，且遇独立进度/状态转换子句截断）
            sub_m = re.search(r"(?:[，,：:]\s*其中|中[，,：:])([^。！？；;\n]{4,160})", tail)
            if not sub_m:
                continue
            raw_sub = sub_m.group(1)
            split_parts = re.split(
                r"[，,]\s*(?:已(?:完成|整改|办结|销号|完工|建成|解决|投运|处置)|目前|另有|其余|"
                r"(?:[两三四五六七八九十\d]+项|上述|以上)?(?:合计|共计)|"
                r"(?:项目|上述|该项)?(?:总?投资|预算|资金|经费)(?:以|由|拟|按|经)|"
                r"以(?:财政|评审|终审|最终|审计|决算)|拟(?:申请|从|安排|争取|统筹|由)|"
                r"较(?:原|上年|去年|前期)|占(?:总|全市|全省|全部))",
                raw_sub,
                maxsplit=1,
            )
            was_truncated = len(split_parts) > 1
            breakdown = split_parts[0]
            if partial_guard_re.search(breakdown) or "其中" in breakdown:
                continue
            # 剔除括号内二级子项细分（如“财政资金600万元（省级补助400万元、市级配套200万元）”），避免父子项重复累加
            breakdown_flat = re.sub(r"[（(][^（）()\n]{1,48}[）)]", "", breakdown)
            currency_units = ("亿元", "万元", "元")

            def _extract_vals_for_total(seg_text: str) -> list[float]:
                if total_unit in currency_units:
                    _, _, t_scale = _normalize_table_unit_val(total_val, total_unit)
                    return [
                        _normalize_table_unit_val(float(v), u)[0] / t_scale
                        for v, u in qty_item_re.findall(seg_text)
                        if u in currency_units
                    ]
                return [float(v) for v, u in qty_item_re.findall(seg_text) if u == total_unit]

            extracted_vals = _extract_vals_for_total(breakdown_flat)
            if len(extracted_vals) < 2:
                continue
            subtotal = sum(extracted_vals)
            tol = max(0.05, 0.005 * total_val)
            # 若逗号前明细子句之和已恰好等于总数，且后续分句属说明/重申口径而非并列分项，不误报超额
            if subtotal > total_val + tol and re.search(r"[，,]", breakdown_flat):
                clauses = [c.strip() for c in re.split(r"[，,]", breakdown_flat) if c.strip()]
                commentary_cue_re = re.compile(
                    r"(?:为准|申请|安排|拨付|统筹|核减|压减|调减|结余|评审|审定|概算|预算|投资|占|较|拟|由|按|经|以|已|应|须|将)"
                )
                prefix_matched = False
                acc_vals: list[float] = []
                for c_idx in range(len(clauses) - 1):
                    acc_vals.extend(_extract_vals_for_total(clauses[c_idx]))
                    if len(acc_vals) >= 2 and abs(sum(acc_vals) - total_val) <= tol:
                        rest_clause = "，".join(clauses[c_idx + 1 :])
                        rest_vals = _extract_vals_for_total(rest_clause)
                        restates_total = any(abs(rv - total_val) <= tol for rv in rest_vals)
                        if restates_total or commentary_cue_re.search(rest_clause):
                            prefix_matched = True
                            break
                if prefix_matched:
                    continue
            # 仅显式穷尽表述（分别/构成/其余/全部为等）且未被截断“其余/另有”子句时才检查 subtotal < total_val
            is_exhaustive = (not was_truncated) and bool(re.search(r"(?:分别|具体为|其余|剩余|构成|共分|分为|全部为|依次为)", breakdown_flat))
            if subtotal > total_val + tol or (is_exhaustive and subtotal < total_val - tol):
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity="high",
                        label="math-sum-conflict",
                        match=m.group(0)[:56],
                        excerpt=f"分项之和（{subtotal:g}{total_unit}）与总计（{total_val:g}{total_unit}）不符，请复核算账口径。",
                    )
                )

        # 1B: 数量 × 单价 ≠ 合计
        for m in qty_price_re.finditer(masked):
            if qty_price_guard_re.search(m.group(0)):
                continue
            qty = float(m.group(1))
            uprice = float(m.group(3)) * (10000.0 if m.group(4) == "万元" else 1.0)
            stated = float(m.group(5)) * (10000.0 if m.group(6) == "万元" else 1.0)
            expected = qty * uprice
            if expected > 0 and abs(expected - stated) > max(0.02 * expected, 1.0):
                exp_disp = f"{expected / 10000.0:g}万元" if m.group(6) == "万元" else f"{expected:g}元"
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity="high",
                        label="math-sum-conflict",
                        match=m.group(0)[:56],
                        excerpt=f"数量×单价应为 {exp_disp}，与文中合计 {m.group(5)}{m.group(6)} 不符，请复核计算。",
                    )
                )

        # 1C: 完成数 / 总数 ≠ 完成率%（排除投资完成率/按期办结率等异口径比率；跨冒号或存在更近同单位分母时取最近局部基数）
        diff_rate_guard_re = re.compile(
            r"(?:投资|资金|预算|经费|产值|营收|收益|按期|按时|及时|满意|合格|优良|抽检|覆盖)(?:完成率|办结率|达标率|销号率|进度|占比)"
        )
        for m in rate_check_re.finditer(masked):
            if diff_rate_guard_re.search(m.group(0)):
                continue
            tot_n = int(m.group(1) or m.group(3))
            unit_u = m.group(2) or m.group(4)
            between = m.group(5) or ""
            part_n = int(m.group(6))
            stated_pct = float(m.group(7))
            closer_denoms = re.findall(rf"(?<!\d)(\d+)\s*{re.escape(unit_u)}", between)
            if closer_denoms:
                tot_n = int(closer_denoms[-1])
            elif "：" in between or ":" in between:
                continue
            if tot_n > 0 and 0 < part_n <= tot_n:
                exp_pct = part_n / tot_n * 100.0
                if abs(exp_pct - stated_pct) > 1.0:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_no,
                            severity="high",
                            label="math-sum-conflict",
                            match=m.group(0)[:56],
                            excerpt=f"{part_n}/{tot_n} 实际占比约 {exp_pct:.1f}%，与文中“{stated_pct:g}%”不符，请核对分母与比例。",
                        )
                    )

        # 1D: 同句前项之和 + 合计/总计（排除每组乘法、核减扣减及前导摸排总数子句）
        deduct_or_mul_re = re.compile(r"(?:每(?:组|人|户|家|台|批|次|日|月|年)|各组|核减|扣减|扣除|减去|收回|退回|压减|调减|结余)")
        lead_base_split_re = re.compile(r"(?:针对|围绕|对|摸排的|排查的|发现的|拟对)[^，,。；;\n]{1,24}[，,]")
        for m in items_then_total_re.finditer(masked):
            prefix = m.group(1)
            if "其中" in prefix or num_approx_guard_re.search(m.group(0)) or partial_guard_re.search(prefix):
                continue
            if deduct_or_mul_re.search(prefix):
                continue
            if "单价" in prefix or "/" in prefix:
                continue
            # 若句首是“针对摸排的20处积水点，实施清淤12处、改造8处”，剥离前导基数子句再求分项和
            m_lead = lead_base_split_re.match(prefix.strip())
            if m_lead:
                prefix = prefix.strip()[m_lead.end() :]
            prefix_flat = re.sub(r"[（(][^（）()\n]{1,48}[）)]", "", prefix)
            total_val = float(m.group(2))
            total_unit = m.group(3)
            # 同义量词归一（人/名视作同单位）；金额支持万元/元混合归一
            if total_unit in ("亿元", "万元", "元"):
                _, _, tot_scale = _normalize_table_unit_val(total_val, total_unit)
                items = [
                    _normalize_table_unit_val(float(v), u)[0] / tot_scale
                    for v, u in qty_item_re.findall(prefix_flat)
                    if u in ("亿元", "万元", "元")
                ]
            else:
                compat = {"人", "名"} if total_unit in ("人", "名") else {total_unit}
                items = [float(v) for v, u in qty_item_re.findall(prefix_flat) if u in compat]
            if len(items) >= 2:
                subtotal = sum(items)
                tol = max(0.05, 0.005 * total_val)
                if abs(subtotal - total_val) > tol and (subtotal > total_val + tol or re.search(r"[、和及]|另加", prefix)):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_no,
                            severity="high",
                            label="math-sum-conflict",
                            match=m.group(0)[-56:],
                            excerpt=f"前文分项之和（{subtotal:g}{total_unit}）与合计（{total_val:g}{total_unit}）不符，请复核。",
                        )
                    )

        # 2. 截止/反馈日早于成文日期（仅对表格行或当前截止日所在分句的“已完成/已办结”历史记录豁免，不致盲同段后续新限期）
        if signoff_date is not None:
            _completed_task_re = re.compile(r"已完成|已办结|已报送|已销号|已通过|已验收|已竣工|已落实|已归档|已按期")
            is_table_row = masked.lstrip().startswith("|") or ("\t" in masked)
            prev_deadline_ref_re = re.compile(r"(?:按照|根据|依|按)?(?:此前|原定)(?:通知|文件|要求|安排|计划)?[^。！？；;\n]{0,16}$")
            for m in future_deadline_re.finditer(masked):
                if past_tense_guard_re.search(m.group(0)):
                    continue
                if prev_deadline_ref_re.search(masked[max(0, m.start() - 28) : m.start()]):
                    continue
                if is_table_row:
                    if _completed_task_re.search(masked):
                        continue
                else:
                    c_start = max((masked.rfind(ch, 0, m.start()) for ch in "。；;！？!，,\n"), default=-1) + 1
                    c_end_candidates = [masked.find(ch, m.end()) for ch in "。；;！？!，,\n"]
                    c_end_valid = [pos for pos in c_end_candidates if pos != -1]
                    c_end = min(c_end_valid) if c_end_valid else len(masked)
                    local_clause = masked[c_start:c_end]
                    if _completed_task_re.search(local_clause):
                        continue
                    # Also handle "于11月1日前报送的清单，已按期办结" (only when local_clause itself is NOT an imperative mandate like "请…于…前报送")
                    sent_end_valid = [masked.find(ch, m.end()) for ch in "。；;！？!\n" if masked.find(ch, m.end()) != -1]
                    sent_end = min(sent_end_valid) if sent_end_valid else len(masked)
                    after_seg = masked[m.end() : min(sent_end, m.end() + 20)]
                    if (
                        not re.search(r"请|须|应|务必", local_clause)
                        and _completed_task_re.search(after_seg)
                        and not re.search(r"请|须|应|务必|于\s*\d", after_seg)
                    ):
                        continue
                dl = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                if dl is not None and dl < signoff_date:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_no,
                            severity="high",
                            label="deadline-before-signoff",
                            match=m.group(0)[:48],
                            excerpt=f"要求反馈/报送截止日期（{dl.year}年{dl.month}月{dl.day}日）早于文末成文日期（{signoff_date.year}年{signoff_date.month}月{signoff_date.day}日），请核正。",
                        )
                    )

        # 3. 任前公示不足法定 5 个工作日（企业内部任免不误拦；识别国庆等法定长假并防调休工作日误阻断）
        if (
            "任前公示" in masked
            or "任职公示" in masked
            or (is_renmian_publicity_doc and "公示" in masked)
        ) and not is_enterprise_internal_doc:
            flagged_pub = False
            has_valid_pub_range = False
            for m in pub_range_re.finditer(masked):
                y1, mo1, d1 = int(m.group(1)), int(m.group(2)), int(m.group(3))
                y2 = int(m.group(4)) if m.group(4) else y1
                mo2 = int(m.group(5)) if m.group(5) else mo1
                d2 = int(m.group(6))
                dt1, dt2 = _safe_date(y1, mo1, d1), _safe_date(y2, mo2, d2)
                if dt1 and dt2:
                    cal_days = (dt2 - dt1).days + 1
                    wd = _count_weekdays_inclusive(dt1, dt2)
                    in_national_day = (dt1.month == 10 and dt2.month == 10 and dt1.day >= 1 and dt2.day <= 7)
                    if in_national_day or (0 < cal_days < 5):
                        findings.append(
                            Finding(
                                path=path_label,
                                line=line_no,
                                severity="high",
                                label="renmian-publicity-short",
                                match=m.group(0),
                                excerpt=(
                                    f"任前公示期（{m.group(0)}）处于法定国庆假期内，不满足法定不少于 5 个工作日的硬性要求。"
                                    if in_national_day
                                    else f"任前公示期（{m.group(0)}）仅 {cal_days} 个自然日，必然未满法定不少于 5 个工作日的硬性要求。"
                                ),
                            )
                        )
                        flagged_pub = True
                    elif wd >= 5:
                        has_valid_pub_range = True
                    elif 0 <= wd < 5:
                        findings.append(
                            Finding(
                                path=path_label,
                                line=line_no,
                                severity="medium",
                                label="renmian-publicity-short",
                                match=m.group(0),
                                excerpt=f"任前公示期（{m.group(0)}）按常规周一至周五计仅 {wd} 天，如含法定调休工作日请按当年节假日安排核实是否满 5 个工作日。",
                            )
                        )
                        flagged_pub = True
            if not flagged_pub and not has_valid_pub_range:
                m_sn = pub_short_num_re.search(masked)
                if m_sn:
                    c_start = max(masked.rfind(ch, 0, m_sn.start()) for ch in "，,。！？；;") + 1
                    c_ends = [masked.find(ch, m_sn.end()) for ch in "，,。！？；;"]
                    c_end = min((p for p in c_ends if p != -1), default=len(masked))
                    local_pub_clause = masked[c_start:c_end]
                    if "不少于" not in local_pub_clause and not re.search(r"(?:[5-9]|\d{2,})\s*个工作日", local_pub_clause):
                        findings.append(
                            Finding(
                                path=path_label,
                                line=line_no,
                                severity="high",
                                label="renmian-publicity-short",
                                match=m_sn.group(0),
                                excerpt="干部任前公示期不少于 5 个工作日，请核查公示时长是否合规。",
                            )
                        )

        # 4. 平级转任误设试用期（排除顿号并列分述不同人员情形，如“甲同志的试用期、乙同志的平级转任”）
        for sent in re.split(r"[。！？；;]", masked):
            if same_level_re.search(sent) and "试用期" in sent and not no_probation_re.search(sent):
                if re.search(r"试用期[^、。；;]{0,6}、[^。；;]{0,12}平级转任|平级转任[^、。；;]{0,6}、[^。；;]{0,12}试用期", sent):
                    continue
                if re.search(r"(?:均|皆|分别)?符合(?:有关)?规定", sent):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity="high",
                        label="same-level-probation",
                        match=sent.strip()[:48],
                        excerpt="平级转任同类同级领导职务依法不设任职试用期，请核查“平级转任”与“试用期”表述是否冲突。",
                    )
                )

        # 5. 非市场监管部门规范性文件擅设吊销营业执照（依法援引上位法律/行政法规不误拦）
        if (
            is_non_amr_doc
            and "吊销" in masked
            and "营业执照" in masked
            and not amr_or_law_re.search(masked)
            and not re.search(r"(?:依照|依据|按照)《[^》\n]{2,32}(?:法|条例|规定)》", line)
        ):
            m_ov = re.search(r"[^。！？；;\n]{0,24}吊销(?:其)?营业执照", masked)
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    severity="high",
                    label="overreach-penalty-clause",
                    match=(m_ov.group(0) if m_ov else "吊销营业执照")[:48],
                    excerpt="吊销营业执照属市场监管部门法定职权且须有法律/行政法规依据，普通部门规范性文件无权擅设。",
                )
            )

        # 6. 同段状态自相矛盾（排除分期/跨期显式对照，如“一期已竣工，二期预计开工”）
        if not re.search(
            r"除[^。；\n]{0,20}(?:外|以外)|一期[^。\n]{0,20}二期|上季度[^。\n]{0,30}本季度|首批[^。\n]{0,20}二批|前阶段[^。\n]{0,20}现阶段|同时[，,]?(?:本季度|新发现|新增)",
            masked,
        ):
            m_pend = pending_cue_re.search(masked)
            m_done = all_done_re.search(masked)
            if m_pend and m_done:
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity="high",
                        label="status-self-contradiction",
                        match=masked[min(m_pend.start(), m_done.start()):max(m_pend.end(), m_done.end())][:56],
                        excerpt=f"同段既称“{m_pend.group(0)}”又断定“{m_done.group(0)}”，状态自相矛盾，请核实口径。",
                    )
                )
            m_trial = trial_unchecked_re.search(masked)
            m_acc = formal_accept_re.search(masked)
            if m_trial and m_acc:
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity="high",
                        label="status-self-contradiction",
                        match=masked[min(m_trial.start(), m_acc.start()):max(m_trial.end(), m_acc.end())][:56],
                        excerpt=f"同段既称“{m_trial.group(0)}”又宣称“{m_acc.group(0)}”，阶段状态越级矛盾，请核实。",
                    )
                )

    findings.extend(_markdown_table_arithmetic_findings(path_label, lines))
    findings.extend(cross_paragraph_data_conflict_findings(path_label, source))
    return findings


def _is_md_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells = s.split("|")
    return len(cells) >= 2 and all(
        (c := cell.strip().strip(":")) != "" and set(c) == {"-"} for cell in cells
    )
_TABLE_SUMMARY_LABEL_RE = re.compile(
    r"^(?:合计|总计|总计金额|费用合计|经费合计|预算合计|金额合计|[^。\n]{0,10}小计|汇总)(?:[（(][^）)\n]{1,12}[）)])?$"
)
_TABLE_SUBTOTAL_LABEL_RE = re.compile(r"^[^。\n]{0,10}小计(?:[（(][^）)\n]{1,12}[）)])?$")
_TABLE_SUBDETAIL_LABEL_RE = re.compile(r"^(?:其中|含|——\s*其中|-\s*其中|[（(]其中)")
_TABLE_PARTIAL_LABEL_RE = re.compile(r"(?:等$|其他未列|示例|仅列|部分|其余略)")
_TABLE_NON_ADDITIVE_HDR_RE = re.compile(
    r"(?:序号|编号|代码|年份|年度|日期|时间|占比|比例|比重|百分比|[\u4e00-\u9fff]率|增速|增幅|"
    r"[（(]\s*[%％]\s*[）)]|[（(][^）)\n]{0,16}[/／][^）)\n]{0,16}[）)]|[（(](?:单位[：:]\s*)?每[^）)\n]{1,12}[）)]|"
    r"同比|环比|单价|均价|平均|均值|人均|户均|场均|案均|亩均|日均|月均|年均|车均|生均|师均|床均|店均|企均|"
    r"每(?:人|户|家|亩|场|案|车|生|师|床|店|企|台|套|件|次|日|天|月|年|吨|公里|平方米|㎡|位|名|项|个)|"
    r"强度|密度|PUE|单位(?:面积|能耗|成本|造价)|标准|得分|评分|分值|指数|系数|排名|名次|等级|"
    r"电话|手机号|备注|说明|负责人|型号|规格|来源|状态|进度)"
)
_TABLE_UNIT_LINE_RE = re.compile(r"^\s*[（(]?单位[：:]\s*([^。！？\n]{1,24}?)[）)]?\s*$")
_TABLE_PARENT_TIER_RE = re.compile(r"^[一二三四五六七八九十]+、")
_TABLE_CHILD_TIER_RE = re.compile(r"^(?:\d+[.、]|（[一二三四五六七八九十]+）|\(\d+\))")
_TABLE_QTY_HDR_RE = re.compile(r"(?:^数量$|数量[（(]|采购数量|拟购数量|件数|台数|套数|人数|购置数量)")
_TABLE_PRICE_HDR_RE = re.compile(r"(?:单价|单位造价|单位成本|(?:补助|补贴|资助|奖励|收费)标准)")
_TABLE_PRICE_GUARD_HDR_RE = re.compile(r"(?:均价|最高|最低|限价|区间|参考|指导)")
_TABLE_AMT_HDR_RE = re.compile(r"(?:金额|总价|预算|费用|经费|小计|合计|测算金额|投资额|总金额)")
_TABLE_AMT_GUARD_HDR_RE = re.compile(r"(?:折后|差额|核减|自筹|补贴|补助|拨款|配套)")
_TABLE_EXTRA_FACTOR_HDR_RE = re.compile(
    r"(?:天数|月数|年数|期数|课时|小时|次|折扣|系数|税率|比例|补贴率|补助率|人天|人月|面积|重量|里程|时长)"
)
_TABLE_COUNT_HDR_HINT_RE = re.compile(
    r"(?:数量|人数|金额|费用|经费|预算|合计|总计|小计|条数|件数|个数|台数|套数|项数|家数|户数|座数|辆|库容|面积|投资)"
)
_TABLE_CELL_NUM_RE = re.compile(
    r"^([+-]?)[￥¥]?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\s*"
    r"(亿元|万元|元|万人|人|名|项|个|座|户|家|台|套|条|亩|公里|处|件|辆|间|批|张|次|万吨|吨|万千瓦|千瓦|平方米|平米|P|T|GB|TB)?$"
)
_TABLE_ZERO_PLACEHOLDER_RE = re.compile(r"^(?:—+|--|-|无|/|／|暂无)$")
_TABLE_HDR_UNIT_RE = re.compile(
    r"[（(]\s*(亿元|万元|元|万人|人|名|项|个|座|户|家|台|套|条|亩|公里|处|件|辆|间|批|张|次|万吨|吨|万千瓦|千瓦|平方米|平米)\s*(?:/[^）)]*)?[）)]"
)
_TABLE_APPROX_CHAR_RE = re.compile(r"[%％~～±约左右余超含第年日月倍]|以上|以下|待定|按实")
_TABLE_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")


def _clean_table_cell(raw: str) -> str:
    text = _TABLE_BOLD_RE.sub(r"\1", raw or "")
    return re.sub(r"[\s\u3000]+", " ", text).strip()


def _extract_table_header_unit(header: str) -> str:
    m = _TABLE_HDR_UNIT_RE.search(header)
    return m.group(1) if m else ""


def _parse_table_number(raw_cell: str, header: str, header_unit: str) -> tuple[str, float, str]:
    cleaned = _clean_table_cell(raw_cell)
    if not cleaned:
        return ("blank", 0.0, "")
    if _TABLE_ZERO_PLACEHOLDER_RE.match(cleaned):
        return ("zero_dash", 0.0, header_unit)
    if _TABLE_APPROX_CHAR_RE.search(cleaned):
        return ("text", 0.0, "")
    m = _TABLE_CELL_NUM_RE.match(cleaned)
    if not m:
        return ("text", 0.0, "")
    sign_s, int_part, frac_part, cell_unit = m.group(1), m.group(2), m.group(3), m.group(4) or ""
    val = float(int_part.replace(",", "") + (f".{frac_part}" if frac_part else ""))
    if sign_s == "-":
        val = -val
    eff_unit = cell_unit or header_unit
    if (
        not eff_unit
        and not sign_s
        and frac_part is None
        and "," not in int_part
        and 1900 <= val <= 2100
        and not _TABLE_COUNT_HDR_HINT_RE.search(header)
    ):
        return ("text", 0.0, "")
    return ("num", val, eff_unit)


def _normalize_table_unit_val(val: float, unit: str) -> tuple[float, str, float]:
    scale_map = {
        "亿元": (1e8, "元"),
        "万元": (1e4, "元"),
        "元": (1.0, "元"),
        "万人": (1e4, "人"),
        "人": (1.0, "人"),
        "名": (1.0, "人"),
        "万吨": (1e4, "吨"),
        "吨": (1.0, "吨"),
        "万千瓦": (1e4, "千瓦"),
        "千瓦": (1.0, "千瓦"),
    }
    if unit in scale_map:
        scale, base = scale_map[unit]
        return val * scale, base, scale
    return val, unit, 1.0


def _audit_table_rows(
    path_label: str,
    headers: list[str],
    rows: list[tuple[int, list[str]]],
    *,
    table_tag: str = "",
    table_unit: str = "",
) -> list[Finding]:
    """对单张表格执行高精度列合计（小计/合计/总计）与同行数量×单价=金额核验。"""

    findings: list[Finding] = []
    clean_headers = [_clean_table_cell(h) for h in headers]
    ncols = len(clean_headers)
    if ncols < 2 or len(rows) < 1:
        return findings

    table_unit_non_additive = bool(table_unit and ("/" in table_unit or "／" in table_unit or table_unit.startswith("每")))
    tbl_fallback_unit = ""
    if table_unit and not table_unit_non_additive:
        m_tu = _TABLE_HDR_UNIT_RE.search(f"（{table_unit}）")
        if m_tu:
            tbl_fallback_unit = m_tu.group(1)
    header_units = [
        _extract_table_header_unit(h)
        or (tbl_fallback_unit if (tbl_fallback_unit and not _TABLE_NON_ADDITIVE_HDR_RE.search(h)) else "")
        for h in clean_headers
    ]

    # A. 纵向列汇总核验（小计 / 合计 / 总计）
    detail_since_subtotal: list[list[str]] = []
    subtotal_rows: list[list[str]] = []
    all_detail_rows: list[list[str]] = []
    has_partial_row = False

    def _row_label(cells: list[str]) -> str:
        for cell in cells[:2]:
            c = _clean_table_cell(cell)
            if c and not _TABLE_CELL_NUM_RE.match(c):
                return c
        return _clean_table_cell(cells[0]) if cells else ""

    for line_no, raw_cells in rows:
        cells = list(raw_cells[:ncols]) + [""] * max(0, ncols - len(raw_cells))
        label = _row_label(cells)
        if not any(_clean_table_cell(c) for c in cells):
            continue
        if _TABLE_PARTIAL_LABEL_RE.search(label):
            has_partial_row = True
            continue
        if _TABLE_SUBDETAIL_LABEL_RE.match(label):
            continue

        if _TABLE_SUMMARY_LABEL_RE.match(label):
            is_sub = bool(_TABLE_SUBTOTAL_LABEL_RE.match(label))
            if is_sub:
                slice_rows = list(detail_since_subtotal)
                detail_since_subtotal = []
                subtotal_rows.append(cells)
            else:
                if has_partial_row:
                    continue
                if subtotal_rows:
                    slice_rows = list(subtotal_rows) + list(detail_since_subtotal)
                else:
                    slice_rows = list(all_detail_rows)

            if len(slice_rows) < 2:
                continue

            # 分层预算表防双倍累加：若明细行同时包含“一、大类”与“1./（一）子项”，仅按顶层大类行求和
            if not subtotal_rows or is_sub:
                row_labels = [_row_label(r) for r in slice_rows]
                has_parent = any(_TABLE_PARENT_TIER_RE.match(lb) for lb in row_labels)
                has_child = any(_TABLE_CHILD_TIER_RE.match(lb) for lb in row_labels)
                if has_parent and has_child:
                    parent_only = [r for r, lb in zip(slice_rows, row_labels) if _TABLE_PARENT_TIER_RE.match(lb)]
                    if len(parent_only) >= 1:
                        slice_rows = parent_only
                        if len(slice_rows) < 2:
                            continue

            for col_i in range(1, ncols):
                hdr = clean_headers[col_i]
                if _TABLE_NON_ADDITIVE_HDR_RE.search(hdr) or (table_unit_non_additive and not header_units[col_i]):
                    continue
                st_kind, st_val, st_unit = _parse_table_number(cells[col_i], hdr, header_units[col_i])
                if st_kind != "num":
                    continue
                st_norm, st_base_unit, st_scale = _normalize_table_unit_val(st_val, st_unit)

                num_count = 0
                norm_sum = 0.0
                aborted = False
                for r_cells in slice_rows:
                    c_kind, c_val, c_unit = _parse_table_number(r_cells[col_i], hdr, header_units[col_i])
                    if c_kind in ("text", "blank"):
                        aborted = True
                        break
                    if c_kind == "zero_dash":
                        continue
                    c_norm, c_base_unit, _ = _normalize_table_unit_val(c_val, c_unit)
                    if c_base_unit != st_base_unit:
                        aborted = True
                        break
                    norm_sum += c_norm
                    num_count += 1
                if aborted or num_count < 2:
                    continue

                tol = max(0.02 * st_scale, 0.005 * abs(st_norm))
                if abs(norm_sum - st_norm) > tol:
                    calc_disp = norm_sum / st_scale
                    prefix = f"{table_tag}·" if table_tag else ""
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_no,
                            severity="high",
                            label="table-sum-conflict",
                            match=f"{prefix}{label}·{hdr}（{_clean_table_cell(cells[col_i])}）"[:56],
                            excerpt=f"表格“{hdr}”列分项之和（{calc_disp:g}{st_unit}）与“{label}”行（{st_val:g}{st_unit}）不符，请复核表格算账。",
                        )
                    )
        else:
            detail_since_subtotal.append(cells)
            all_detail_rows.append(cells)

    # B. 横向同行 数量 × 单价 = 金额 核验（存在天数/折扣/比例等第三因子列时自动跳过）
    if not any(_TABLE_EXTRA_FACTOR_HDR_RE.search(h) for h in clean_headers):
        qty_cols = [i for i, h in enumerate(clean_headers) if _TABLE_QTY_HDR_RE.search(h)]
        price_cols = [
            i for i, h in enumerate(clean_headers)
            if _TABLE_PRICE_HDR_RE.search(h) and not _TABLE_PRICE_GUARD_HDR_RE.search(h)
        ]
        amt_cols = [
            i for i, h in enumerate(clean_headers)
            if _TABLE_AMT_HDR_RE.search(h) and not _TABLE_AMT_GUARD_HDR_RE.search(h)
        ]
        if len(qty_cols) == 1 and len(price_cols) == 1 and len(amt_cols) == 1:
            qc, pc, ac = qty_cols[0], price_cols[0], amt_cols[0]
            if len({qc, pc, ac}) == 3:
                for line_no, raw_cells in rows:
                    cells = list(raw_cells[:ncols]) + [""] * max(0, ncols - len(raw_cells))
                    label = _row_label(cells)
                    if not label or _TABLE_SUMMARY_LABEL_RE.match(label) or _TABLE_SUBDETAIL_LABEL_RE.match(label):
                        continue
                    q_k, q_v, q_u = _parse_table_number(cells[qc], clean_headers[qc], header_units[qc])
                    p_k, p_v, p_u = _parse_table_number(cells[pc], clean_headers[pc], header_units[pc])
                    a_k, a_v, a_u = _parse_table_number(cells[ac], clean_headers[ac], header_units[ac])
                    if q_k != "num" or p_k != "num" or a_k != "num" or q_v <= 0 or p_v <= 0 or a_v <= 0:
                        continue
                    q_norm, _, _ = _normalize_table_unit_val(q_v, q_u)
                    p_norm, p_base, _ = _normalize_table_unit_val(p_v, p_u)
                    a_norm, a_base, a_scale = _normalize_table_unit_val(a_v, a_u)
                    if p_base != a_base:
                        continue
                    expected = q_norm * p_norm
                    tol = max(0.02 * expected, 0.02 * a_scale, 1.0 if a_base == "元" else 0.02)
                    if abs(expected - a_norm) > tol:
                        exp_disp = expected / a_scale
                        prefix = f"{table_tag}·" if table_tag else ""
                        findings.append(
                            Finding(
                                path=path_label,
                                line=line_no,
                                severity="high",
                                label="table-sum-conflict",
                                match=f"{prefix}{label}（{q_v:g}{q_u}×{p_v:g}{p_u}≠{a_v:g}{a_u}）"[:56],
                                excerpt=f"表格“{label}”行数量×单价应为 {exp_disp:g}{a_u}，与“{clean_headers[ac]}”列（{a_v:g}{a_u}）不符，请复核。",
                            )
                        )

    return findings


def _split_md_pipe_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    placeholder = "\x00PIPE\x00"
    s = s.replace("\\|", placeholder)
    return [cell.replace(placeholder, "|").strip() for cell in s.split("|")]


def _markdown_table_arithmetic_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """扫描 Markdown 管道表格的列汇总与同行乘法一致性。"""

    findings: list[Finding] = []
    idx = 0
    total = len(lines)
    while idx + 1 < total:
        line = lines[idx]
        if "|" in line and _is_md_table_sep(lines[idx + 1]):
            headers = _split_md_pipe_row(line)
            if len(headers) >= 2:
                cursor = idx + 2
                rows: list[tuple[int, list[str]]] = []
                while cursor < total and "|" in lines[cursor] and not _is_md_table_sep(lines[cursor]):
                    row_cells = _split_md_pipe_row(lines[cursor])
                    rows.append((cursor + 1, row_cells))
                    cursor += 1
                tbl_unit = ""
                look_back = 0
                for prev_i in range(idx - 1, max(-1, idx - 5), -1):
                    prev_s = lines[prev_i].strip()
                    if not prev_s:
                        continue
                    look_back += 1
                    m_u = _TABLE_UNIT_LINE_RE.match(prev_s)
                    if m_u:
                        tbl_unit = m_u.group(1).strip()
                        break
                    if look_back >= 2:
                        break
                findings.extend(_audit_table_rows(path_label, headers, rows, table_unit=tbl_unit))
                idx = cursor
                continue
        idx += 1
    return findings


def _docx_cell_visible_text(tc: ElementTree.Element) -> str:
    """提取 DOCX 单元格可见文本（忽略修订删除 w:del 与隐藏文字 w:vanish）。"""

    parts: list[str] = []

    def _walk(node: ElementTree.Element) -> None:
        tag = node.tag.rsplit("}", 1)[-1]
        ns = node.tag.rsplit("}", 1)[0] + "}" if "}" in node.tag else ""
        if ns in WORD_MAIN_NAMESPACES and tag in {"del", "delText", "tbl"}:
            return
        if ns in WORD_MAIN_NAMESPACES and tag == "r" and run_is_hidden(node):
            return
        if ns in WORD_MAIN_NAMESPACES and tag == "t" and node.text:
            parts.append(node.text)
            return
        if ns in WORD_MAIN_NAMESPACES and tag == "p" and parts:
            parts.append(" ")
        for child in node:
            _walk(child)

    _walk(tc)
    return "".join(parts).strip()


def _scan_docx_tables_from_root(root: ElementTree.Element, path_label: str) -> list[Finding]:
    """扫描 word/document.xml 中的顶层 <w:tbl> 表格算账一致性（零外部依赖）。"""

    findings: list[Finding] = []
    ns = root.tag.rsplit("}", 1)[0] + "}" if "}" in root.tag else ""
    if ns not in WORD_MAIN_NAMESPACES:
        return findings
    body = root.find(f"{ns}body")
    if body is None:
        return findings

    top_tables: list[tuple[int, ElementTree.Element, str]] = []
    para_counter = 1
    recent_paras: list[str] = []

    def _collect(container: ElementTree.Element) -> None:
        nonlocal para_counter
        for child in container:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                para_counter += 1
                p_txt = "".join(t.text or "" for t in child.iter(f"{ns}t")).strip()
                if p_txt:
                    recent_paras.append(p_txt)
                    if len(recent_paras) > 2:
                        del recent_paras[:-2]
            elif tag == "tbl":
                t_unit = ""
                for p_prev in reversed(recent_paras):
                    m_u = _TABLE_UNIT_LINE_RE.match(p_prev)
                    if m_u:
                        t_unit = m_u.group(1).strip()
                        break
                top_tables.append((para_counter, child, t_unit))
                recent_paras.clear()
                para_counter += sum(1 for _ in child.iter(f"{ns}p"))
            elif tag == "sdt":
                sdt_c = child.find(f"{ns}sdtContent")
                if sdt_c is not None:
                    _collect(sdt_c)

    _collect(body)

    for tbl_idx, (approx_line, tbl, tbl_unit) in enumerate(top_tables, start=1):
        # 跳过含纵向合并单元格的复杂版式表
        if any(elem.tag == f"{ns}vMerge" for elem in tbl.iter()):
            continue
        parsed_rows: list[tuple[list[str], list[int]]] = []
        for tr in tbl.findall(f"{ns}tr"):
            row_texts: list[str] = []
            row_spans: list[int] = []
            for tc in tr.findall(f"{ns}tc"):
                tc_pr = tc.find(f"{ns}tcPr")
                span = 1
                if tc_pr is not None:
                    gs = tc_pr.find(f"{ns}gridSpan")
                    if gs is not None:
                        val = gs.get(f"{ns}val") or ""
                        if val.isascii() and val.isdigit() and 1 <= int(val) <= 256:
                            span = int(val)
                row_texts.append(_docx_cell_visible_text(tc))
                row_spans.append(span)
            if row_texts:
                parsed_rows.append((row_texts, row_spans))
        if len(parsed_rows) < 3:
            continue
        header_idx = 0
        if len(parsed_rows[0][0]) == 1 and parsed_rows[0][1][0] > 1 and len(parsed_rows) >= 4:
            header_idx = 1
        hdr_texts, hdr_spans = parsed_rows[header_idx]
        if any(sp > 1 for sp in hdr_spans) or len(hdr_texts) < 2:
            continue
        ncols = len(hdr_texts)
        data_rows: list[tuple[int, list[str]]] = []
        invalid_merge = False
        for r_offset, (r_texts, r_spans) in enumerate(parsed_rows[header_idx + 1 :], start=1):
            expanded: list[str] = []
            for c_i, (txt, sp) in enumerate(zip(r_texts, r_spans)):
                expanded.append(txt)
                if sp > 1:
                    if c_i == 0 and sp <= ncols and _TABLE_SUMMARY_LABEL_RE.match(_clean_table_cell(txt)):
                        expanded.extend([""] * (sp - 1))
                    else:
                        invalid_merge = True
                        break
            if invalid_merge or len(expanded) != ncols:
                invalid_merge = True
                break
            data_rows.append((approx_line + r_offset, expanded))
        if invalid_merge or len(data_rows) < 2:
            continue
        findings.extend(_audit_table_rows(path_label, hdr_texts, data_rows, table_tag=f"表{tbl_idx}", table_unit=tbl_unit))
    return findings


def scan_docx_tables(path: Path, *, path_label: str | None = None) -> list[Finding]:
    """对外公开接口：直接核验单个 DOCX 文件主文档表格的算账一致性。"""

    label = path_label or str(path)
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in set(zf.namelist()):
                return []
            data = _safe_read_docx_part(zf, "word/document.xml", None, label="DOCX 表格主文档")
            root = ElementTree.fromstring(data)
    except (zipfile.BadZipFile, zlib.error, RuntimeError, EOFError, ElementTree.ParseError, OSError) as exc:
        raise InputReadError(f"无法解析 DOCX 表格: {path}") from exc
    return _scan_docx_tables_from_root(root, label)


_CP_SCALAR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "总投资",
        re.compile(
            r"(?:项目|工程|建设|本项目)?总投资(?:额)?(?:为|达|达到|共计|合计|共|总计)?\s*(\d+(?:\.\d+)?)\s*(亿元|万元|元)"
        ),
    ),
    (
        "总预算",
        re.compile(
            r"(?:项目|本次|本项目)?(?:总预算|预算总额|经费预算|总经费|经费总额|采购预算|预算总金额|资金总额|总费用)"
            r"(?:为|达|达到|共计|合计|共|总计)?\s*(\d+(?:\.\d+)?)\s*(亿元|万元|元)"
        ),
    ),
    (
        "合同总价",
        re.compile(
            r"(?:合同总价|合同总额|合同金额|中标金额|成交金额|签约金额|采购总价)"
            r"(?:为|达|达到|共计|合计|共|总计)?\s*(\d+(?:\.\d+)?)\s*(亿元|万元|元)"
        ),
    ),
    (
        "总占地面积",
        re.compile(
            r"(?:项目|规划|本工程)?(?:总占地面积|总用地面积|占地总面积|用地总面积|项目占地面积|项目用地面积)"
            r"(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(万平方米|平方米|平米|公顷|亩)"
        ),
    ),
    (
        "总建筑面积",
        re.compile(
            r"(?:项目|规划|本工程)?(?:总建筑面积|建筑总面积|项目建筑面积)"
            r"(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(万平方米|平方米|平米|公顷|亩)"
        ),
    ),
    (
        "总工期",
        re.compile(
            r"(?:项目|工程|建设|合同)?(?:总工期|工期)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(年|个月|天|日)"
        ),
    ),
    (
        "总装机容量",
        re.compile(
            r"(?:总装机容量|总装机规模)(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(万千瓦|千瓦|兆瓦|MW|GW|kW)"
        ),
    ),
    (
        "总算力规模",
        re.compile(
            r"(?:总算力规模|算力总规模)(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(EFLOPS|PFLOPS|TFLOPS|P(?![A-Za-z]))"
        ),
    ),
    (
        "总库容",
        re.compile(
            r"(?:总库容|库容总量)(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(亿立方米|万立方米|立方米|万吨|吨)"
        ),
    ),
    (
        "总里程",
        re.compile(
            r"(?:总里程|总长度|全长)(?:为|达|达到|共计|合计)?\s*(\d+(?:\.\d+)?)\s*(公里|千米|米)"
        ),
    ),
    (
        "参会人数",
        re.compile(r"(?:参会总?人数)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(万人|人|名)"),
    ),
    (
        "参训人数",
        re.compile(r"(?:参训总?人数)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(万人|人|名)"),
    ),
    (
        "编制总数",
        re.compile(r"(?:编制总数|核定编制总数)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(名|人)"),
    ),
    (
        "招聘人数",
        re.compile(r"(?:拟?招录总?人数|拟?招聘总?人数)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(名|人)"),
    ),
    (
        "总人数",
        re.compile(r"(?<![参训会录聘编])(?:总人数|实有总人数)(?:为|达|达到|共计|合计|共)?\s*(\d+(?:\.\d+)?)\s*(万人|人|名)"),
    ),
)
_CP_CASUALTY_A_RE = re.compile(
    r"(?:造成|致|已致|共|累计|核实|现有|目前|导致)[^。！？；;\n]{0,10}?"
    r"(死亡|遇难|受伤|重伤|轻伤|失联|被困|紧急转移安置|转移安置)\s*(\d+)\s*(人|名)"
)
_CP_CASUALTY_B_RE = re.compile(
    r"(?:造成|致|已致|共|累计|核实|现有|目前|导致)[^。！？；;\n]{0,10}?"
    r"(\d+)\s*(人|名)(死亡|遇难|受伤|重伤|轻伤|失联|被困)"
)
_CP_AGG_COUNT_RE = re.compile(
    r"(?:全[市省县区]|本[市省县区次轮项]|专项行动|累计|共|共计)(?:共|累计)?"
    r"(排查|检查|抽查|巡查|走访|发现|查处|立案|办结|整改|销号|覆盖|建成|开工|改造)"
    r"(?:各类|重点|有关|相关)?([\u4e00-\u9fff]{1,6}?)\s*(\d+(?:\.\d+)?)\s*(家|户|个|座|处|项|条|件|台|套|辆|人|名|起|宗)"
)
_CP_RATE_RE = re.compile(
    r"([\u4e00-\u9fff]{2,6}?(?:完成率|销号率|办结率|达标率|覆盖率|合格率|整改率|满意率|通过率|签约率|开工率|竣工率|投产率|上线率))"
    r"(?:为|达|达到)?\s*(\d+(?:\.\d+)?)\s*[%％]"
)
_CP_BOUND_OR_CHANGE_RE = re.compile(
    r"(?:以上|以下|以内|以外|约\d|左右|(?<!\d)\d{1,16}(?:\.\d{1,6})?[多余]|超过?\d|不低于|不超过|不少于|至少|最高|最低|上限|下限|"
    r"可能|控制在|突破|估算|概算|决算|计划|预计|力争|目标|原[有定报批]|初报|此前|调[整增减]|核减|压减|"
    r"由[ \t]{0,2}\d|从[ \t]{0,2}\d|增至|升至|降至|减少至|变更|修正|更正|修订|新增|另含|另加|不含|其中|分项|分别|各为|依次为|推介|民间|拉动|带动|吸引)"
)
_CP_SCOPE_QUAL_RE = re.compile(
    r"(?:(?:19|20)\d{2}年度?|(?:19|20)\d{2}年|上年|去年|今年|明年|上半年|下半年|[一二三四]季度|首季|"
    r"一期|二期|三期|第[一二三四五][期批轮阶段]|中央|省级|市级|县级|区级|地方|自筹|配套|补助|补贴|贷款|"
    r"专项(?!行动|检查|排查|整治|治理|工作|督查)|单[个项台])"
)
_CP_RATE_LEAD_STRIP_RE = re.compile(
    r"^(?:当前|目前|现阶段|今年|本轮|本次|全市|全省|全区|全县|我市|我省|总体|整体|累计|实际|已|现)+"
)
_CP_CLAUSE_DATE_RE = re.compile(r"(?:20\d{2}年)?\d{1,2}月\d{1,2}日")
_CP_LOCAL_ENTITY_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9]{2,10}(?:项目|工程|园区|中心|基地|公司|集团|企业|厂|医院|学校|标段|片区|区|县|镇|乡|街道|村|局|委|厅))"
)
_CP_GENERIC_ENTITY_RE = re.compile(
    r"^(?:该项目|本项目|该工程|本工程|本次|本轮|该中心|本中心|全市|我市|全省|我省|全区|我区|全县|我县|有关|相关|重点|各类)"
)
_CP_ENTITY_HEADING_RE = re.compile(
    r"^\s*(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+\.)\s*(.+)$"
)
_CP_ENTITY_HEADING_TAIL_RE = re.compile(
    r"(?:项目|工程|公司|企业|单位|中心|园区|基地|案例|标段|片区|县|区|市|镇|街|村|局|委|厂|院|校)(?:情况)?[。：:]?$"
)
_CP_DEADLINE_RE = re.compile(
    r"(?:请|须|务必|务于|须于|应于|请于|请务于|请在)[^。！？；;\n]{0,16}?"
    r"((?:(20\d{2})年)?(\d{1,2})月(\d{1,2})日)[^。！？；;\n]{0,16}?"
    r"(?:前|之前|以前)([^。！？；;\n]{0,24}?)"
    r"(反馈|报送|提交|上报|回复|送达|报名|汇总|寄出|交回|上传|发至)([^。！？；;\n]{0,18})"
)
_CP_DEADLINE_STAGE_GUARD_RE = re.compile(
    r"(?:第一|第二|第三|初[报审评]|复[核审]|终[报审评]|试运行|正式|抽查|总结|验收|中期|末期|"
    r"每[月季周半年]|按[月季周]|分批|分别|各阶段|节点|时间表|先行|后续|另行|逾期|阶段|批次|原定|顺延|调整)"
)
_CP_DEADLINE_GENERIC_OBJ_RE = re.compile(
    r"^(?:有关|相关|上述|本单位|各单位)?(?:材料|情况|意见|反馈意见|电子版|纸质版|盖章版|回执|数据|信息|文档|文件|至|我局|我委|我办|邮箱)$"
)
_CP_DEADLINE_OBJ_SUFFIX_RE = re.compile(r"(?:台账|清单|汇总表|统计表|登记表|报表|表格|报告|方案|名单|材料|情况|表|件)$")


def _normalize_cross_unit(val: float, unit: str) -> tuple[float, str, float]:
    table = {
        "亿元": (1e8, "元"),
        "万元": (1e4, "元"),
        "元": (1.0, "元"),
        "万人": (1e4, "人"),
        "人": (1.0, "人"),
        "名": (1.0, "人"),
        "万平方米": (1e4, "平方米"),
        "平方米": (1.0, "平方米"),
        "平米": (1.0, "平方米"),
        "公顷": (15.0, "亩"),
        "亩": (1.0, "亩"),
        "年": (12.0, "个月"),
        "个月": (1.0, "个月"),
        "天": (1.0, "天"),
        "日": (1.0, "天"),
        "GW": (1e6, "千瓦"),
        "万千瓦": (1e4, "千瓦"),
        "兆瓦": (1e3, "千瓦"),
        "MW": (1e3, "千瓦"),
        "千瓦": (1.0, "千瓦"),
        "kW": (1.0, "千瓦"),
        "亿立方米": (1e8, "立方米"),
        "万立方米": (1e4, "立方米"),
        "立方米": (1.0, "立方米"),
        "万吨": (1e4, "吨"),
        "吨": (1.0, "吨"),
        "公里": (1e3, "米"),
        "千米": (1e3, "米"),
        "米": (1.0, "米"),
        "%": (1.0, "%"),
        "％": (1.0, "%"),
    }
    if unit in table:
        scale, base = table[unit]
        return val * scale, base, scale
    return val, unit, 1.0


def _extract_clause_bounds(line: str, pos: int) -> str:
    left = max((line.rfind(ch, 0, pos) for ch in "。！？；;\n"), default=-1)
    right_candidates = [idx for ch in "。！？；;\n" if (idx := line.find(ch, pos)) != -1]
    right = min(right_candidates) if right_candidates else len(line)
    return line[left + 1 : right]


def _extract_local_entity(prefix: str) -> str:
    hits = _CP_LOCAL_ENTITY_RE.findall(prefix[-64:])
    for ent in reversed(hits):
        if not _CP_GENERIC_ENTITY_RE.match(ent):
            return ent
    return ""


def _extract_deadline_obj(pre_verb: str, post_verb: str) -> str:
    m_jiang = re.search(r"将([^，,。；;\s]{2,14})$", pre_verb.strip())
    if m_jiang:
        return m_jiang.group(1)
    m_post = re.match(r"^(?:有关|相关|上述|本单位|各单位)?([\u4e00-\u9fffA-Za-z0-9《》]{2,14})", post_verb.strip())
    return m_post.group(1) if m_post else ""


def _deadline_objects_compatible(obj_a: str, obj_b: str) -> bool:
    if not obj_a or not obj_b:
        return True
    if _CP_DEADLINE_GENERIC_OBJ_RE.match(obj_a) or _CP_DEADLINE_GENERIC_OBJ_RE.match(obj_b):
        return True
    # 若两者结尾都是明确不同的交付物类型（如“联络员名单” vs “治理台账”），属不同报送事项
    suf_a = _CP_DEADLINE_OBJ_SUFFIX_RE.search(obj_a)
    suf_b = _CP_DEADLINE_OBJ_SUFFIX_RE.search(obj_b)
    if suf_a and suf_b and suf_a.group(0) != suf_b.group(0):
        return False
    core_a = _CP_DEADLINE_OBJ_SUFFIX_RE.sub("", obj_a) or obj_a
    core_b = _CP_DEADLINE_OBJ_SUFFIX_RE.sub("", obj_b) or obj_b
    if len(core_a) < 2 or len(core_b) < 2:
        return core_a == core_b
    for i in range(len(core_a) - 1):
        if core_a[i : i + 2] in core_b:
            return True
    return False


_CP_AGENDA_HEADING_RE = re.compile(r"^\s*(?:议题[一二三四五六七八九十0-9]+|第[一二三四五六七八九十0-9]+议题|（[一二三四五六七八九十]+）\s*研究)[：:、\s]?")


def cross_paragraph_data_conflict_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """高精度跨段落数据口径一致性核查：同指标数值冲突、正文总额与表格合计冲突、同动作报送截止日冲突。"""

    findings: list[Finding] = []
    lines = source.lines_to_scan
    # 记录项：(line_no, norm_val, base_unit, scale, raw_disp, scope_quals, clause_date, entity_section, local_entity)
    records: dict[tuple[str, str], list[tuple[int, float, str, float, str, frozenset[str], str, str, str]]] = {}
    entity_section = ""

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if "|" in stripped and (stripped.startswith("|") or _is_md_table_sep(stripped)):
            continue
        m_ag = _CP_AGENDA_HEADING_RE.match(stripped)
        if m_ag:
            entity_section = f"AGENDA:{m_ag.group(0).strip()}@{idx + 1}"
        else:
            m_hd = _CP_ENTITY_HEADING_RE.match(stripped)
            if m_hd and len(stripped) <= 42:
                htext = m_hd.group(1).strip()
                entity_section = htext if _CP_ENTITY_HEADING_TAIL_RE.search(htext) else ""

        quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
        masked = _mask_non_prose_spans(line, quoted)
        line_no = idx + 1

        def _record(metric_label: str, raw_num: str, raw_unit: str, match_start: int, match_end: int) -> None:
            clause = _extract_clause_bounds(masked, match_start)
            clause_start = max((masked.rfind(ch, 0, match_start) for ch in "。！？；;\n"), default=-1) + 1
            clause_pre = masked[clause_start:match_start]
            pre = masked[max(0, match_start - 18) : match_start]
            post = masked[match_end : min(len(masked), match_end + 10)]
            if _CP_BOUND_OR_CHANGE_RE.search(pre + " " + post) or _CP_BOUND_OR_CHANGE_RE.search(clause):
                return
            quals = frozenset(_CP_SCOPE_QUAL_RE.findall(pre))
            c_dates = _CP_CLAUSE_DATE_RE.findall(clause)
            c_date = c_dates[0] if len(c_dates) == 1 else ""
            l_ent = _extract_local_entity(clause_pre)
            val = float(raw_num)
            norm_v, base_u, scale = _normalize_cross_unit(val, raw_unit)
            records.setdefault((metric_label, base_u), []).append(
                (line_no, norm_v, base_u, scale, f"{raw_num}{raw_unit}", quals, c_date, entity_section, l_ent)
            )

        # 1A: 全文单一口径标量指标
        for label, pat in _CP_SCALAR_PATTERNS:
            for m in pat.finditer(masked):
                _record(label, m.group(1), m.group(2), m.start(), m.end())

        # 1B: 突发事件伤亡/失联/转移人数（兼容“死亡2人”与“2人死亡”两种语序）
        for m in _CP_CASUALTY_A_RE.finditer(masked):
            cat = "转移安置" if "转移安置" in m.group(1) else m.group(1)
            _record(f"{cat}人数", m.group(2), m.group(3), m.start(), m.end())
        for m in _CP_CASUALTY_B_RE.finditer(masked):
            _record(f"{m.group(3)}人数", m.group(1), m.group(2), m.start(), m.end())

        # 1C: 同口径排查/整改/发现/覆盖等聚合总数
        for m in _CP_AGG_COUNT_RE.finditer(masked):
            verb, noun, num_s, unit_s = m.group(1), m.group(2), m.group(3), m.group(4)
            _record(f"{verb}{noun}", num_s, unit_s, m.start(), m.end())

        # 1D: 同口径具名百分率（整改完成率/覆盖率/达标率等）
        for m in _CP_RATE_RE.finditer(masked):
            rate_label = _CP_RATE_LEAD_STRIP_RE.sub("", m.group(1))
            if len(rate_label) >= 4:
                _record(rate_label, m.group(2), "%", m.start(), m.end())

    for (metric_label, base_u), occs in records.items():
        if len(occs) < 2:
            continue
        for i in range(len(occs)):
            l1, v1, _, s1, disp1, q1, d1, sec1, ent1 = occs[i]
            found_pair = False
            for j in range(i + 1, len(occs)):
                l2, v2, _, s2, disp2, q2, d2, sec2, ent2 = occs[j]
                if l1 == l2:
                    continue
                if q1 != q2:
                    continue
                if d1 and d2 and d1 != d2:
                    continue
                if sec1 and sec2 and sec1 != sec2:
                    continue
                if ent1 and ent2 and ent1 != ent2:
                    continue
                min_s = min(s1, s2)
                tol = max(0.2, 0.01 * max(abs(v1), abs(v2))) if base_u == "%" else max(0.01 * max(abs(v1), abs(v2)), 0.05 * min_s)
                if abs(v1 - v2) > tol:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=l2,
                            severity="high",
                            label="cross-para-data-conflict",
                            match=f"{metric_label}（第{l1}行 {disp1} ≠ 第{l2}行 {disp2}）"[:56],
                            excerpt=f"跨段落“{metric_label}”口径不一致：第 {l1} 行为 {disp1}，第 {l2} 行为 {disp2}，请核实统一全文口径。",
                        )
                    )
                    found_pair = True
                    break
            if found_pair:
                break

    # 2. 正文唯一总额（总投资/总预算/合同总价）vs 唯一带金额合计的 Markdown 表格“合计”行冲突
    md_tables: list[tuple[list[str], list[tuple[int, list[str]]]]] = []
    t_idx = 0
    while t_idx + 1 < len(lines):
        if "|" in lines[t_idx] and _is_md_table_sep(lines[t_idx + 1]):
            hdrs = _split_md_pipe_row(lines[t_idx])
            if len(hdrs) >= 2:
                cur = t_idx + 2
                t_rows: list[tuple[int, list[str]]] = []
                while cur < len(lines) and "|" in lines[cur] and not _is_md_table_sep(lines[cur]):
                    t_rows.append((cur + 1, _split_md_pipe_row(lines[cur])))
                    cur += 1
                tbl_unit_cp = ""
                look_b = 0
                for prev_i in range(t_idx - 1, max(-1, t_idx - 5), -1):
                    prev_s = lines[prev_i].strip()
                    if not prev_s:
                        continue
                    look_b += 1
                    m_tu_cp = _TABLE_UNIT_LINE_RE.match(prev_s)
                    if m_tu_cp:
                        raw_tu = m_tu_cp.group(1).strip()
                        if "/" not in raw_tu and "／" not in raw_tu and not raw_tu.startswith("每"):
                            m_hu_cp = _TABLE_HDR_UNIT_RE.search(f"（{raw_tu}）")
                            if m_hu_cp:
                                tbl_unit_cp = m_hu_cp.group(1)
                        break
                    if look_b >= 2:
                        break
                md_tables.append((hdrs, t_rows, tbl_unit_cp))
                t_idx = cur
                continue
        t_idx += 1

    all_money_tbl_totals: list[tuple[int, float, str]] = []
    for hdrs, t_rows, tbl_unit_cp in md_tables:
        clean_h = [_clean_table_cell(h) for h in hdrs]
        h_units = [
            _extract_table_header_unit(h)
            or (tbl_unit_cp if (tbl_unit_cp and not _TABLE_NON_ADDITIVE_HDR_RE.search(h)) else "")
            for h in clean_h
        ]
        amt_cols = [
            c_i for c_i, h in enumerate(clean_h)
            if _TABLE_AMT_HDR_RE.search(h) and not _TABLE_AMT_GUARD_HDR_RE.search(h)
        ]
        if len(amt_cols) != 1:
            continue
        ac = amt_cols[0]
        tbl_totals: list[tuple[int, float, str]] = []
        for r_lno, r_cells in t_rows:
            if not r_cells:
                continue
            rlab = _clean_table_cell(r_cells[0])
            if (not rlab or _TABLE_ZERO_PLACEHOLDER_RE.match(rlab)) and len(r_cells) > 1:
                rlab = _clean_table_cell(r_cells[1])
            if _TABLE_SUMMARY_LABEL_RE.match(rlab) and not _TABLE_SUBTOTAL_LABEL_RE.match(rlab) and ac < len(r_cells):
                k, v, u = _parse_table_number(r_cells[ac], clean_h[ac], h_units[ac])
                if k == "num" and u in ("元", "万元", "亿元"):
                    tv, tb, _ = _normalize_table_unit_val(v, u)
                    if tb == "元":
                        tbl_totals.append((r_lno, tv, f"{v:g}{u}"))
        if len(tbl_totals) == 1:
            all_money_tbl_totals.append(tbl_totals[0])

    if len(all_money_tbl_totals) == 1:
        t_lno, t_yuan, t_disp = all_money_tbl_totals[0]
        for prose_label in ("总预算", "总投资", "合同总价"):
            prose_occs = [
                o for o in records.get((prose_label, "元"), [])
                if not o[5] and not o[7] and not o[8]
            ]
            if len(prose_occs) == 1:
                p_lno, p_yuan, _, _, p_disp, *_ = prose_occs[0]
                if abs(p_yuan - t_yuan) > max(0.01 * max(p_yuan, t_yuan), 1.0):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=t_lno,
                            severity="high",
                            label="cross-para-data-conflict",
                            match=f"正文{prose_label}（{p_disp}）≠ 表格合计（{t_disp}）"[:56],
                            excerpt=f"第 {p_lno} 行正文“{prose_label}”（{p_disp}）与第 {t_lno} 行表格“合计”（{t_disp}）不符，请核对统一。",
                        )
                    )
                    break

    # 3. 跨段落同动作报送/反馈截止日期冲突
    dl_buckets: dict[str, list[tuple[int, int | None, int, int, str, str]]] = {}
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        quoted = source.quoted_spans[idx] if idx < len(source.quoted_spans) else None
        masked = _mask_non_prose_spans(line, quoted)
        for m in _CP_DEADLINE_RE.finditer(masked):
            clause = _extract_clause_bounds(masked, m.start())
            if _CP_DEADLINE_STAGE_GUARD_RE.search(clause):
                continue
            raw_d, y_s, mo_s, d_s, pre_v, verb, post_v = m.groups()
            y_v = int(y_s) if y_s else None
            mo_v, d_v = int(mo_s), int(d_s)
            if not (1 <= mo_v <= 12 and 1 <= d_v <= 31):
                continue
            action_fam = "register" if verb == "报名" else ("aggregate" if verb == "汇总" else "submit")
            obj_hint = _extract_deadline_obj(pre_v, post_v)
            dl_buckets.setdefault(action_fam, []).append((idx + 1, y_v, mo_v, d_v, raw_d, obj_hint))

    for fam, d_occs in dl_buckets.items():
        if len(d_occs) < 2:
            continue
        reported_dl = False
        for i in range(len(d_occs)):
            l1, y1, m1, d1, raw1, obj1 = d_occs[i]
            for j in range(i + 1, len(d_occs)):
                l2, y2, m2, d2, raw2, obj2 = d_occs[j]
                if l1 == l2:
                    continue
                if not _deadline_objects_compatible(obj1, obj2):
                    continue
                same_date = (m1 == m2 and d1 == d2) and (y1 is None or y2 is None or y1 == y2)
                if not same_date:
                    fam_cn = {"submit": "报送/反馈", "register": "报名", "aggregate": "汇总"}[fam]
                    findings.append(
                        Finding(
                            path=path_label,
                            line=l2,
                            severity="high",
                            label="cross-para-data-conflict",
                            match=f"{fam_cn}截止日（第{l1}行 {raw1} ≠ 第{l2}行 {raw2}）"[:56],
                            excerpt=f"跨段落同一{fam_cn}截止日期不一致：第 {l1} 行为 {raw1}，第 {l2} 行为 {raw2}，请核实统一。",
                        )
                    )
                    reported_dl = True
                    break
            if reported_dl:
                break

    return findings


def _numbered_h1_positions(lines: list[str]) -> tuple[list[tuple[int, str]], list[int]]:
    h1_re = re.compile(r"^\s*[一二三四五六七八九十]+、\S")
    h1_inline_re = re.compile(r"^\s*[一二三四五六七八九十]+、[^。！？；;\n]{2,50}。")
    non_empty = [(idx + 1, line.strip()) for idx, line in enumerate(lines) if line.strip()]
    h1_positions = [
        pos
        for pos, (_, s) in enumerate(non_empty)
        if not _NON_HEADING_ENUM_PREFIX_RE.match(s)
        and ((h1_re.match(s) and len(s) <= 45) or h1_inline_re.match(s))
    ]
    return non_empty, h1_positions


def _is_numbered_clause_list(non_empty: list[tuple[int, str]], h1_positions: list[int]) -> bool:
    """区分批复/纪要/任免通知等逐条一句的“一、……[。；]二、……。”条款与分层小标题。"""

    if len(h1_positions) < 2:
        return False
    if not all(non_empty[pos][1].endswith(("。", "！", "？", "；", ";")) for pos in h1_positions):
        return False
    if not non_empty[h1_positions[-1]][1].endswith(("。", "！", "？")):
        return False
    h1_re = re.compile(r"^\s*[一二三四五六七八九十]+、\s*")
    for k in range(len(h1_positions) - 1):
        for between in range(h1_positions[k] + 1, h1_positions[k + 1]):
            seg = non_empty[between][1]
            if not (h1_re.match(seg) and seg.endswith(("。", "！", "？", "；", ";"))):
                return False
    bodies = [h1_re.sub("", non_empty[pos][1]).rstrip("。！？；;") for pos in h1_positions]
    if all(
        re.search(
            r"同意|批准|专款专用|验收|备案|施行|有效|严禁|不得|应当|必须|按期|严格|落实|执行|暂停|取消|停止|任命|免去|决定|给予|表彰",
            body,
        )
        for body in bodies
    ):
        return True
    avg_len = sum(len(body) for body in bodies) / len(bodies)
    max_len = max(len(body) for body in bodies)
    return avg_len >= 8.5 and max_len >= 10


def hierarchy_balance_findings(path_label: str, lines: list[str]) -> list[Finding]:
    """基于真实政府公文语料分布校准的主次与分节结构均衡性检查（零误报阈值）。"""

    findings: list[Finding] = []
    recipient_re = re.compile(r"^\s*[^。！？；;\n]{1,42}[：:]\s*$")
    tail_meta_re = re.compile(r"^\s*(?:附件[：:]|文后提示|\d{4}年\d{1,2}月\d{1,2}日\s*$)")
    next_step_re = re.compile(r"下一步|工作打算|后续安排|下步工作")

    non_empty, h1_positions = _numbered_h1_positions(lines)
    if len(h1_positions) < 2 or _is_numbered_clause_list(non_empty, h1_positions):
        return findings

    # 1. 空壳一级节检查（某一级标题下无正文即跳下一一级标题）
    sec_stats: list[tuple[int, str, int]] = []
    for k, pos in enumerate(h1_positions):
        line_no, title_txt = non_empty[pos]
        end_pos = h1_positions[k + 1] if k + 1 < len(h1_positions) else len(non_empty)
        content_chars = 0
        # 若为“一、……。”同段紧接正文或“一、项目编号：……”行内键值节，计入同行分隔符后的实质正文，避免误判空壳节
        m_inline_h1 = re.match(r"^[一二三四五六七八九十]+、[^。！？；;：:\n]{2,50}[。：:](.+)$", title_txt)
        if m_inline_h1:
            content_chars += len(re.sub(r"\s+", "", m_inline_h1.group(1)))
        for _, seg in non_empty[pos + 1 : end_pos]:
            if tail_meta_re.match(seg):
                break
            # 排除末尾纯单位落款短行（紧跟日期行）
            if k == len(h1_positions) - 1 and len(seg) <= 24 and not re.search(r"[。！？，、；：]", seg):
                continue
            content_chars += len(re.sub(r"\s+", "", seg))
        sec_stats.append((line_no, title_txt, content_chars))
        if content_chars == 0 and k + 1 < len(h1_positions):
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    severity="medium",
                    label="empty-heading-section",
                    match=title_txt[:30],
                    excerpt="该一级标题下无实质正文即转入下一节，请补齐内容或合并空壳层次。",
                )
            )

    # 2. 导语/背景过长（帽子偏大、头重脚轻）
    first_h1_pos = h1_positions[0]
    body_start = 1
    for p in range(min(8, first_h1_pos)):
        seg = non_empty[p][1]
        if recipient_re.match(seg) and not seg.startswith(("发布", "来源", "日期", "时间", "公开")):
            body_start = p + 1
            break
    intro_chars = sum(
        len(re.sub(r"\s+", "", seg))
        for _, seg in non_empty[body_start:first_h1_pos]
        if len(seg) > 12 and not seg.startswith(("发布日期", "公开日期", "来源：", "时间："))
    )
    sections_total = sum(c for _, _, c in sec_stats)
    body_total = intro_chars + sections_total
    preceding_statutory_articles = sum(
        1 for _, seg in non_empty[:first_h1_pos] if STATUTORY_ARTICLE_LINE_PATTERN.match(seg)
    )
    if (
        preceding_statutory_articles < 5
        and body_total >= 400
        and intro_chars >= 260
        and intro_chars / body_total >= 0.38
    ):
        intro_line = non_empty[body_start][0] if body_start < first_h1_pos else non_empty[0][0]
        findings.append(
            Finding(
                path=path_label,
                line=intro_line,
                severity="low",
                label="top-heavy-intro",
                match=f"导语约{intro_chars}字（占主体{round(intro_chars * 100 / body_total)}%）",
                excerpt="多节公文导语/背景段篇幅占比偏高（帽子偏大、头重脚轻），建议压薄铺垫，把篇幅让给核心主体分节。",
            )
        )

    # 3. 收尾“下一步/工作打算”节反超核心主体节（主次倒挂）
    last_line, last_title, last_chars = sec_stats[-1]
    core_max = max((c for _, _, c in sec_stats[:-1]), default=0)
    if body_total >= 400 and core_max > 0 and next_step_re.search(last_title) and last_chars > core_max * 1.25:
        findings.append(
            Finding(
                path=path_label,
                line=last_line,
                severity="low",
                label="tail-heavier-than-core",
                match=f"{last_title[:16]}（{last_chars}字 > 主体最大节{core_max}字）",
                excerpt="收尾“下一步/打算”分节篇幅明显超过前面核心主体节，疑似主次倒挂，建议精简表态或做实主体进展。",
            )
        )
    return findings


_SUBHEAD_INLINE_RE = re.compile(r"^\s*(?:（[一二三四五六七八九十]+）|[一二三四五六七八九十]+、|\d+\.(?!\d)\s*)")
_SUBHEAD_STANDALONE_RE = re.compile(r"^\s*(?:（[一二三四五六七八九十]+）|[一二三四五六七八九十]+、)")
_SUBHEAD_NARR_OPEN_RE = re.compile(
    r"^(?:针对|围绕|对照|经核查|经查|经排查|经测试|经实测|截至|目前[，,]|当前[，,]|"
    r"今年以来|去年以来|近(?:年|期)来|接报后|接到|由于|鉴于|"
    r"在[\u4e00-\u9fff]{1,12}方面|关于[\u4e00-\u9fff]{2,16}方面)"
)
_SUBHEAD_FRAGMENT_END_RE = re.compile(r"(?:方面|的问题|的情况)$")
_SUBHEAD_NARR_VERB_RE = re.compile(
    r"(?:共完成|累计|同比增长|环比|已于\d|已完成|已组织|进行了|发现了|补齐了|修复了|升级了|实现了|达到了)"
)
_SUBHEAD_EXTRA_NARR_RE = re.compile(
    r"^(?:按照|根据|依据)[^。]{4,24}[，,]|^通过[^。]{4,24}[，,]|^对[^。]{2,20}(?:进行了|开展了|完成了|补齐了|修复了|实行了)"
)
_STANDALONE_MEASURE_TITLE_RE = re.compile(
    r"(?:整改(?:处置)?措施|实施措施|整改方案|改进措施|工作措施|落实措施)$"
)
_MEASURE_SEC_TITLE_RE = re.compile(
    r"(?:整改(?:处置)?措施|处理措施|处置措施|下一步(?:工作|安排|打算|举措)?|"
    r"下步(?:工作|安排|打算|举措)|改进措施|实施措施|整改要求|工作措施|落实措施)"
)
_HEADLESS_LIST_SEC_RE = re.compile(
    r"(?:整改(?:处置)?措施|处理措施|处置措施|改进措施|实施措施|工作措施|落实措施|整改落实(?!情况|进展)|问题整改(?!情况|进展))"
)
_TARGET_ANCHOR_RE = re.compile(
    r"(?:针对|对照|围绕|解决|为(?:防范|防止|解决|消除|堵塞|堵住|遏制|避免)|"
    r"因[^。]{1,16}(?:导致|引发|存在)|回应|通报(?:指出|提出|提及)|反馈|"
    r"突出问题|薄弱环节|短板|隐患|漏洞|风险|卡点|堵点)"
)
_MEASURE_ACTION_VERB_RE = re.compile(
    r"补齐|排查|修复|升级|增设|完善|优化|加固|收紧|加强|健全|压实|推进|开展|整改|落实|建立|清理|核查|整治"
)
_MEASURE_ACTOR_RE = re.compile(
    r"牵头|负责人|责任人|指定专人|专人负责|组织[\u4e00-\u9fff]{1,10}(?:人员|员工|团队|干部|职工|技术|研发|运维|业务|力量)|"
    r"全体(?:员工|人员|干部|职工)|包干|复测人|验收人|值守人|责任主体|责任单位|"
    r"由[\u4e00-\u9fff]{2,14}(?:负责|牵头|落实|组织|实施|开展|审核|复核|把关|承担|督促|办理)|"
    r"(?:研发|测试|运维|技术|业务|安全|执法|巡查|审核|经办|财务|专职|管理|工作)人员|"
    r"[\u4e00-\u9fff]{1,10}(?:部门|科室|处室|单位|分局|支队|中心|办公室|工作组|专班|委员会|公司|政府|局|委|办|院|所|厅|街道办事处|街道|乡镇|市场|学校|医院|企业|场所|机构)"
    r"(?:负责|牵头|落实|开展|组织|制定|承担|排查|督促|审核|推进|统筹|依法|加强|做好|配合|实施|要|须|应|立即|限期|按期|对照|将|于|整改|报送|清理)|"
    r"(?:上述|有关|相关)?两(?:个)?单位(?:要|须|应|于|整改|完成|立即)|"
    r"各(?:部门|科室|处室|单位|区县|县区|乡镇|街道|地|市|县|级|企业|分公司|子公司|条线|有关|行业|相关企业)"
)
_HOLLOW_SLOGAN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"压实(?:各方|各岗位|各级|工作)?(?:主体)?责任"),
    re.compile(r"强化宣传引导|营造良好氛围"),
    re.compile(r"(?:进一步)?(?:健全|完善)(?:安全测试|日常巡检|长效|相关|各项|工作){1,2}机制"),
    re.compile(r"(?:进一步)?(?:加强|强化)(?:组织领导|思想认识|法规学习|安全学习|日常排查|监督检查|风险管控)"),
    re.compile(r"多措并举|综合施策|狠抓落实|落细落实|做细做实"),
    re.compile(r"严防(?:此类|同类|类似)(?:问题|事件|隐患)再次发生|杜绝类似(?:问题|事件)再次发生"),
)
_IMPLICIT_AUTHORITY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?:各(?:有关|相关)?部门|相关部门|有关单位)共同负责"
            r"|由?有关方面(?:统筹|协调|负责)(?:解决|落实|推进)"
            r"|我(?:单位|公司|局|部)将积极配合有关方面"
        ),
        "疑似隐性模糊责任归属（“共同负责/有关方面”易致落空）；请明确唯一牵头与配合部门或具体岗位责任人。",
    ),
    (
        re.compile(
            r"(?:待|等)(?:资金|经费|财政|拨款)(?:拨付|下达)?到位后(?:再|即|立即|方可)?(?:启动|实施|复工|开工|推进|开展)"
            r"|视(?:上级|财政|相关部门|领导)(?:审批|批复|拨款)?进度(?:再行|择机|适时)?(?:推进|实施|启动|研究)"
            r"|(?:因|由于)上级(?:审批|政策|统筹)(?:环节多|考虑不周|未及时|尚未批复)导致"
        ),
        "疑似隐性推责或前置条件要挟（暗把责任推给资金/上级审批）；请写实客观制约与本方先期准备工作，改为平稳衔接表述。",
    ),
)
_QINGSHI_IMPLICIT_AUTH_RE = re.compile(
    r"已决定于\d{1,2}月\d{1,2}日正式(?:实施|启动|施行)"
    r"|请(?:市财政局|市政府|省政府|区政府|县政府|上级)(?:抓紧|尽快|务必)(?:拨付|批复|落实|执行)"
)
_PEER_HAN_IMPLICIT_AUTH_RE = re.compile(
    r"务必于[^。！？；;\n]{1,18}前(?:完成|落实|报送)|将(?:依法)?予以通报批评|严肃追责问责"
)
_ENG_SLANG_METAPHOR_RE = re.compile(r"(?:回归复测|兜底整改|原子级|彻底堵死|堵死漏洞|打补丁|排查定位为)")
_ORG_YUNYING_BRANCH_RE = re.compile(r"(运营|营运)([一二三四五六七八九十0-9]{1,2}分公司|分公司|调度中心|管理部)")
_WRONG_FAIR_COMP_REVIEWER_RE = re.compile(
    r"(?:报送|送请|交由|由)[\u4e00-\u9fff]{0,6}司法(?:局|厅|行政部门)[^。！？；;\n]{0,18}(?:合法性审查[与和及、])?公平竞争审查"
)
_REVIEW_DELIB_MISMATCH_RE = re.compile(
    r"已经[^。！？；;\n]{0,20}(?:合法性审查|公平竞争审查)[^。！？；;\n]{0,16}[与和及][^。！？；;\n]{0,24}(?:审议通过|研究通过)"
)
_DATA_ASIDE_PAREN_RE = re.compile(
    r"（(?:占(?:比)?\s*\d|占(?:实际|总|全|当)|同比|环比|单价\s*\d|上升\s*\d|下降\s*\d|增长\s*\d|减少\s*\d|"
    r"销号率\s*\d|完成率\s*\d|作为[^（）\n]{2,14}主管部门|附[^（）\n]{2,16}材料|特别是[^（）\n]{2,18}|"
    r"另(?:外|两|一)[^（）\n]{2,20}|具体[^（）\n]{6,40}另行明确)[^（）\n]{0,40}）"
)
_META_EXPLAIN_PAREN_RE = re.compile(r"（具体[^（）\n]{10,45}(?:另行明确|另行确定|按[^（）\n]{2,14}明确)）")
_HEADING_CUTOFF_PAREN_RE = re.compile(r"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)[^。\n]{2,24}（截至[^（）\n]{2,14}）$")
_BARE_SINGLE_BOOK_TITLE_RE = re.compile(r"〈[^〉\n]{1,80}〉")
_CLOSING_LINE_RE = re.compile(r"^\s*(?:特此函复|特此通知|此复|特此批复|特此报告|特此函达)[。．.]?\s*$")
_STANDALONE_CONTACT_RE = re.compile(r"^\s*联系人[：:]")
_PAREN_WRAP_PLACEHOLDER_RE = re.compile(r"（[^（）\n]{0,20}【待补[^】\n]*】[^（）\n]{0,10}）")
_CONCRETE_DELIVERABLE_RE = re.compile(
    r"(?:清单|台账|系统|平台|接口|设备|改造|更换|清淤|抽检|抽查|复核|复验|验收|演练|手册|留样|探头|"
    r"泊位|线路|流水线|审核|拦截|告警|排查|整改|维修|抢修|施工|采购|审批|核准|备案|公示|听证|评估|"
    r"试点|补贴|补助|奖补|拨付|退款|追缴|销号|约谈|立案|查处|通报|培训|考核|考试|实训|签约|挂牌|"
    r"建档|留痕|值守|巡检|监测|预警|方案|机制建立|前完成|月底|月中旬|日前|工作日)"
)
_CLICHE_HEADING_ATOM = (
    r"(?:提高[\u4e00-\u9fff]{0,2}站位|提高思想认识|统一思想认识|强化组织领导|加强组织领导|周密安排部署|周密部署|"
    r"压实(?:工作|主体)?责任|强化(?:担当作为|责任担当|保障措施|宣传引导|统筹协调|督促检查)|"
    r"突出重点|精准施策|多措并举|综合施策|狠抓(?:工作)?落实|营造良好氛围)"
)
_CLICHE_HEADING_RE = re.compile(
    rf"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）){_CLICHE_HEADING_ATOM}"
    rf"(?:[，,、与和及]{_CLICHE_HEADING_ATOM}){{1,2}}$"
)
_CHRONO_EXEMPT_TITLE_RE = re.compile(
    r"(?:大事记|回眸|日程|议程|排期|值班|突发|续报|初报|终报|经过|纪实|投诉|反映|来信|记录|纪要|"
    r"公告|公示|通告|决定|命令|办法|规定|细则|条例|规则|规程|预案)"
)
_SENTENCE_OPEN_DATE_RE = re.compile(r"(?:^|[。；;！：:])\s*(?:\d{4}年)?(\d{1,2}月\d{1,2}日)")
_PARA_OPEN_DATE_RE = re.compile(r"^(?:\d{4}年)?(\d{1,2}月\d{1,2}日)[，,、：:\s]")
_ZA_ROU_BINGJU_RE = re.compile(r"在[\u4e00-\u9fff]{2,14}(?:不深入|不到位|不够|缺失|薄弱)等问题")
_DOUBLE_NEG_FLIP_RE = re.compile(
    r"(?:(?:防止|避免|杜绝|严防)[^。！？；;\n]{1,16}不再(?:发生|出现|反弹|重演|复发)|减少[\u4e00-\u9fff]{0,4}无事不扰)"
)
_DONGBIN_CUOPEI_RE = re.compile(
    r"(?:夯实[\u4e00-\u9fff]{0,8}能力(?!基础|根基|底座)|疏通[\u4e00-\u9fff]{0,12}难点|"
    r"解决[^。！？；;，,\n]{0,20}需求|将[^。！？；;\n]{0,20}(?:打算|计划|安排)总结如下)"
)
_WORD_DUP_STACK_RE = re.compile(r"(?:核查复核|协助[^。！？；;\n]{2,32}(?:及|并|和)协助)")
_RULE_BLEED_SHORTHAND_RE = re.compile(
    r"(?:(?:警示教育|法规学习)强意识|实训考核落责|独立于发布前三级审核|与中标(?:供应商|人)分差)"
)
_OBSOLETE_JIGUO_RE = re.compile(r"行政记(?:大)?过")
_SELF_VERIFY_CLOSE_RE = re.compile(
    r"由?原(?:整改|责任|经办)(?:单位|人员|经办人)自行(?:核查|复核|验收|确认)销号"
)
_PROHIBIT_PREFIX_RE = re.compile(r"(?:严禁|不得|禁止|杜绝|不准|严防|不(?:允许|可|能))[\u4e00-\u9fff]{0,3}$")
_GOV_OFFICE_ISSUE_TITLE_RE = re.compile(r"人民政府办公室关于印发")
_GOV_OFFICE_ISSUE_BODY_RE = re.compile(r"现将《[^》]{2,40}》印发给你们")
_GOV_OFFICE_CONSENT_RE = re.compile(r"经[^。！？；;\n]{1,18}(?:同意|批准|审议通过|研究通过)")
_DEC_EARLY_DATE_RE = re.compile(r"^20\d{2}年12月(?:[1-9]|1\d|2[0-8])日$")
_YEAREND_JIEZHI_RE = re.compile(r"截至(?:目前|12月(?:[1-9]|1\d|2[0-8])日)")
_YEAREND_QUANNIAN_RE = re.compile(
    r"(?<!预计)(?<!力争)(?<!贯穿)(?<!争取)(?<!确保)全年(?:精准|共|累计|完成|对接|服务|办理|实现)"
)


def cold_audit_precision_findings(path_label: str, source: ScanSource, *, delivery_mode: str = "draft-body") -> list[Finding]:
    """九维冷审确定性排雷：工程口语/错位隐喻、杂糅与双重否定反转、高频动宾错配叠床、自查自验/过时处分旧称、政府办发文缺授权、年底口径冲突（55篇真稿零误报）。"""

    findings: list[Finding] = []
    lines = source.lines_to_scan
    full_text = "\n".join(lines)
    has_dec_early_date = any(_DEC_EARLY_DATE_RE.match(ln.strip()) for ln in lines)
    jiezhi_line: int | None = None
    quannian_hit: tuple[int, str] | None = None

    for idx, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not s:
            continue
        q_spans = source.quoted_spans[idx - 1] if idx - 1 < len(source.quoted_spans) else []
        code_spans = inline_code_spans(raw)

        def _scan_pat(pat: re.Pattern[str], label: str, msg: str, *, skip_prohibited: bool = False) -> None:
            for m in pat.finditer(raw):
                if inside_spans(q_spans, m.start(), m.end()) or inside_spans(
                    code_spans, m.start(), m.end()
                ):
                    continue
                if skip_prohibited and _PROHIBIT_PREFIX_RE.search(raw[max(0, m.start() - 8) : m.start()]):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label=label,
                        match=m.group(0)[:48],
                        excerpt=msg,
                    )
                )

        _scan_pat(
            _ENG_SLANG_METAPHOR_RE,
            "eng-slang-metaphor",
            "疑似残留研发/运维口语或错位隐喻（如“回归复测/兜底整改/原子级/堵死/打补丁”），请改为规范政务或工程公文表述。",
        )
        _scan_pat(
            _ZA_ROU_BINGJU_RE,
            "grammar-za-rou-or-double-neg",
            "疑似句式杂糅（“在……不深入/不到位等问题”缺“方面存在”），请改为“在……方面存在……等问题”。",
        )
        _scan_pat(
            _DOUBLE_NEG_FLIP_RE,
            "grammar-za-rou-or-double-neg",
            "疑似双重否定表意反转（如“防止……不再发生”），请删去“不再”改为“防止……再次发生”。",
        )
        _scan_pat(
            _DONGBIN_CUOPEI_RE,
            "verb-object-mismatch-or-stack",
            "疑似高频动宾搭配不当（如“夯实能力/疏通难点/解决需求/将打算总结如下”），请改配规范动词或补齐中心语。",
        )
        _scan_pat(
            _WORD_DUP_STACK_RE,
            "verb-object-mismatch-or-stack",
            "疑似同句语义叠床或动词重复（如“核查复核”“协助……及协助……”），请精简去重。",
        )
        _scan_pat(
            _RULE_BLEED_SHORTHAND_RE,
            "rule-bleed-or-score-leak",
            "疑似将内部写作规则缩语直抄入正文，或在采购质疑答复中泄露他方评审分差（依87号令第69条仅可告知本人得分与排序）；请改为自然规范政务句并严守评审保密边界。",
        )
        _scan_pat(
            _OBSOLETE_JIGUO_RE,
            "obsolete-sanction-or-self-verify",
            "现行《公职人员政务处分法》已取消“行政记大过/行政记过”旧称，请按管辖权改用规范政务处分或任免机关处分表述。",
        )
        _scan_pat(
            _SELF_VERIFY_CLOSE_RE,
            "obsolete-sanction-or-self-verify",
            "疑似由原整改单位或原经办人自查自验销号，请改为异岗复核、牵头部门抽验或有权机构验收确认。",
            skip_prohibited=True,
        )
        _scan_pat(
            _WRONG_FAIR_COMP_REVIEWER_RE,
            "wrong-fair-competition-reviewer",
            "疑似将公平竞争审查机关错写为司法行政部门；依《公平竞争审查条例》，拟由本级政府出台政策的公平竞争审查应由本级市场监管部门会同起草单位开展（司法部门负责合法性审查）。",
        )
        _scan_pat(
            _REVIEW_DELIB_MISMATCH_RE,
            "review-deliberation-mismatch",
            "“已经……审查和……会议审议通过”存在动宾搭配不当（审查不能“审议通过”），且对外印发通知宜直写经本级政府同意或常务会议审议通过，内部前置审查留存起草说明或核稿单。",
        )

        if has_dec_early_date:
            if jiezhi_line is None and _YEAREND_JIEZHI_RE.search(raw):
                jiezhi_line = idx
            if quannian_hit is None:
                m_qn = _YEAREND_QUANNIAN_RE.search(raw)
                if m_qn and not inside_spans(q_spans, m_qn.start(), m_qn.end()):
                    quannian_hit = (idx, m_qn.group(0))

    if (
        _GOV_OFFICE_ISSUE_TITLE_RE.search(full_text)
        and _GOV_OFFICE_ISSUE_BODY_RE.search(full_text)
        and not _GOV_OFFICE_CONSENT_RE.search(full_text)
    ):
        issue_line = next(
            (i for i, ln in enumerate(lines, start=1) if _GOV_OFFICE_ISSUE_BODY_RE.search(ln)),
            1,
        )
        findings.append(
            Finding(
                path=path_label,
                line=issue_line,
                severity="medium",
                label="gov-office-missing-consent",
                match="政府办印发方案未标授权语",
                excerpt="政府办公室印发跨部门方案通知缺少“经市政府同意”等法定授权语，请于印发句首补齐授权表述。",
            )
        )

    if has_dec_early_date and jiezhi_line is not None and quannian_hit is not None:
        findings.append(
            Finding(
                path=path_label,
                line=quannian_hit[0],
                severity="medium",
                label="mixed-yearend-cutoff",
                match=f"截至与{quannian_hit[1]}混用",
                excerpt="年底前成文稿件同时混用“截至目前/12月×日”与“全年完成/累计”统计时点，请统一截算时点或在未满年处加“预计”。",
            )
        )

    # 同文“运营/营运+同后缀机构名”前后打架检测
    yunying_seen: dict[str, dict[str, int]] = {}
    for idx, raw in enumerate(lines, start=1):
        q_spans = source.quoted_spans[idx - 1] if idx - 1 < len(source.quoted_spans) else []
        for m_oy in _ORG_YUNYING_BRANCH_RE.finditer(raw):
            if inside_spans(q_spans, m_oy.start(), m_oy.end()):
                continue
            prefix, suffix = m_oy.group(1), m_oy.group(2)
            bucket = yunying_seen.setdefault(suffix, {})
            bucket.setdefault(prefix, idx)
    for suffix, bucket in yunying_seen.items():
        if "运营" in bucket and "营运" in bucket:
            findings.append(
                Finding(
                    path=path_label,
                    line=max(bucket["运营"], bucket["营运"]),
                    severity="medium",
                    label="org-name-inconsistency",
                    match=f"运营{suffix} / 营运{suffix}",
                    excerpt=f"同文对同一机构先后混用“运营{suffix}”与“营运{suffix}”，请按正式注册或内部全称全篇统一。",
                )
            )

    # 反滥用括号夹注（真实公文极少在正文用括号夹注占比/单价/增幅/补充解释或标题挂截止日期括号）
    data_paren_hits: list[tuple[int, str]] = []
    for idx, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not s or s.startswith("|"):
            continue
        q_spans = source.quoted_spans[idx - 1] if idx - 1 < len(source.quoted_spans) else []
        if _HEADING_CUTOFF_PAREN_RE.match(s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx,
                    severity="medium",
                    label="excessive-explanatory-parens",
                    match=s[:48],
                    excerpt="一级/二级大标题末尾不宜挂“（截至×月×日）”括号夹注，请将统计时点自然融入首段正文。",
                )
            )
        for m_meta in _META_EXPLAIN_PAREN_RE.finditer(raw):
            if not inside_spans(q_spans, m_meta.start(), m_meta.end()):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label="excessive-explanatory-parens",
                        match=m_meta.group(0)[:48],
                        excerpt="正文末尾不宜塞入长段括号元说明；请以平实正文句收束，待补考核口径放文外回复说明。",
                    )
                )
        for m_dp in _DATA_ASIDE_PAREN_RE.finditer(raw):
            if not inside_spans(q_spans, m_dp.start(), m_dp.end()):
                data_paren_hits.append((idx, m_dp.group(0)))
        for m_ph in _PAREN_WRAP_PLACEHOLDER_RE.finditer(raw):
            if not inside_spans(q_spans, m_ph.start(), m_ph.end()):
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label="excessive-explanatory-parens",
                        match=m_ph.group(0)[:48],
                        excerpt="不宜用圆括号嵌套“【待补：……】”占位；请去圆括号改用逗号平铺入句。",
                    )
                )
        # GB/T 15834: 单书名号〈〉仅可嵌套于双书名号《》内部，外层无《》时严禁裸用
        stripped_bt = BOOK_TITLE_SPAN_PATTERN.sub(lambda m: " " * len(m.group(0)), raw)
        for m_bt in _BARE_SINGLE_BOOK_TITLE_RE.finditer(stripped_bt):
            if not inside_spans(q_spans, m_bt.start(), m_bt.end()) and "《" not in stripped_bt[: m_bt.start()]:
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="high",
                        label="bare-single-book-title",
                        match=m_bt.group(0)[:48],
                        excerpt="主标题或正文外层无双书名号“《》”时，不得裸用单书名号“〈〉”；请改用双书名号“《……》”。",
                    )
                )
    # 联系人行不得孤立夹在“特此函复/特此通知”结语与落款署名之间
    for i_ln, raw_ln in enumerate(lines):
        if _CLOSING_LINE_RE.match(raw_ln):
            for j_ln in range(i_ln + 1, min(len(lines), i_ln + 4)):
                nxt_s = lines[j_ln].strip()
                if not nxt_s:
                    continue
                if _STANDALONE_CONTACT_RE.match(nxt_s):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=j_ln + 1,
                            severity="medium",
                            label="contact-after-closing",
                            match=nxt_s[:48],
                            excerpt="联系人行不宜夹在“特此函复/特此通知”与落款署名之间；请融入结语前正文末句，或按国标加圆括号作附注置于成文日期下一行。",
                        )
                    )
                break
    if len(data_paren_hits) >= 2:
        sample = "、".join(m for _, m in data_paren_hits[:3])
        findings.append(
            Finding(
                path=path_label,
                line=data_paren_hits[0][0],
                severity="medium",
                label="excessive-explanatory-parens",
                match=f"正文夹注括号{len(data_paren_hits)}处（{sample[:32]}）",
                excerpt="正文多处用括号夹注占比、单价、增幅或补充说明（真实公文极少如此用括号）；请改用逗号自然融入句内，括号仅留层级序号、文号简称、附件引注、行政区划并写及法定联系人。",
            )
        )

    # 个人年度总结/个人述职：无主语分项 & 明年打算无头无尾清单（零误报校准）
    _ps_title_re = re.compile(
        r"(?:个人(?:年度|年终|年度工作|工作)?总结|个人述职|年度考核个人总结|员工(?:年度|年终)?(?:工作)?总结)"
    )
    _ps_org_excl_re = re.compile(
        r"(?:人民政府|市政府|省政府|区政府|县政府|委员会|领导班子|班子|(?:公司|部门|科室)(?:20\d{2})?年度(?:工作)?总结)"
    )
    nonempty_head = " ".join(ln.strip() for ln in lines[:12] if ln.strip())[:160]
    first_title_ln = next((ln.strip() for ln in lines if ln.strip()), "")
    if _ps_title_re.search(first_title_ln) and not _ps_org_excl_re.search(nonempty_head):
        _h1_re = re.compile(r"^[一二三四五六七八九十]+、\s*(.+?)\s*$")
        _h2_re = re.compile(r"^（[一二三四五六七八九十]+）")
        _item_re = re.compile(r"^(?:(?:一是|二是|三是|四是|五是|六是)|（[一二三四五六七八九十]+）|[1-9][0-9]?[.、])")
        _date_line_re = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日$")

        # Locate top-level sections
        h1_positions: list[tuple[int, str]] = []
        for idx_l, raw_l in enumerate(lines):
            m_h1 = _h1_re.match(raw_l.strip())
            if m_h1:
                h1_positions.append((idx_l, m_h1.group(1)))

        def _trim_signoff(block: list[tuple[int, str]]) -> list[tuple[int, str]]:
            b = list(block)
            if b and _date_line_re.match(b[-1][1]):
                b.pop()
                for _ in range(2):
                    if b and len(b[-1][1]) <= 20 and not re.search(r"[。！？!?；;]", b[-1][1]):
                        b.pop()
                    else:
                        break
            return b

        has_shortcoming = any(re.search(r"(?:不足|问题|短板|差距)", ht) for _, ht in h1_positions)
        work_idx = next(
            (i for i, (_, ht) in enumerate(h1_positions) if re.search(r"(?:工作情况|工作成效|履职情况|主要业绩|主要成绩|工作完成情况)", ht)),
            None,
        )
        plan_idx = next(
            (i for i, (_, ht) in enumerate(h1_positions) if re.search(r"(?:打算|计划|下一步|下步|努力方向|安排)", ht)),
            None,
        )

        # (1) personal-summary-headless-items
        if work_idx is not None:
            start_i = h1_positions[work_idx][0] + 1
            end_i = h1_positions[work_idx + 1][0] if work_idx + 1 < len(h1_positions) else len(lines)
            sub_items: list[tuple[int, str]] = []
            cur_ln = -1
            cur_parts: list[str] = []
            for idx_l in range(start_i, end_i):
                s_l = lines[idx_l].strip()
                if not s_l:
                    continue
                if _h2_re.match(s_l):
                    if cur_parts:
                        sub_items.append((cur_ln, "".join(cur_parts)))
                    cur_ln = idx_l + 1
                    cur_parts = [s_l]
                elif cur_parts:
                    cur_parts.append(s_l)
            if cur_parts:
                sub_items.append((cur_ln, "".join(cur_parts)))

            consec_headless: list[tuple[int, str]] = []
            for s_ln, s_txt in sub_items:
                body_len = len(_h2_re.sub("", s_txt).strip())
                if body_len < 30:
                    continue
                if not re.search(r"(?:我|本人|自己)", s_txt):
                    consec_headless.append((s_ln, s_txt))
                    if len(consec_headless) >= 2:
                        findings.append(
                            Finding(
                                path=path_label,
                                line=consec_headless[0][0],
                                severity="medium",
                                label="personal-summary-headless-items",
                                match=consec_headless[0][1][:36],
                                excerpt="个人总结主要工作分项连续缺少第一人称主语（我/本人），疑似照搬单位宏观汇报无主句式；请逐项明确落到“我”或“本人”主语。",
                            )
                        )
                        break
                else:
                    consec_headless.clear()

        # (2) personal-plan-headless-list
        if has_shortcoming and plan_idx is not None:
            start_p = h1_positions[plan_idx][0] + 1
            end_p = h1_positions[plan_idx + 1][0] if plan_idx + 1 < len(h1_positions) else len(lines)
            raw_plan_block = [(idx_l + 1, lines[idx_l].strip()) for idx_l in range(start_p, end_p) if lines[idx_l].strip()]
            plan_block = _trim_signoff(raw_plan_block)
            item_count = 0
            for _, p_txt in plan_block:
                if _item_re.match(p_txt):
                    inline_hits = re.findall(r"[一二三四五六]是", p_txt)
                    item_count += max(1, len(inline_hits))
            if plan_block and item_count >= 2:
                first_ln_no, first_txt = plan_block[0]
                last_ln_no, last_txt = plan_block[-1]
                missing_lead = bool(_item_re.match(first_txt))
                has_inline_closer = bool(
                    re.search(r"。[ \t]*(?:新的一年|展望|今后|未来|下一步[，,]?我将(?:继续)?|总体来看|总之)", last_txt)
                )
                missing_tail = bool(_item_re.match(last_txt)) and not has_inline_closer
                if missing_lead or missing_tail:
                    reasons: list[str] = []
                    if missing_lead:
                        reasons.append("缺基于岗位现状与前文不足归因的领起句")
                    if missing_tail:
                        reasons.append("末条直接收场缺简明总结性收束语")
                    findings.append(
                        Finding(
                            path=path_label,
                            line=first_ln_no if missing_lead else last_ln_no,
                            severity="medium",
                            label="personal-plan-headless-list",
                            match=(first_txt if missing_lead else last_txt)[:36],
                            excerpt=f"个人总结下步打算清单{'且'.join(reasons)}；请在大标题下补 1 句领起句总起，并在全篇末补 1 段平实扎实的总结性收束语。",
                        )
                    )

    # 三级标题下挂四级子项（1）（2）时不得同行混排正文（真实权威公文 100% 独立成行）
    nonempty_lines = [(idx_l + 1, raw_l.strip()) for idx_l, raw_l in enumerate(lines) if raw_l.strip()]
    for i_h3 in range(len(nonempty_lines) - 1):
        lno_h3, t_h3 = nonempty_lines[i_h3]
        if not re.match(r"^\d+[\.．]\s*[^。！？；;\n]{2,28}。\s*\S.+$", t_h3):
            continue
        _, t_nxt1 = nonempty_lines[i_h3 + 1]
        if re.match(r"^（1）", t_nxt1):
            findings.append(
                Finding(
                    path=path_label,
                    line=lno_h3,
                    severity="medium",
                    label="nonleaf-h3-inline-body",
                    match=t_h3[:28],
                    excerpt="该三级标题（1.）下挂有四级子项“（1）”，不宜与正文混排在同一行；请将三级小标题独立成行（末尾不加句号），再另起段或下挂“（1）（2）”。",
                )
            )
            break

    # 默认共享信息冗余自介/机构科普拦截（内部总结/述职首句“我是××部门的一名××”或向上/内部件开篇科普“我单位作为……主管部门”）
    _ext_intro_excl_re = re.compile(r"(?:评优|先进|事迹|推荐|公开|交流|竞聘|演讲|致辞|介绍|简介|手册|指南|新闻|解读|通报|公告|通告)")
    _role_change_exempt_re = re.compile(r"(?:入职|调入|调至|调任|借调|轮岗|挂职|兼任|分管|分工|试用期)")
    _self_intro_re = re.compile(
        r"^(?:我|本人)(?:是|系|为)[^，。！？；;\n]{0,20}"
        r"(?:一名|一位|(?:部|科|处|室|中心|院|社|局|司|组|团队)的(?:一名|一位)?"
        r"[^，。！？；;\n]{0,8}(?:编辑|科员|干事|职员|员工|工程师|专员|会计|出纳|教师|老师|医生|护士|记者|主管|经理|助理|文员|技师|研究员|工作人员|负责人))"
    )
    _unit_role_lecturing_re = re.compile(
        r"^(?:我局|我委|我厅|我部|我院|我中心|我单位|本公司|本部门|本社)作为"
        r"[^，。！？；;\n]{2,26}(?:主管|职能|核心|负责)[^，。！？；;\n]{0,12}(?:部门|机关|单位|机构)"
    )
    _internal_doc_title_re = re.compile(r"(?:请示|报告|总结|情况|说明|签报|函复|复函|批复|纪要)")
    if nonempty_lines and not _ext_intro_excl_re.search(first_title_ln):
        head_body_lines = nonempty_lines[1:4] if len(nonempty_lines) > 1 else nonempty_lines[:2]
        if _ps_title_re.search(first_title_ln) and not _ps_org_excl_re.search(nonempty_head):
            for lno_si, txt_si in head_body_lines:
                if _self_intro_re.match(txt_si) and not _role_change_exempt_re.search(txt_si[:48]):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_si,
                            severity="medium",
                            label="redundant-recipient-known-intro",
                            match=txt_si[:32],
                            excerpt="内部个人总结或述职面向本单位提交，收稿人已知你的部门与岗位，首句不宜作“我是××部门的一名××”陌生人式自介；请直接从年度履职与本职工作起笔（如涉及调岗、借调或分管分工，可简要说明变动节点或分管范围）。",
                        )
                    )
                    break
        elif _internal_doc_title_re.search(first_title_ln):
            for lno_ur, txt_ur in head_body_lines:
                if _unit_role_lecturing_re.match(txt_ur):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_ur,
                            severity="medium",
                            label="redundant-recipient-known-intro",
                            match=txt_ur[:32],
                            excerpt="收文方系本系统上级或内部单位，已知本单位职能定位，开篇无需科普“我单位作为……主管部门”式默认已知信息；请删去定义垫话直切正事。",
                        )
                    )
                    break

    # 多模型质量护栏（全部经 55 篇真实权威公文语料核验 0 误报，专治弱模型漏读规则与回落 AI 惯性）
    _full_struct_txt = "\n".join(lines)
    _is_corp_only = bool(re.search(r"(?:公司|车间|部门经理|有限公司|生产部|运营部)", _full_struct_txt)) and not bool(
        re.search(r"(?:党委|党组|市委|县委|省委|区委|人民政府|国务院|中央|党支部|党总支|团委|工会)", _full_struct_txt)
    )
    if _is_corp_only:
        _comrade_re = re.compile(r"(?:各位)?同志们|各位同志")
        for lno_cm, txt_cm in nonempty_lines[:8]:
            m_cm = _comrade_re.search(txt_cm)
            if m_cm:
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_cm,
                        severity="medium",
                        label="corporate-comrade-salutation",
                        match=m_cm.group(0),
                        excerpt="企业内部讲话或材料不宜使用机关称谓“同志们/各位同志”；请改为“各位领导、各位负责人”或“各位同事”。",
                    )
                )
                break

    if delivery_mode != "review-only":
        # (a) 零误报互联网黑话单次即拦（含复盘/全链路/底层逻辑/颗粒度/拉齐/收口/打法/破局/痛点/倒逼）
        _jargon_single_re = re.compile(
            r"底层逻辑|颗粒度|拉齐|收口|打法|破局|痛点|倒逼|全链路(?!灾备|容灾|压测)|复盘(?!研讨|剖析)"
        )
        _fupan_exempt_re = re.compile(r"(?:案件|事故|演练|应急)[^。！？\n]{0,8}复盘")
        _jargon_hits_found: list[tuple[int, str]] = []
        for lno_jg, txt_jg in nonempty_lines:
            for m_jg in _jargon_single_re.finditer(txt_jg):
                tok = m_jg.group(0)
                if tok == "复盘" and _fupan_exempt_re.search(txt_jg):
                    continue
                _jargon_hits_found.append((lno_jg, tok))
                break
        if _jargon_hits_found:
            uniq_toks = list(dict.fromkeys(t for _, t in _jargon_hits_found))
            findings.append(
                Finding(
                    path=path_label,
                    line=_jargon_hits_found[0][0],
                    severity="medium",
                    label="workplace-jargon-single",
                    match="、".join(uniq_toks[:4]),
                    excerpt=f"正文出现互联网职场黑话（{'、'.join(uniq_toks[:4])}）；请改为地道公文实词（如总结梳理/全过程/核对一致/细化/汇总/做法/突破/规律/难点/推动）。",
                )
            )

        # (b) 禁用生硬【待补/待核】黑括号占位（统一改全角×+语境词）与占位符灌水
        _heavy_br_re = re.compile(r"【待(?:补|核)(?:[：:][^】\n]{0,40})?】")
        _meta_ph_re = re.compile(r"【待补[：:][^】]{14,}】|【待补[^】]*(?:可删|建议|无上年基线|没有可)】")
        for lno_mp, txt_mp in nonempty_lines:
            m_mp = _meta_ph_re.search(txt_mp)
            if m_mp:
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_mp,
                        severity="medium",
                        label="meta-placeholder-leak",
                        match=m_mp.group(0)[:36],
                        excerpt="正文内不应塞入超长说明式【待补】或“可删/建议”元提示；短缺口改用全角×+语境词，缺整段用轻括号（此处补充……），补料清单移至回复末尾。",
                    )
                )
                break
        _heavy_hits = [(lno_hb, m_hb.group(0)) for lno_hb, txt_hb in nonempty_lines for m_hb in _heavy_br_re.finditer(txt_hb)]
        if _heavy_hits:
            _hb_samples = "、".join(dict.fromkeys(tok for _, tok in _heavy_hits[:3]))
            findings.append(
                Finding(
                    path=path_label,
                    line=_heavy_hits[0][0],
                    severity="medium",
                    label="heavy-bracket-placeholder",
                    match=_hb_samples[:48],
                    excerpt="正文与版式元素禁用生硬的【待补/待核】黑括号（破坏公文版型）；短缺口统一改用全角“×”+语境词（如××字〔2026〕×号、签发人：×××、2026年×月×日、×月×日、××万元、××邮箱），缺整段用轻括号（此处补充……），并在回复末附1行定位（提示Word/WPS搜×一键定位）。",
                )
            )
        _meta_slot_ph_re = re.compile(
            r"【待补[：:](?:成文日期|发文字号|文号|签发人|发文机关|单位名称|署名|落款|姓名|联系人|联系电话|电话|印发日期)】"
        )
        _ph_count = len(re.findall(r"【待补", _meta_slot_ph_re.sub("", _full_struct_txt)))
        # Exclude standard header/signoff fullwidth-× slots when counting scattered body × bloat
        _body_for_x = re.sub(
            r"(?:签发人[：:]\s*×+|×+字〔(?:20\d{2}|×{4})〕×*号|(?:20\d{2}|×{4})年×+月×+日(?:印发)?|（?联系人[：:]×+[^）\n]{0,20}）?)",
            "",
            _full_struct_txt,
        )
        _x_span_count = len(re.findall(r"×+", _body_for_x))
        if _ph_count >= 12 or _x_span_count >= 14:
            _cnt_show = _ph_count if _ph_count >= 12 else _x_span_count
            _kind_show = "【待补】" if _ph_count >= 12 else "全角×"
            findings.append(
                Finding(
                    path=path_label,
                    line=1,
                    severity="medium",
                    label="placeholder-bloat",
                    match=f"{_kind_show}占位共{_cnt_show}处",
                    excerpt=f"正文连续塞入{_cnt_show}处{_kind_show}占位，显得空洞灌水；少料缺数稿件应按已有要点搭实精干骨架（400–650字），仅留少量关键待填位。",
                )
            )

        # (c) 段首 AI 路标词（“总的来说，”“总而言之，”）与中文句内误混散落英文单词（弱双语模型常见 P0 事故）
        _roadsign_re = re.compile(r"^(?:总的来说|总而言之)[，,]")
        for lno_rs, txt_rs in nonempty_lines:
            m_rs = _roadsign_re.match(txt_rs)
            if m_rs:
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_rs,
                        severity="medium",
                        label="ai-roadsign-word",
                        match=m_rs.group(0),
                        excerpt="段首出现“总的来说/总而言之”等 AI 路标垫话；请直接删去路标词，以实事实招直入收束。",
                    )
                )
                break
        _stray_en_re = re.compile(r"(?<=[\u4e00-\u9fff，,、；;：:“\"])\s*([a-z]{4,18})\s*(?=[\u4e00-\u9fff])")
        _stray_en_allow = {
            "docx", "xlsx", "pptx", "html", "http", "https", "json", "yaml",
            "email", "mail", "wifi", "blog", "vlog", "mini", "plus", "beta",
            "demo", "logo", "code", "open", "free", "auto", "grid", "true", "false", "null",
        }
        for lno_en, txt_en in nonempty_lines:
            if "://" in txt_en or "@" in txt_en or "`" in txt_en:
                continue
            for m_en in _stray_en_re.finditer(txt_en):
                tok_en = m_en.group(1)
                if tok_en not in _stray_en_allow:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_en,
                            severity="medium",
                            label="stray-english-word",
                            match=tok_en,
                            excerpt=f"中文公文正文夹杂未译小写英文单词“{tok_en}”；请改为地道中文表达。",
                        )
                    )
                    break
            else:
                continue
            break

        # (c2) 行文态度零误报硬护栏：批评通报和稀泥 / 个人总结自满表功 / 问责回文反指顶嘴
        _is_crit_notice = bool(
            re.search(r"(?:批评|督查|问责|典型案例|暗访|隐患|问题).{0,10}通报|通报批评", first_title_ln)
            and not re.search(r"(?:表扬|表彰|通报表扬|先进)", first_title_ln)
        )
        if _is_crit_notice:
            _soft_pad_re = re.compile(r"总体(?:平稳|向好|不错|良好)|成绩值得肯定|略有不足")
            for lno_sp, txt_sp in nonempty_lines:
                m_sp = _soft_pad_re.search(txt_sp)
                if m_sp:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_sp,
                            severity="medium",
                            label="criticism-soft-padding",
                            match=m_sp.group(0),
                            excerpt="批评/督查通报须严厉克制、直刺失职硬事实，不宜用“总体平稳/值得肯定/略有不足”替被通报对象和稀泥垫棉花。",
                        )
                    )
                    break

        if _ps_title_re.search(first_title_ln) and not _ps_org_excl_re.search(first_title_ln):
            _smug_re = re.compile(
                r"表现(?:极其|非常|十分)突出|立下(?:了)?(?:汗马)?功劳|充分展现了我(?:过硬|卓越|出色)|"
                r"堪称(?:典范|标杆|表率)|(?:缺点|不足)是太(?:过)?追求完美|工作太拼"
            )
            for lno_sm, txt_sm in nonempty_lines:
                m_sm = _smug_re.search(txt_sm)
                if m_sm:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_sm,
                            severity="medium",
                            label="personal-summary-smugness",
                            match=m_sm.group(0),
                            excerpt="个人总结/述职面向领导须潜藏谦逊、只摆实绩事实，请删去自满自吹或“太追求完美”式假不足表功表述。",
                        )
                    )
                    break

        if re.search(r"(?:整改|核查|说明|检讨|反思|答复|报告|反馈)", first_title_ln):
            _pushback_re = re.compile(
                r"上级(?:要求|标准|指标|交办|督查)(?:本身)?(?:过高|不合理|不够明确|脱离实际|过于苛刻)|"
                r"主要(?:原因)?(?:在于|是)上级|并非我(?:局|单位|部门|司)责任"
            )
            for lno_pb, txt_pb in nonempty_lines:
                m_pb = _pushback_re.search(txt_pb)
                if m_pb:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=lno_pb,
                            severity="medium",
                            label="accountability-pushback-superior",
                            match=m_pb.group(0),
                            excerpt="接上级问责/督查回文须先认账稳局、扛起主体责任，严禁反指上级标准不合理或写成争辩推责腔。",
                        )
                    )
                    break

        # (c4) 突发事件/公众通报误称受害/不适群体为“涉事学生/涉事群众”（0/187 真稿 FP）
        _victim_sheshi_re = re.compile(
            r"涉事(?:学生|儿童|幼儿|患儿|患者|伤员|伤者|受害人|受害者|遇难者|群众|居民|乘客|师生|游客|业主)"
        )
        for lno_vs, txt_vs in nonempty_lines:
            m_vs = _victim_sheshi_re.search(txt_vs)
            if m_vs:
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_vs,
                        severity="medium",
                        label="victim-labeled-sheshi",
                        match=m_vs.group(0),
                        excerpt="受影响或身体不适的学生/群众切忌称“涉事学生/涉事群众”（“涉事”仅用于责任方如涉事食堂/企业），请改称“不适学生/受影响群众”。",
                    )
                )
                break

        # (c5) 规范性文件/暂行办法准入兜底擅增本部门自设门槛（0/187 真稿 FP）
        _reg_catchall_re = re.compile(
            r"法律、?法规(?:、?规章)?(?:和|及|与)(?:本局|本委|本部门|市[\u4e00-\u9fff]{1,8}(?:局|委|办)|区[\u4e00-\u9fff]{1,8}(?:局|委|办))规定的其他条件"
        )
        for lno_rc, txt_rc in nonempty_lines:
            m_rc = _reg_catchall_re.search(txt_rc)
            if m_rc:
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_rc,
                        severity="medium",
                        label="regulation-self-catchall-barrier",
                        match=m_rc.group(0),
                        excerpt="规范性文件准入兜底严禁写“法律、法规和本局/市××局规定的其他条件”防越权增设门槛，请改为“法律、法规规定的其他条件”。",
                    )
                )
                break

        # (d) 单句极短一级大标题（如“一、检查时间\n11月10日至25日。\n二、...”或极短通知用整句套“一、二、”）
        _h1_only_re = re.compile(r"^[一二三四五六七八九十]+、[^\n]{2,14}$")
        _h1_any_re = re.compile(r"^[一二三四五六七八九十]+、")
        _nonws_total = len(re.sub(r"\s+", "", _full_struct_txt))
        _trivial_h1_hit = False
        for i_th in range(len(nonempty_lines) - 2):
            lno_th, t_h1 = nonempty_lines[i_th]
            _, t_b1 = nonempty_lines[i_th + 1]
            _, t_nxt = nonempty_lines[i_th + 2]
            if (
                _h1_only_re.match(t_h1)
                and not t_h1.endswith("。")
                and not _h1_any_re.match(t_b1)
                and len(t_b1) <= 16
                and _h1_only_re.match(t_nxt)
                and not t_nxt.endswith("。")
            ):
                findings.append(
                    Finding(
                        path=path_label,
                        line=lno_th,
                        severity="medium",
                        label="trivial-single-line-h1",
                        match=f"{t_h1} / {t_b1}",
                        excerpt="不应为一句十余字的短句单独竖立一级大标题（如“一、检查时间”下仅一行日期）；请将时间范围自然融入首段导语。",
                    )
                )
                _trivial_h1_hit = True
                break
        if (
            not _trivial_h1_hit
            and _nonws_total <= 260
            and "通知" in first_title_ln
            and not re.search(r"(?:纪要|批复|决定|命令|第[一二三]条|转发|批转|任免)", first_title_ln)
        ):
            _sent_h1_lines = [
                (ln, tx)
                for ln, tx in nonempty_lines
                if _h1_any_re.match(tx)
                and tx.endswith("。")
                and len(tx) >= 16
                and "。" not in tx[:12]
                and (tx.find("。") == len(tx) - 1 or tx.find("。") >= 14 or tx.startswith(("一、请", "二、逾期", "二、请")))
            ]
            if len(_sent_h1_lines) >= 2:
                findings.append(
                    Finding(
                        path=path_label,
                        line=_sent_h1_lines[0][0],
                        severity="medium",
                        label="trivial-single-line-h1",
                        match=_sent_h1_lines[0][1][:28],
                        excerpt="极短通知宜用自然段直写，不宜把一两句事项直接套上“一、二、”一级大标题。",
                    )
                )

    return findings


def _find_period_outside_parens(text: str) -> int:
    depth = 0
    for idx, ch in enumerate(text):
        if ch in "（(":
            depth += 1
        elif ch in "）)":
            depth = max(0, depth - 1)
        elif depth == 0 and ch == "。":
            return idx
    return -1


def actionability_and_subheading_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """核查小标题写成句中片段、空洞口号措施、整改/实施/下步缺执行主体及隐性权责陷阱（55篇真稿零误报校准）。"""

    findings: list[Finding] = []
    lines = source.lines_to_scan
    is_statutory = sum(1 for ln in lines if STATUTORY_ARTICLE_LINE_PATTERN.match(ln.strip())) >= 3
    first_nonempty = next((ln.strip() for ln in lines if ln.strip()), "")
    is_qingshi = first_nonempty.endswith("请示")
    is_peer_han = first_nonempty.endswith("函") and not first_nonempty.endswith("复函")
    is_standalone_measure_doc = bool(_STANDALONE_MEASURE_TITLE_RE.search(first_nonempty)) and not any(
        re.match(r"^[一二三四五六七八九十]+、", ln.strip()) and _MEASURE_SEC_TITLE_RE.search(ln.strip())
        for ln in lines
    )

    in_measure_sec = is_standalone_measure_doc
    sec_title = first_nonempty if is_standalone_measure_doc else ""
    sec_items: list[tuple[int, str, str]] = []
    cur_start: int | None = None
    cur_lvl: str = ""
    cur_parts: list[str] = []

    def _flush_item() -> None:
        nonlocal cur_start, cur_lvl, cur_parts
        if cur_start is not None and cur_parts:
            combined = "".join(cur_parts)
            if len(combined) >= 24:
                sec_items.append((cur_start, combined, cur_lvl))
        cur_start, cur_lvl, cur_parts = None, "", []

    def _flush_section() -> None:
        _flush_item()
        if len(sec_items) >= 2 and (_MEASURE_SEC_TITLE_RE.search(sec_title) or is_standalone_measure_doc):
            unowned = [
                item
                for item in sec_items
                if _MEASURE_ACTION_VERB_RE.search(item[1]) and not _MEASURE_ACTOR_RE.search(item[1])
            ]
            if len(unowned) >= 2 and len(unowned) / len(sec_items) >= 0.6:
                findings.append(
                    Finding(
                        path=path_label,
                        line=unowned[0][0],
                        severity="medium",
                        label="unowned-remediation-measure",
                        match=f"{sec_title[:16]}（{len(unowned)}/{len(sec_items)}项缺执行主体）",
                        excerpt="该措施分节多项内容仅机械罗列动作而未写明组织或岗位执行主体（见物不见人），请在零虚构前提下补清由谁牵头、组织何类人员排查处置及由谁复核销号。",
                    )
                )
        if _HEADLESS_LIST_SEC_RE.search(sec_title):
            # 1) 连续 >=4 项三级 `1. 2. 3. 4.` 行动项均无问题靶点（典型“无头报菜名”流水账）
            h3_run: list[tuple[int, str]] = []
            headless_hit: list[tuple[int, str]] | None = None
            for lno, txt, lvl in sec_items:
                if lvl == "h3":
                    h3_run.append((lno, txt))
                else:
                    if len(h3_run) >= 4 and all(not _TARGET_ANCHOR_RE.search(t[:60]) for _, t in h3_run):
                        headless_hit = list(h3_run)
                        break
                    h3_run = []
            if headless_hit is None and len(h3_run) >= 4 and all(
                not _TARGET_ANCHOR_RE.search(t[:60]) for _, t in h3_run
            ):
                headless_hit = list(h3_run)
            # 2) 或连续 >=4 项等重短小二级/独立一级项（无主次展开且均无问题靶点）
            if headless_hit is None:
                same_lv = [
                    (lno, txt)
                    for lno, txt, lvl in sec_items
                    if lvl == ("h1" if is_standalone_measure_doc else "h2")
                ]
                if len(same_lv) >= 4:
                    lens = [len(t) for _, t in same_lv]
                    max_l = max(lens)
                    min_l = min(lens)
                    if (
                        max_l <= 220
                        and max_l > 0
                        and (min_l / max_l) >= 0.35
                        and all(not _TARGET_ANCHOR_RE.search(t[:60]) for _, t in same_lv)
                    ):
                        headless_hit = same_lv
            if headless_hit:
                findings.append(
                    Finding(
                        path=path_label,
                        line=headless_hit[0][0],
                        severity="medium",
                        label="headless-action-list",
                        match=f"{sec_title[:16]}（连续{len(headless_hit)}项无靶点均列）",
                        excerpt="该措施分节连续均匀列项且均未点明对应的问题靶点（疑似无头“报菜名”流水账）；建议按收稿方核心关切合并去重、分清主次，每项先立问题靶点再落举措、实效与预防措施。",
                    )
                )

    for idx, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not s:
            continue
        q_spans = source.quoted_spans[idx - 1] if idx - 1 < len(source.quoted_spans) else []
        code_spans = inline_code_spans(raw)

        if re.match(r"^[一二三四五六七八九十]+、", s):
            if is_standalone_measure_doc:
                _flush_item()
                cur_start = idx
                cur_lvl = "h1"
                cur_parts = [s]
            else:
                _flush_section()
                sec_items = []
                in_measure_sec = bool(_MEASURE_SEC_TITLE_RE.search(s) or _HEADLESS_LIST_SEC_RE.search(s))
                sec_title = s
        elif in_measure_sec:
            if re.match(r"^(?:特此|附件[：:]|\d{4}年\d{1,2}月\d{1,2}日$)", s):
                _flush_section()
                sec_items = []
                in_measure_sec = False
            elif re.match(r"^（[一二三四五六七八九十]+）", s):
                _flush_item()
                cur_start = idx
                cur_lvl = "h2"
                cur_parts = [s]
            elif re.match(r"^\d+\.(?!\d)", s):
                _flush_item()
                cur_start = idx
                cur_lvl = "h3"
                cur_parts = [s]
            elif cur_start is not None:
                cur_parts.append(s)

        # 1. 小标题写成句中一段话 / 叙事句 / 残缺片段
        if not is_statutory and _SUBHEAD_INLINE_RE.match(s) and not s.startswith("附件"):
            m_pre = _SUBHEAD_INLINE_RE.match(s)
            assert m_pre is not None
            rest = s[m_pre.end() :]
            dot = _find_period_outside_parens(rest)
            if 0 < dot < len(rest) - 1 and dot <= 65:
                lead = rest[:dot]
                is_narr_lead = (
                    (
                        _SUBHEAD_NARR_OPEN_RE.match(lead)
                        and (len(lead) >= 16 or "，" in lead or _SUBHEAD_FRAGMENT_END_RE.search(lead))
                    )
                    or bool(_SUBHEAD_EXTRA_NARR_RE.match(lead))
                    or (len(lead) >= 28 and "，" in lead and _SUBHEAD_NARR_VERB_RE.search(lead))
                    or (
                        len(lead) <= 24
                        and _SUBHEAD_FRAGMENT_END_RE.search(lead)
                        and re.match(r"^(?:针对|关于|在|对|围绕)", lead)
                    )
                )
                if is_narr_lead:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx,
                            severity="medium",
                            label="subheading-narrative-sentence",
                            match=s[: m_pre.end() + dot + 1][:48],
                            excerpt="疑似将小标题写成正文叙事句或残缺片段；小标题应依场景凝练提炼本段主旨（回顾用概括式、实施/下步用推进式、答复/章目用主题式，通常6–20字），具体事实与动作请另起完整句展开。",
                        )
                    )
            elif dot == -1 and _SUBHEAD_STANDALONE_RE.match(s) and not rest.endswith(("：", ":")):
                if (
                    (_SUBHEAD_NARR_OPEN_RE.match(rest) and _SUBHEAD_FRAGMENT_END_RE.search(rest))
                    or (len(rest) >= 32 and "，" in rest and _SUBHEAD_NARR_VERB_RE.search(rest))
                ):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx,
                            severity="medium",
                            label="subheading-narrative-sentence",
                            match=s[:48],
                            excerpt="该独立小标题疑似写成正文叙事句或残缺状语；小标题应依场景凝练提炼本节主旨（概括式/推进式/主题式），不宜直接截取正文细节。",
                        )
                    )

        # 2. 空洞口号措施段（兼查“见事不见人”与“见人不见具体事”）
        if in_measure_sec or re.match(r"^(?:下一步|下步|今后)", s):
            slogan_hits = sum(1 for pat in _HOLLOW_SLOGAN_PATTERNS if pat.search(s))
            if slogan_hits >= 2 and not re.search(r"\d", s):
                has_actor = bool(_MEASURE_ACTOR_RE.search(s))
                if not has_actor:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx,
                            severity="medium",
                            label="hollow-slogan-measure",
                            match=s[:48],
                            excerpt="措施段堆叠泛化口号且缺少具体责任岗位与可核验动作，请拆落至牵头人、责任岗位、具体做法与验收销号方式。",
                        )
                    )
                elif not _CONCRETE_DELIVERABLE_RE.search(s) and (slogan_hits >= 3 or len(s) <= 95):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx,
                            severity="medium",
                            label="hollow-slogan-measure",
                            match=s[:48],
                            excerpt="该措施段虽写明责任主体但堆叠泛化口号、缺少具体办理事项与验收标准（见人不见具体事），请写实具体动作、节点与复核销号方式。",
                        )
                    )

        # 2b. 万能虚帽空标题（不含任何业务实词的套话并列标题）
        if not is_statutory and _CLICHE_HEADING_RE.match(s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx,
                    severity="medium",
                    label="cliche-section-heading",
                    match=s[:48],
                    excerpt="该小标题为不含业务实词的万能套话帽，请改为带具体事项的业务化标题，并保持同级标题维度一致。",
                )
            )

        # 3. 隐性权责陷阱
        for pat, msg in _IMPLICIT_AUTHORITY_PATTERNS:
            for m_imp in pat.finditer(raw):
                if inside_spans(q_spans, m_imp.start(), m_imp.end()) or inside_spans(
                    code_spans, m_imp.start(), m_imp.end()
                ):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label="implicit-authority-risk",
                        match=m_imp.group(0)[:48],
                        excerpt=msg,
                    )
                )
        if is_qingshi:
            for m_q in _QINGSHI_IMPLICIT_AUTH_RE.finditer(raw):
                if inside_spans(q_spans, m_q.start(), m_q.end()) or inside_spans(
                    code_spans, m_q.start(), m_q.end()
                ):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label="implicit-authority-risk",
                        match=m_q.group(0)[:48],
                        excerpt="请示文种中疑似隐性越权代拍板或催促上级；待批事项应用“拟/建议”并平稳报请批示。",
                    )
                )
        if is_peer_han:
            for m_h in _PEER_HAN_IMPLICIT_AUTH_RE.finditer(raw):
                if inside_spans(q_spans, m_h.start(), m_h.end()) or inside_spans(
                    code_spans, m_h.start(), m_h.end()
                ):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=idx,
                        severity="medium",
                        label="implicit-authority-risk",
                        match=m_h.group(0)[:48],
                        excerpt="平级商洽函中疑似混入下行命令或问责语气；请改用平等商请表述。",
                    )
                )

    _flush_section()

    # 4. 小段落机械按日期记流水账检测（豁免大事记/日程/突发续报/规章条文等文种）
    if not is_statutory and not _CHRONO_EXEMPT_TITLE_RE.search(first_nonempty):
        consec_date_paras: list[tuple[int, str]] = []
        reported_consec = False
        for idx, raw in enumerate(lines, start=1):
            s = raw.strip()
            if not s or s.startswith("|") or s.startswith("附件") or re.match(r"^\d{4}年\d{1,2}月\d{1,2}日$", s):
                consec_date_paras = []
                continue
            if len(s) >= 45 and not re.match(r"^(?:[一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|\d+\.)", s):
                open_dates = list(dict.fromkeys(_SENTENCE_OPEN_DATE_RE.findall(s)))
                if len(open_dates) >= 3:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx,
                            severity="medium",
                            label="chronological-log-dump",
                            match="、".join(open_dates[:3]) + "流水账",
                            excerpt="该段落连续按多个日期平铺零散过程（疑似记流水账）；请按业务主题与主次轻重归并提炼结果，删去无关紧要的内部过程日期。",
                        )
                    )
            m_po = _PARA_OPEN_DATE_RE.match(s)
            if m_po and len(s) <= 110:
                consec_date_paras.append((idx, m_po.group(1)))
                if len(consec_date_paras) >= 3 and not reported_consec:
                    uniq_d = list(dict.fromkeys(d for _, d in consec_date_paras))
                    if len(uniq_d) >= 3:
                        findings.append(
                            Finding(
                                path=path_label,
                                line=consec_date_paras[0][0],
                                severity="medium",
                                label="chronological-log-dump",
                                match="、".join(uniq_d[:3]) + "分段流水账",
                                excerpt="连续多段以日期开头平铺零散工作记录（疑似记流水账）；建议按业务主题归类合并并突出办理结果与卡点。",
                            )
                        )
                        reported_consec = True
            else:
                consec_date_paras = []

    return findings


def _is_valid_cn_idcard(code: str) -> bool:
    """校验 18 位中国居民身份证号 ISO 7064:1983 MOD 11-2 校验位，过滤普通 18 位办件编号。"""
    if len(code) != 18 or not code[:17].isdigit():
        return False
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    check_map = "10X98765432"
    total = sum(int(code[i]) * weights[i] for i in range(17))
    return code[17].upper() == check_map[total % 11]


def _normalize_for_public_scan(text: str) -> str:
    """将全角数字/字母/连字符归一化为半角，并剔除零宽字符，防止外发脱敏扫描漏检。"""
    trans = str.maketrans("０１２３４５６７８９Ｘｘ－—–　", "0123456789Xx--- ")
    cleaned = text.translate(trans)
    return re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]", "", cleaned)


def public_release_leak_findings(path_label: str, source: ScanSource) -> list[Finding]:
    """对外公开发布稿件（--public）的常见未脱敏隐私与显式密级标头线索辅助检查。"""

    findings: list[Finding] = []
    phone_re = re.compile(r"(?<!\d)(?:\+?86[\s-]?)?1[3-9]\d(?:[\s-]?\d{4}){2}(?!\d)")
    idcard_re = re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")
    addr_re = re.compile(r"[\u4e00-\u9fff]{2,8}\d+(?:号|栋|幢|楼)(?:\d+(?:栋|幢|楼))?(?:\d+单元)?\d+室")
    public_office_addr_re = re.compile(
        r"(?:政务大楼|政务大厅|政务服务中心|行政服务中心|市民中心|便民服务中心|办公楼|综合楼|行政楼|信息中心|教学楼|实验楼|科研楼|门诊楼|住院部)"
    )
    internal_re = re.compile(
        r"(?:仅供内部(?:掌握|参考|使用)?|内部掌握|内部资料|内部文件|勿对外公开|勿公开|不得外传|请勿外传|此件不(?:予)?公开|"
        r"密级\s*[：:]\s*(?:绝密|机密|秘密|国家秘密|工作秘密)|"
        r"(?:绝密|机密|秘密|国家秘密|工作秘密)\s*[★▲●]\s*(?:\d+\s*[年月]|长期|永久)?|"
        r"^\s*(?:国家秘密|工作秘密|内部秘密)\s*$|"
        r"绝密|(?<!商业)(?<!技术)机密|"
        r"(?<!国家)(?<!商业)(?<!技术)(?<!工作)(?<!保守)秘密(?!保护|法|或者|、商业秘密|义务|投票|选举|侦查|渠道))"
    )
    internal_rhetoric_re = re.compile(
        r"(?:(?:严防|防止|避免)(?:引发)?(?:负面传播|矛盾升级|过度炒作|连锁反应)|倒逼基层|"
        r"按[×某\u4e00-\u9fff]{1,4}(?:省长|副省长|市长|副市长|书记|副书记|县长|副县长|区长|副区长|厅长|副厅长|局长|副局长|主任)批示要求)"
    )
    idcard_ctx_re = re.compile(r"(?:身份证(?:号|号码)?|公民身份号码|证件(?:号|号码)|身份号码)[ \t]{0,4}[：:为是]?[ \t]{0,4}$")
    non_id_code_ctx_re = re.compile(
        r"(?:统一社会信用代码|信用代码|项目代码|项目编号|办件编号|受理编号|备案号|登记号|批准文号|许可证号|证书编号|流水号|订单号|合同编号|银行账号|账号|卡号)[ \t]{0,4}[：:为是]?[ \t]{0,4}$"
    )
    for idx, line in enumerate(source.lines):
        line_no = idx + 1
        norm_line = _normalize_for_public_scan(line)
        for severity, label, pat, msg in (
            ("high", "public-leak-idcard", idcard_re, "对外公开稿件疑似包含未脱敏身份证号，请立即脱敏或删除。"),
            ("high", "public-leak-phone", phone_re, "对外公开稿件疑似包含未脱敏个人手机号（若系单位公开业务手机请确认，否则脱敏或改留座机/热线）。"),
            ("medium", "public-leak-address", addr_re, "对外公开稿件疑似包含精确到户室的个人住址，请核对是否需要脱敏。"),
            ("high", "public-leak-internal-marker", internal_re, "对外公开稿件疑似残留内部掌握/密级标记，请剥离并按保密流程人工复核。"),
            ("medium", "public-leak-internal-rhetoric", internal_rhetoric_re, "对外公开稿件疑似残留内部协调处置、传播应对、考核施压或领导内部批示流转话术，请按对外公开边界剥离改写。"),
        ):
            scan_target = norm_line
            for m in pat.finditer(scan_target):
                if label == "public-leak-idcard":
                    prefix = scan_target[max(0, m.start() - 16) : m.start()]
                    if non_id_code_ctx_re.search(prefix):
                        continue
                    if not idcard_ctx_re.search(prefix) and not _is_valid_cn_idcard(m.group(0)):
                        continue
                if label == "public-leak-address" and public_office_addr_re.search(
                    scan_target[max(0, m.start() - 8) : m.end()]
                ):
                    continue
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_no,
                        severity=severity,
                        label=label,
                        match=m.group(0),
                        excerpt=msg,
                    )
                )
    # 未作出行政处罚决定的立案调查公开通告，表格直出自然人全名提示脱敏（如“张某”）
    full_pub_txt = "\n".join(source.lines)
    if re.search(r"(?:立案调查|调查取证阶段|尚未作出(?:行政)?处罚决定|正在调查处理)", full_pub_txt):
        name_col_idx: int | None = None
        for idx, line in enumerate(source.lines):
            s_ln = line.strip()
            if not (s_ln.startswith("|") and s_ln.endswith("|")):
                name_col_idx = None
                continue
            cells = [c.strip() for c in s_ln.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) for c in cells if c):
                continue
            if name_col_idx is None:
                for ci, cell in enumerate(cells):
                    if re.search(r"(?:经营者|当事人|涉事人|负责人|违法人员|摊主)", cell):
                        name_col_idx = ci
                        break
                continue
            if name_col_idx < len(cells):
                val_c = re.sub(r"[*`\s]", "", cells[name_col_idx])
                if (
                    re.fullmatch(r"[\u4e00-\u9fff]{2,3}", val_c)
                    and "某" not in val_c
                    and not re.search(r"(?:公司|店铺|商行|超市|市场|中心|工厂|企业|药房|饭店|餐厅|摊位|部|厂|店|铺|行)$", val_c)
                ):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=idx + 1,
                            severity="medium",
                            label="public-pending-case-full-name",
                            match=val_c,
                            excerpt="公开通告尚处立案调查取证阶段、未作出行政处罚决定时，表格直出自然人全名存在未定性先示众与个人信息风险；建议匿名化为“张某”等，表内保留“涉嫌”表述，待处罚决定生效后再依法公示。",
                        )
                    )
                    break
    return findings


def _mask_non_prose_spans(
    line: str,
    quoted_spans: list[tuple[int, int]] | None = None,
    *,
    mask_titles: bool = False,
) -> str:
    """将行内代码、指定引文与书名号替换为等长空格，避免统计辅助检查误报。"""

    chars = list(line)
    spans = list(inline_code_spans(line))
    if quoted_spans:
        spans.extend(quoted_spans)
    if mask_titles:
        spans.extend((m.start(), m.end()) for m in BOOK_TITLE_SPAN_PATTERN.finditer(line))
    for left, right in spans:
        for idx in range(max(0, left), min(len(chars), right)):
            chars[idx] = " "
    return "".join(chars)


def jinxing_verb_density_findings(
    path_label: str,
    source: ScanSource,
    delivery_mode: str = "generic",
) -> list[Finding]:
    """同段密集连用 3 次及以上“进行+动词”时提示精简，不误杀单次正式表达。"""

    findings: list[Finding] = []
    para_lines: list[tuple[int, str]] = []

    def flush_paragraph() -> None:
        if not para_lines:
            return
        hits: list[tuple[int, int, str]] = []
        offset = 0
        for lno, masked in para_lines:
            for match in JINXING_VERB_PATTERN.finditer(masked):
                hits.append((lno, offset + match.start(), match.group(0)))
            offset += len(masked) + 1
        has_local_cluster = any(
            hits[idx + JINXING_PARAGRAPH_THRESHOLD - 1][1] - hits[idx][1] <= JINXING_CLUSTER_WINDOW_CHARS
            for idx in range(len(hits) - JINXING_PARAGRAPH_THRESHOLD + 1)
        )
        if len(hits) >= JINXING_LONG_OR_STATUTORY_THRESHOLD or (
            len(hits) >= JINXING_PARAGRAPH_THRESHOLD and has_local_cluster
        ):
            preview = hits[: JINXING_PARAGRAPH_THRESHOLD]
            findings.append(
                Finding(
                    path=path_label,
                    line=hits[0][0],
                    severity="low",
                    label="jinxing-verb-density",
                    match=" / ".join(word for _lno, _pos, word in preview),
                    excerpt=(
                        f"本段密集连用 {len(hits)} 次“进行+动词”，可改用直接动词"
                        "（如将“进行了排查、梳理和整改”改为“排查、梳理并整改”）；"
                        "单次合规正式表达（如“依法进行审查”）保留。"
                    ),
                )
            )
        para_lines.clear()

    fence_marker: str | None = None
    for line_index, line in enumerate(source.lines_to_scan):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker:
            flush_paragraph()
            continue
        if fence_marker is not None:
            continue
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            continue
        if (
            STATUTORY_ARTICLE_LINE_PATTERN.match(stripped)
            or is_plain_section_heading(stripped)
            or (
                DECIMAL_OUTLINE_HEADING_PATTERN.match(stripped)
                and len(re.sub(r"\s+", "", stripped)) <= 45
                and not stripped.endswith(("。", "！", "？", "；", ";"))
            )
        ):
            flush_paragraph()
        quoted = (
            source.quoted_spans[line_index]
            if delivery_mode == "review-only" and line_index < len(source.quoted_spans)
            else None
        )
        para_lines.append((line_index + 1, _mask_non_prose_spans(line, quoted)))
        if stripped.endswith(("。", "！", "？")):
            flush_paragraph()
    flush_paragraph()
    return findings


def stacked_de_modifier_findings(
    path_label: str,
    source: ScanSource,
) -> list[Finding]:
    """单分句连续出现 4 个及以上“的”字层叠定语时提示拆顺，跳过代码、引文和书名号。"""

    findings: list[Finding] = []
    fence_marker: str | None = None
    for line_index, line in enumerate(source.lines_to_scan):
        is_marker, fence_marker = fence_marker_transition(fence_marker, line)
        if is_marker or fence_marker is not None:
            continue
        quoted = source.quoted_spans[line_index] if line_index < len(source.quoted_spans) else None
        masked = _mask_non_prose_spans(line, quoted, mask_titles=True)
        for clause in CLAUSE_SPLIT_PATTERN.split(masked):
            compact = clause.strip()
            cleaned = LEXICAL_DE_WORDS_RE.sub(lambda m: " " * len(m.group(0)), compact)
            de_count = cleaned.count("的")
            if de_count < STACKED_DE_CLAUSE_THRESHOLD:
                continue
            if "、" in cleaned:
                items = [part.strip() for part in cleaned.split("、") if part.strip()]
                if len(items) >= 3 and max(part.count("的") for part in items) < STACKED_DE_CLAUSE_THRESHOLD and de_count < STACKED_DE_CLAUSE_THRESHOLD + 2:
                    continue
            snippet = compact if len(compact) <= 60 else compact[:57] + "..."
            findings.append(
                Finding(
                    path=path_label,
                    line=line_index + 1,
                    severity="low",
                    label="stacked-de-modifier",
                    match=snippet,
                    excerpt="分句定语“的”字层叠较多，建议拆顺主谓宾以提高公文可读性。",
                )
            )
            break
    return findings


def aggregate_findings(
    path_label: str,
    source: ScanSource,
    include_format: bool,
    include_structure: bool,
    delivery_mode: str,
    allow_markdown: bool = False,
    attachment_boundary: dict[int, int] | None = None,
    public_release: bool = False,
    decimal_chapters: set[str] | None = None,
) -> list[Finding]:
    """按固定顺序汇总格式、结构、标题和术语检查。"""

    findings: list[Finding] = []
    if include_format:
        findings.extend(calendar_and_pct_findings(path_label, source))
        findings.extend(arithmetic_deadline_and_authority_findings(path_label, source))
        findings.extend(
            frequent_list_marker_findings(
                path_label,
                source.lines_to_scan,
                allow_markdown,
                attachment_boundary,
                decimal_chapters=decimal_chapters,
            )
        )
        if delivery_mode in {"draft-body", "gap-note-allowed"}:
            if not allow_markdown:
                findings.extend(postscript_heading_format_findings(path_label, source))
            findings.extend(title_and_signoff_findings(path_label, source))
    if include_structure:
        findings.extend(duplicate_findings(path_label, source.lines_to_scan))
        findings.extend(repeated_number_findings(path_label, source.lines_to_scan))
        findings.extend(numbering_sequence_findings(path_label, source.lines_to_scan))
        findings.extend(hierarchy_balance_findings(path_label, source.lines_to_scan))
        findings.extend(actionability_and_subheading_findings(path_label, source))
        findings.extend(cold_audit_precision_findings(path_label, source, delivery_mode=delivery_mode))
        findings.extend(
            structured_smell_findings(path_label, source.text_to_scan, source.lines_to_scan)
        )
        findings.extend(jinxing_verb_density_findings(path_label, source, delivery_mode))
        findings.extend(stacked_de_modifier_findings(path_label, source))
        if delivery_mode in {"draft-body", "gap-note-allowed"}:
            findings.extend(unresolved_state_chain_findings(path_label, source))
    if public_release:
        findings.extend(public_release_leak_findings(path_label, source))
    if delivery_mode in {"draft-body", "gap-note-allowed"}:
        findings.extend(duplicate_title_findings(path_label, source.lines_to_scan))
    findings.extend(paired_skeleton_findings(path_label, source, delivery_mode))
    findings.extend(official_idiom_overuse_findings(path_label, source, delivery_mode))
    findings.extend(repeat_term_findings(path_label, source, delivery_mode))
    return findings


def unique_findings(findings: Iterable[Finding]) -> list[Finding]:
    """按原有稳定键去重，并保持首次出现顺序。"""

    result: list[Finding] = []
    seen: set[tuple[str, int, str, str, str]] = set()
    for item in findings:
        key = (item.path, item.line, item.severity, item.label, item.match)
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def scan(
    path_label: str,
    text: str,
    include_format: bool = False,
    include_structure: bool = False,
    delivery_mode: str = "generic",
    allow_markdown: bool = False,
    public_release: bool = False,
) -> list[Finding]:
    """编排一次完整扫描，不在此处实现具体检测职责。"""

    if delivery_mode not in DELIVERY_MODES:
        raise ValueError(f"unsupported delivery mode: {delivery_mode}")
    if len(text) > MAX_SCAN_CHARS:
        raise InputReadError(f"扫描输入超过上限（{MAX_SCAN_CHARS} 字符）: {path_label}")

    # Review comments are a separate deliverable, not the manuscript body.
    allow_markdown = allow_markdown or delivery_mode == "review-only"

    source = prepare_scan_source(text, delivery_mode)
    pattern_sets = prepare_pattern_sets(include_format, delivery_mode, allow_markdown)
    attachment_boundary: dict[int, int] = {}
    decimal_chapters = decimal_outline_chapters(source.lines_to_scan)
    findings = unexpected_external_note_findings(path_label, source, delivery_mode)
    findings.extend(
        external_note_boundary_findings(
            path_label,
            source,
            delivery_mode,
            allow_markdown=allow_markdown,
        )
    )
    findings.extend(
        primary_line_findings(
            path_label,
            source,
            pattern_sets,
            include_format,
            delivery_mode,
            allow_markdown,
            attachment_boundary,
            decimal_chapters=decimal_chapters,
        )
    )
    findings.extend(
        delivery_section_findings(
            path_label,
            source,
            pattern_sets.delivery_absolute,
            delivery_mode,
        )
    )
    if delivery_mode in {"draft-body", "gap-note-allowed"}:
        findings.extend(protective_state_findings(path_label, source))
        findings.extend(cross_line_stacked_hedging_findings(path_label, source))
        findings.extend(overused_safe_word_findings(path_label, source))
    findings.extend(
        aggregate_findings(
            path_label,
            source,
            include_format,
            include_structure,
            delivery_mode,
            allow_markdown,
            attachment_boundary,
            public_release=public_release,
            decimal_chapters=decimal_chapters,
        )
    )
    return unique_findings(findings)


def print_text(findings: Iterable[Finding]) -> None:
    for item in findings:
        print(printable(f"{item.path}:{item.line}: {item.severity}: {item.label}: {item.match}"))
        print(printable(f"  {item.excerpt}"))


def build_argument_parser() -> argparse.ArgumentParser:
    """建立 CLI 参数解析器；参数名和帮助文本保持兼容。"""

    parser = argparse.ArgumentParser(description="Warn about Chinese official-writing prose risks.")
    parser.add_argument("files", nargs="+", help="Text/Markdown/DOCX files to scan, or '-' for stdin.")
    parser.add_argument("--encoding", help="Encoding for plain-text files.")
    parser.add_argument("--json", action="store_true", help="Emit JSON findings.")
    parser.add_argument("--format", action="store_true", help="Also scan punctuation, number, list-marker, emoji, explicit DOCX zero-font-size risks, and DOCX review-residue counts.")
    parser.add_argument("--allow-markdown", action="store_true", help="Treat Markdown formatting as explicitly requested; keep other prose and delivery checks.")
    parser.add_argument("--structure", action="store_true", help="Also scan repeated matters across paragraphs (bounded) and other structure risks.")
    parser.add_argument("--public", action="store_true", help="Scan public-release drafts for unmasked phone numbers, ID cards, apartment addresses, and internal/secret markers.")
    parser.add_argument(
        "--delivery-mode",
        choices=DELIVERY_MODES,
        default="generic",
        help="Opt in to mode-aware delivery checks; default generic keeps existing lint behavior.",
    )
    parser.add_argument("--strict", action="store_true", help="Return exit code 1 when findings exist.")
    parser.add_argument(
        "--fail-on",
        choices=("low", "medium", "high"),
        default="low",
        help="With --strict, fail only when findings at this severity or higher exist.",
    )
    return parser


def scan_input_files(
    file_args: Iterable[str],
    encoding: str | None,
    include_format: bool,
    include_structure: bool,
    delivery_mode: str,
    allow_markdown: bool = False,
    public_release: bool = False,
) -> tuple[list[Finding], bool]:
    """读取并扫描全部输入文件，同时保留是否发生读取错误。"""

    all_findings: list[Finding] = []
    had_read_error = False
    for file_arg in file_args:
        docx_format_findings: list[Finding] = []
        try:
            path_label, text = read_text(
                file_arg, encoding,
                docx_format_findings=docx_format_findings if (include_format or public_release) else None,
            )
        except InputReadError as exc:
            print(printable(format_cli_error(exc)), file=sys.stderr)
            had_read_error = True
            continue
        if public_release and not include_format:
            docx_format_findings = [f for f in docx_format_findings if f.label == "docx-review-residue"]
        try:
            findings = scan(
                path_label,
                text,
                include_format=include_format,
                include_structure=include_structure,
                delivery_mode=delivery_mode,
                allow_markdown=allow_markdown,
                public_release=public_release,
            )
        except InputReadError as exc:
            print(printable(format_cli_error(exc)), file=sys.stderr)
            had_read_error = True
            continue
        all_findings.extend(findings)
        all_findings.extend(docx_format_findings)
        if public_release and file_arg != "-" and Path(file_arg).suffix.lower() == ".docx":
            try:
                all_findings.extend(
                    scan_docx_public_aux_parts(
                        Path(file_arg),
                        include_headers_footers=False,
                        include_notes=False,
                        include_hidden_main=False,
                    )
                )
            except InputReadError as exc:
                print(printable(format_cli_error(exc)), file=sys.stderr)
                had_read_error = True
    return unique_findings(all_findings), had_read_error


def emit_findings(findings: list[Finding], emit_json: bool, had_read_error: bool) -> None:
    """按既有文本或 JSON 协议输出扫描结果。"""

    if emit_json:
        print(
            printable(
                json.dumps(
                    [asdict(item) for item in findings],
                    ensure_ascii=False,
                    indent=JSON_INDENT,
                )
            )
        )
    elif findings:
        print_text(findings)
    elif not had_read_error:
        print("No prose risks found.")


def determine_exit_code(
    findings: list[Finding],
    had_read_error: bool,
    strict: bool,
    fail_on: str,
) -> int:
    """根据读取状态和严格模式计算兼容退出码。"""

    if had_read_error:
        return EXIT_INPUT_ERROR
    if strict:
        threshold = SEVERITY_RANK[fail_on]
        return (
            EXIT_STRICT_FINDING
            if any(SEVERITY_RANK[item.severity] >= threshold for item in findings)
            else EXIT_SUCCESS
        )
    return EXIT_SUCCESS


def main(argv: list[str] | None = None) -> int:
    """编排 CLI 参数、扫描、输出和退出码。"""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_argument_parser().parse_args(argv)
    try:
        all_findings, had_read_error = scan_input_files(
            args.files,
            args.encoding,
            args.format,
            args.structure,
            args.delivery_mode,
            args.allow_markdown,
            args.public,
        )
        emit_findings(all_findings, args.json, had_read_error)
        return determine_exit_code(all_findings, had_read_error, args.strict, args.fail_on)
    except BrokenPipeError:
        return EXIT_SUCCESS
    except KeyboardInterrupt as exc:
        print(printable(format_cli_error(exc)), file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(printable(format_cli_error(exc)), file=sys.stderr)
        return EXIT_INPUT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
