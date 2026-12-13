import random

print("Welcome to the number guessing game!")
secret_number = random.randint(1, 1000)
attempts = 0

while True:
    guess = input("Guess a number from 1 to 1000 ('bye' or 'exit' quits): ")
    guess = guess.strip().lower()
    if guess in ("bye", "exit"):
        break
    if not guess.isdigit():
        print("Please enter a valid number")
        continue

    attempts += 1
    guess = int(guess)
    if guess > secret_number:
        print("Too high!")
    elif guess < secret_number:
        print("Too low!")
    else:
        print("Congratulations! You guessed the number!")
        print("Number of attempts:", attempts)
        secret_number = random.randint(1, 1000)
        attempts = 0

print("Goodbye!")
