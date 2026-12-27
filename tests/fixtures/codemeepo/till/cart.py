from pricing import price


class Cart:
    def __init__(self):
        self.total = 0

    def add(self, quantity):
        self.total += price(quantity)
        return self.total
