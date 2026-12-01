#!/usr/bin/env python3
"""Turn results/benchmark.csv into a Markdown table (printed) and results/benchmark.png."""
import csv
from collections import defaultdict
from statistics import median

import matplotlib.pyplot as plt

from bench import METHODS, RESULTS

# (customers, damaged rows, method) -> the seconds of every run
runs = defaultdict(list)
with RESULTS.open() as file:
    for row in csv.DictReader(file):
        key = int(row["customers"]), int(row["damaged_rows"]), row["method"]
        runs[key].append(float(row["seconds"]))

scenarios = sorted({(customers, damaged) for customers, damaged, method in runs})


def print_table():
    """One row per scenario; each cell is the median with the fastest and slowest run."""
    print("| customers | damaged rows | " + " | ".join(METHODS) + " |")
    print("|---:|---:|" + "---:|" * len(METHODS))
    for customers, damaged in scenarios:
        cells = []
        for method in METHODS:
            seconds = runs[customers, damaged, method]
            cells.append(f"{median(seconds):.2f} ({min(seconds):.2f}–{max(seconds):.2f})")
        print(f"| {customers:,} | {damaged:,} | " + " | ".join(cells) + " |")


def plot(axis, chosen, x_values, x_label):
    """Draw one line per method: the median of each scenario, with bars from fastest to slowest run."""
    for method in METHODS:
        medians = [median(runs[customers, damaged, method]) for customers, damaged in chosen]
        fastest = [min(runs[customers, damaged, method]) for customers, damaged in chosen]
        slowest = [max(runs[customers, damaged, method]) for customers, damaged in chosen]
        below = [m - f for m, f in zip(medians, fastest)]
        above = [s - m for m, s in zip(medians, slowest)]
        axis.errorbar(x_values, medians, yerr=[below, above], marker="o", capsize=3, label=method)
    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_xlabel(x_label)
    axis.set_ylabel("seconds to recover")
    axis.grid(True, which="both", alpha=0.3)
    axis.legend()


def save_chart():
    figure, (left, right) = plt.subplots(1, 2, figsize=(11, 4))

    whole_table = [(customers, damaged) for customers, damaged in scenarios if damaged == customers]
    plot(left, whole_table, [customers for customers, damaged in whole_table],
         "customers in the shop (every account damaged)")

    one_size = [(customers, damaged) for customers, damaged in scenarios if customers == 100_000]
    plot(right, one_size, [damaged for customers, damaged in one_size],
         "account rows damaged (shop of 100,000 customers)")

    figure.tight_layout()
    figure.savefig(RESULTS.with_suffix(".png"), dpi=150)


print_table()
save_chart()
