def price(quantity):
    if quantity < 0:
        raise ValueError("negative quantity")
    return 125 * quantity
