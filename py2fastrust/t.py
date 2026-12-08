class E(TypeError):
    pass
try:
    raise E("x")
except TypeError as e:
    print("caught", str(e))
