from dataclasses import dataclass

@dataclass(frozen=True)
class Card:
    suit: str
    rank: int

    def __post_init__(self):
        if self.suit not in ("S", "H", "D", "C"):
            raise ValueError("suit must be one of 'S', 'H', 'D', 'C'")
        if self.rank not in range(1, 14):
            raise ValueError("rank must be an integer between 1 and 13")


# Temporary prints, just to see if things are ok
print(Card("S", 1))
print(Card("H", 11))
print(Card(rank=3, suit="C"))
print(Card("X", 1))

def standered_deck():
    return[Card(suit,rank) for suit in "SHDC" for rank in range(1,14)]

def shuffled_deck():
    cards = standard_deck()
    shuffle(cards)
    return cards


def deal_one_five_card_hand():
    deck = shuffled_deck()
    return set(deck[:5])

print([str(card)])