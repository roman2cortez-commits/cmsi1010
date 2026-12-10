import csv
from collections import Counter
import matplotlib.pyplot as plt

with open('farmers_markets.csv', 'r') as file:
    markets = [row for row in csv.DictReader(file)]


def market_counts_by_state():
    return dict(Counter(m['State'] for m in markets))


def plot_market_histogram():
    state_counts = market_counts_by_state()
    plt.bar(state_counts.keys(), state_counts.values())
    plt.xticks(rotation=90)
    plt.xlabel('State')
    plt.ylabel('Number of Farmers Markets')
    plt.title('Farmers Markets by State')
    plt.tight_layout()
    plt.show()


print(plot_market_histogram())