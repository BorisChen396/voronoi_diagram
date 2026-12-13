import random

if __name__ == "__main__":
    for n in range(100, 1001, 100):
        d = set()
        while len(d) < n:
            d.add((random.randint(0, 600), random.randint(0, 600), ))

        with open(f"{n}.txt", "w") as output_file:
            output_file.writelines([ f"{n}\n" ])
            output_file.writelines([ f"{s_x} {s_y}\n" for s_x, s_y in d ])
