import random

print("Welcome to the number guessing game!")
secret_number = random.randint(1, 1000)
attempts = 0

while True:
    guess = input("Guess a number from 1 to 1000 ('bye' or 'exit' quits): ")
    guess = guess.strip().lower()

    if guess in ("bye", "exit"):
        break

    
    try:
        guess = int(guess)
    except ValueError:
        print("Please enter a valid number.")
        continue

    
    if guess < 1 or guess > 1000:
        print("Your guess must be between 1 and 1000.")
        continue

    attempts += 1

    if guess > secret_number:
        print("Too high!")
    elif guess < secret_number:
        print("Too low!")
    else:
        print("Congratulations! You guessed the number!")
        print("Number of attempts:", attempts)
        secret_number = random.randint(1, 1000)
        attempts = 0
        print("\nI've picked a new number. Let's play again!")

print("Goodbye!")