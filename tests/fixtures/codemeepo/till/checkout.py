from cart import Cart


def checkout(path, quantities):
    cart = Cart()
    for quantity in quantities:
        total = cart.add(quantity)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(f"{total}\n")
    return cart.total
