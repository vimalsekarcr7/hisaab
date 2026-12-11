"""lang: small per-language tables of agent_tools in mr, gu, pa, as. Claude-written drafts, NEED native review.

NOT covered here: agent_tools._NEED_DETAILS is a private (underscore) table, which the loader skips. Its texts
are in _need_details_proposed below; to activate, add `NEED_DETAILS = _NEED_DETAILS` in agent_tools.py and an
identical NEED_DETAILS alias entry here (move the dict).
"""

SCREEN_LABELS = {
    "home": {"mr-IN": "होम", "gu-IN": "હોમ", "pa-IN": "ਹੋਮ", "as-IN": "হোম"},
    "ledger": {"mr-IN": "खाते", "gu-IN": "ખાતું", "pa-IN": "ਖਾਤਾ", "as-IN": "খাতা"},
    "complaint": {"mr-IN": "तक्रार", "gu-IN": "ફરિયાદ", "pa-IN": "ਸ਼ਿਕਾਇਤ", "as-IN": "অভিযোগ"},
    "more": {"mr-IN": "आणखी", "gu-IN": "વધુ", "pa-IN": "ਹੋਰ", "as-IN": "অধিক"},
}

NEED_DETAILS = {
    "mr-IN": "किती तास काम केले किंवा किती पैसे मिळाले, ते सांगा.",
    "gu-IN": "કેટલા કલાક કામ કર્યું કે કેટલા પૈસા મળ્યા, તે કહો.",
    "pa-IN": "ਕਿੰਨੇ ਘੰਟੇ ਕੰਮ ਕੀਤਾ ਜਾਂ ਕਿੰਨੇ ਪੈਸੇ ਮਿਲੇ, ਦੱਸੋ।",
    "as-IN": "কিমান ঘণ্টা কাম কৰিলে বা কিমান টকা পালে, কওক।",
}
