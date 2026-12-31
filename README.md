# Flurro lead agent

Finds people who are asking about affiliate or referral programs, and drafts a reply for you to edit.
It runs on your own computer with a free local model. It never posts, votes or messages anyone.

## What it does

1. Reads new posts from the chosen subreddits and recent Hacker News posts and comments.
2. Skips anything it has seen, anything older than 14 days and anything without a keyword.
3. Asks the model five yes/no questions about each post. The code, not the model, decides if it is a lead.
4. Drafts a reply for each lead and adds a line saying you work on the product.

## Set up (Windows, once)

1. Install [Python](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download).
2. In a terminal: `ollama pull qwen2.5:3b`
3. Download this repo (**Code > Download ZIP**) and unzip it somewhere it can stay.
4. Double-click `check.bat` to see how well the model judges 12 made-up posts.
5. Double-click `schedule.bat` and type your Reddit username.

That's it. The agent now runs every 3 hours while you are signed in to Windows. It starts Ollama
if needed, and opens the shortlist in Notepad when it finds a new lead.

- Run it right now: `run.bat`
- Stop automatic runs: `stop.bat`
- Change the interval: `python agent.py schedule --hours 6`
- If nothing seems to happen: read `out\agent.log`

If you move the folder, run `schedule.bat` again.

Results go to the `out` folder: `leads.md` (shortlist and drafts, newest first) and `all_posts.csv`
(everything it read, so you can spot leads it missed).

## Before you reply to anyone

- Read the whole thread and rewrite the draft in your own words. A small model gets things wrong.
- Keep the disclosure line, and follow each community's rules on self-promotion.
- Reddit requires written approval for commercial use of its data. Check this before relying on it.
- Keep the `out` folder private. It holds other people's posts and usernames may appear in links.

## Tests

`python -m unittest discover -s tests`

The tests use made-up posts and a fake model. They check the code, not how good the model's judgement is.
