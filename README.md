# Asariy: Discord AI bot

A Discord bot that answers questions in chat with the Perplexity API (`sonar-pro` model). It streams replies, caches answers and keeps a persistent memory of the conversation context.

## Features

- Answers questions in Discord channels with Perplexity's online search model
- Streams replies as they are generated
- Response cache (`cachetools`) to avoid repeated API calls
- Persistent conversation memory
- A small Flask web server (`webserver.py`) that keeps the bot alive on free hosting

## Tech stack

Python 3.11+, discord.py, aiohttp, cachetools, Flask, python-dotenv

## Getting started

1. Create a bot in the [Discord Developer Portal](https://discord.com/developers/applications), enable the **Message Content Intent** and invite it to your server.
2. Get a [Perplexity API key](https://www.perplexity.ai/settings/api).
3. Install and run:

```bash
python -m venv venv
venv\Scripts\activate          # on Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # on Linux/macOS: cp; then fill in the values
python main.py
```

| Variable | Description |
|---|---|
| `DISCORD_TOKEN` | Discord bot token |
| `PERPLEXITY_API_KEY` | Perplexity API key |

## How it was built

Developed with the help of AI tools.

<!-- TODO (Ivaylo): write 2-4 sentences in your own words: what you changed or built yourself, what was hard, what you learned. -->
