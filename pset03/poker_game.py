from cards import deal, poker_classification


while True:
    players = input("Enter the number of players(2-10): ").strip().lower()

    if players in ("bye", "exit"):
        break

    try:
        players = int(players)
    except ValueError:
        print("Invalid input. Please enter a number between 2 and 10.")
        continue

    if players < 2 or players > 10:
        print("Please enter a number between 2 and 10.")
        continue

    for hand in deal(players, 5):
        cards = " ".join(str(card) for card in hand)
        print(cards, "is a", poker_classification(hand))
    print()
