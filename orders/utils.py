def calculate_cart_total(cart):
    total = 0
    for item in cart.values():
        total += float(item['price']) * int(item['quantity'])
    return total