# Agent Log

How our team used generative AI on Beak Performance. Each entry lists who prompted, the model and
effort level, when it happened, the prompt, and a short summary of the response.

Teammates: add your own entries below as you use AI for your commits.

---

## Entry 1

- **Student:** Roman
- **Model:** Claude Opus 5.5 (Claude Code)
- **Effort:** low
- **Timestamp:** 2026-12-13 00:34 PST

**Prompt (summary of the assignment text pasted in):**
> Create a fresh project with a fun, bird-themed name. Write a Pygame game where the bird is a
> circle and the pipes are rectangles. Navigate with the up and down arrows. Keep score by counting
> pipes passed. When the bird crashes, show a game over screen with the final score and a random
> quote from a free public Quotes API, then append the current datetime and score to scores.txt.
> Include agent_log.md documenting AI use.

**Response summary:**
Claude named the project "Beak Performance" and wrote `beak_performance.py`:
- A `Bird` class (circle with an eye, beak and flapping wing) with gravity; Up flaps, Down dives.
- A `PipePair` class for top/bottom rectangle pipes with a random gap, plus a circle-vs-rectangle
  collision check.
- A `Game` class with three states: title, playing, game over. The score goes up when a pipe
  passes the bird.
- On a crash it appends `YYYY-MM-DD HH:MM:SS score=N` to `scores.txt` and fetches a quote in a
  background thread (ZenQuotes first, DummyJSON as backup, a built-in quote if offline) so the
  window doesn't freeze.
- Title screen shows the best score read back from `scores.txt`; clouds drift in the background.

It also wrote this README and log, and tested the game headlessly with an autopilot bird
(scored 20, quote loaded, scores.txt line written).
