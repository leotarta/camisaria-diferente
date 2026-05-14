#!/bin/bash
cd "$(dirname "$0")"
PYTHON=/opt/homebrew/opt/python@3.11/bin/python3.11

echo "🔧 Instalando dependências..."
$PYTHON -m pip install Flask Pillow numpy openai python-dotenv google-genai --quiet

echo "🚀 Iniciando servidor em http://localhost:5001"
$PYTHON app.py
