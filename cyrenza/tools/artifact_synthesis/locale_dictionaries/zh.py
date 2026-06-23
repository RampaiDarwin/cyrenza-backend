"""Chinese (zh, simplified) locale dictionary for the artifact-synthesis
quality gate.

Phase 8 Extension Wave 6.4. Vocabulary curated against mainland
business + legal writing (新华社, CSRC notices, Supreme People's
Court rulings). Chinese is whitespace-free so all matches are
substring-based.
"""

from __future__ import annotations

import re

HEDGE_VERBS: frozenset[str] = frozenset(
    {
        "实现",
        "实现了",  # achieved
        "扩大",
        "扩大了",  # expanded
        "收购",
        "收购了",  # acquired
        "发布",
        "发布了",  # launched
        "报告",
        "报告了",  # reported
        "完成",
        "完成了",  # completed
        "提供",
        "提供了",  # delivered
        "记录",
        "记录了",  # recorded
        "产生",
        "产生了",  # generated
        "经营",
        "经营了",  # operated
        "投资",
        "投资了",  # invested
        "实施",
        "实施了",  # implemented
        "增加",
        "增加了",  # increased
        "减少",
        "减少了",  # decreased
        "增长",
        "增长了",  # grew
        "上升",
        "上升了",  # rose
        "下降",
        "下降了",  # fell
        "维持",
        "维持了",  # maintained
        "持有",
        "持有了",  # holds
        "控制",
        "控制了",  # controls
        "提交",
        "提交了",  # filed
        "发行",
        "发行了",  # issued
        "决定",
        "决定了",  # decided
        "批准",
        "批准了",  # approved
    }
)

CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "可能",
    "也许",
    "或许",
    "大概",
    "推测",
    "推断",
    "据称",
    "似乎",
    "看起来",
    "看似",
    "潜在",
    "也许会",
    "可能会",
)

FILLER_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p)
    for p in (
        r"值得(?:注意|强调|指出)的是",
        r"不言而喻",
        r"众所周知",
        r"综上所述",
        r"总而言之",
        r"如前(?:所述|文所述)",
        r"如上所述",
        r"世界级的",
        r"最先进的",
        r"前沿的",
        r"范式转变",
        r"协同效应",
        r"无论如何",
        r"在任何情况下",
        r"展望未来",
        r"未来发展",
    )
)

# Chinese has many particle-equivalents — use the most common
# function-words for detection.
STOPWORDS: frozenset[str] = frozenset(
    {
        "的",
        "了",
        "在",
        "是",
        "我",
        "有",
        "和",
        "就",
        "不",
        "人",
        "都",
        "一",
        "上",
        "也",
        "很",
        "到",
        "说",
        "要",
        "去",
        "你",
        "会",
        "着",
        "没有",
        "看",
        "好",
        "自己",
        "这",
        "那",
        "这个",
        "那个",
        "什么",
        "他",
        "她",
        "它",
        "他们",
        "她们",
        "我们",
        "你们",
        "如果",
        "因为",
        "所以",
        "但是",
        "然后",
        "或者",
        "对",
        "为",
        "把",
        "被",
        "从",
        "向",
        "给",
        "由",
    }
)


# Phase G.5 (2026-05-16) — partner-quality appendix labels (ZH).
APPENDIX_LABELS: dict[str, str] = {
    "sources": "来源",
    "web_sources": "网络来源",
    "key_facts": "重要事实",
    "firm_prior_work": "公司既往工作",
    "consultations": "咨询",
    "consulted_specialists": "咨询专家",
    "capiq_sources": "Capital IQ 来源",
    "westlaw_sources": "Westlaw 来源",
    "costar_sources": "CoStar 来源",
    "footnotes": "脚注",
    "cover": "封面",
    "contents": "内容",
    "table_of_contents": "目录",
    "executive_summary": "执行摘要",
    "appendices": "附录",
    "page": "第",
    "of": "页 共",
    "primary_source": "一手来源",
    "secondary_source": "二手来源",
    "untrusted": "不可信",
}
