# Beak Performance

A tiny bird-dodging game written with [Pygame](https://pyga.me/) for CMSI 1010.

Fly a little yellow bird through the gaps between the pipes. Every pipe you pass is a point.
Crash and you get a game over screen with your score and a random quote from a free public
quotes API ([ZenQuotes](https://zenquotes.io/), with [DummyJSON](https://dummyjson.com/docs/quotes)
as a backup). Every finished game is logged as one line in `scores.txt`.

## Run it

```
pip install pygame-ce
python beak_performance.py
```

(Plain `pygame` works too if your Python version has a wheel for it.)

## Controls

| Key | Action |
| --- | --- |
| Up arrow | Flap upward |
| Down arrow | Dive downward |
| Space | Start / play again |
| Esc | Quit |

## Team

- Roman
- _teammate names here_

See [agent_log.md](agent_log.md) for how we used generative AI on this project.
