# Goggins Bot

A Goggins-inspired accountability coach that runs entirely on your Mac. It's free and private, and needs no internet once it's set up.

Not affiliated with or endorsed by David Goggins.

## Setup
1. Install [Ollama](https://ollama.com) into your Applications folder and open it.
2. In Terminal, run `ollama pull qwen3:8b`.
3. Make sure Python 3 is installed (`python3 --version`).

## How to use it
1. Double-click **Start Goggins Bot.command**. A Terminal window opens and the chat opens at http://localhost:8787.
2. Talk to it. Leave the Terminal window open while you chat, because closing it stops the bot.
3. When you're done, press **New chat**. That saves the chat and updates the bot's memory.

## Files
- **server.py**: connects the page to the AI. The model and port are set at the top.
- **index.html**: the chat page.
- **persona.md**: how the coach thinks and talks. Edits apply on the next message.

## Your data
The bot creates these on your computer as you use it. Git ignores them, so they aren't uploaded.
- **memory.md**: running summary of you (goals, struggles, commitments, wins). Edit it, or delete it to clear the summary.
- **memory-previous.md**: the summary from before the last update.
- **history/**: full copy of every finished chat. The bot re-reads only the most recent one.

To make the bot forget everything, press **New chat** to close any open chat, then delete all three.
