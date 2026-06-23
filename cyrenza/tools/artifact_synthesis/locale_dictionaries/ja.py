"""Japanese (ja) locale dictionary for the artifact-synthesis quality gate.

Phase 8 Extension Wave 6.4. Vocabulary curated against Japanese
business + legal writing conventions (Nikkei, JFSA notices, JPX
disclosures, Supreme Court rulings).

Note: Japanese sentence detection is harder than European-script
languages because Japanese is whitespace-free. The hedge / filler
detection here matches against character sequences (substring), not
whole-word boundaries — `\\b` doesn't help when there are no spaces.
"""

from __future__ import annotations

import re

# Japanese action verbs (claim sentences). The gate matches as
# substring rather than word-boundary because Japanese has no
# inter-word whitespace.
HEDGE_VERBS: frozenset[str] = frozenset(
    {
        # した = "did" (perfective)
        "達成した",
        "達成する",  # achieved
        "拡大した",
        "拡大する",  # expanded
        "獲得した",
        "獲得する",  # acquired
        "発表した",
        "発表する",  # launched / announced
        "報告した",
        "報告する",  # reported
        "確立した",
        "確立する",  # established
        "完了した",
        "完了する",  # completed
        "提供した",
        "提供する",  # delivered
        "記録した",
        "記録する",  # recorded
        "創出した",
        "創出する",  # generated
        "運営した",
        "運営する",  # operated
        "投資した",
        "投資する",  # invested
        "実施した",
        "実施する",  # implemented
        "増加した",
        "増加する",  # increased
        "減少した",
        "減少する",  # decreased
        "成長した",
        "成長する",  # grew
        "上昇した",
        "上昇する",  # rose
        "低下した",
        "低下する",  # fell
        "維持した",
        "維持する",  # maintained
        "保有する",
        "保有した",  # holds / held
        "支配する",
        "支配した",  # controls / controlled
        "提出した",
        "提出する",  # filed
        "発行した",
        "発行する",  # issued
        "決定した",
        "決定する",  # decided
    }
)

# Epistemic hedges
CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "可能性",  # possibility
    "かもしれない",  # might / may
    "おそらく",  # probably
    "たぶん",  # perhaps
    "推定",  # presumably
    "見込まれる",  # expected
    "見られる",  # seen as
    "思われる",  # appears to
    "考えられる",  # considered
    "可能",  # possible
)

# Japanese filler phrases. Compiled without `\b` since Japanese
# does not use whitespace between words.
FILLER_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p)
    for p in (
        r"言うまでもなく",  # needless to say
        r"周知のとおり",  # as is well known
        r"重要なのは",  # what is important is
        r"留意すべき(?:は|点として)",  # should be noted
        r"(?:結論として|結論的に)",  # in conclusion
        r"(?:要約すると|要するに)",  # in summary
        r"前述のとおり",  # as mentioned above
        r"上述のとおり",  # as stated above
        r"世界クラスの",  # world-class
        r"最先端の",  # cutting-edge / state-of-the-art
        r"パラダイムシフト",  # paradigm shift
        r"シナジー(?:効果)?",  # synergy
        r"今後とも",  # going forward
        r"いずれにしても",  # in any case
    )
)

# Stopwords — for Japanese these are particles + conjugation
# auxiliaries. Used to score detection weight.
STOPWORDS: frozenset[str] = frozenset(
    {
        "の",
        "は",
        "が",
        "を",
        "に",
        "で",
        "と",
        "から",
        "まで",
        "より",
        "へ",
        "や",
        "も",
        "か",
        "ね",
        "よ",
        "わ",
        "です",
        "ます",
        "だ",
        "である",
        "ある",
        "いる",
        "ない",
        "する",
        "した",
        "して",
        "なる",
        "なった",
        "なって",
        "この",
        "その",
        "あの",
        "どの",
        "これ",
        "それ",
        "あれ",
        "ため",
        "こと",
        "もの",
        "とき",
        "ところ",
    }
)


# Phase G.5 (2026-05-16) — partner-quality appendix labels (JA).
APPENDIX_LABELS: dict[str, str] = {
    "sources": "出典",
    "web_sources": "ウェブ出典",
    "key_facts": "重要事実",
    "firm_prior_work": "事務所の過去の作業",
    "consultations": "相談",
    "consulted_specialists": "相談した専門家",
    "capiq_sources": "Capital IQ 出典",
    "westlaw_sources": "Westlaw 出典",
    "costar_sources": "CoStar 出典",
    "footnotes": "脚注",
    "cover": "表紙",
    "contents": "目次",
    "table_of_contents": "目次",
    "executive_summary": "要旨",
    "appendices": "付録",
    "page": "ページ",
    "of": "/",
    "primary_source": "一次出典",
    "secondary_source": "二次出典",
    "untrusted": "信頼性なし",
}
