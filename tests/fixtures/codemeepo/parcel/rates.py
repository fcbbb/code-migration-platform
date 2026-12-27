def postage(grams: int) -> int:
    if grams < 0:
        raise ValueError("negative weight")
    return 0 if not grams else 250 + 75 * ((grams - 1) // 500)
