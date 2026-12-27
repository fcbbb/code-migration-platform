from rates import postage


def quote(grams: int) -> str:
    cents = postage(grams)
    return f"{cents // 100}.{cents % 100:02d}"
