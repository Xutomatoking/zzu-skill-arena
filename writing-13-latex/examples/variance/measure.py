"""Regenerate the three reported sample variances from the input observations."""

from fractions import Fraction


def centered(values):
    count = len(values)
    mean = sum(values) / count
    return sum((value - mean) ** 2 for value in values) / (count - 1)


def main():
    integers = [10**9 + index for index in range(1, 6)]
    observations = [float(value) for value in integers]
    count = len(observations)
    mean = sum(observations) / count
    squares = 0.0
    for value in observations:
        squares += value * value
    print(f"Uncentered difference: {(squares - count * mean * mean) / (count - 1)}")
    print(f"Two-pass centered: {centered(observations)}")
    print(f"Exact rational: {centered(list(map(Fraction, integers)))}")


if __name__ == "__main__":
    main()
