#!/bin/zsh
cd "$(dirname "$0")"
open -g /Applications/Ollama.app
for i in {1..20}; do curl -s http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
python3 server.py
