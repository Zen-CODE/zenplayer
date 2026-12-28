#!/bin/bash
set -a
. ../.env.local
set +a
echo "Launching ZenPlayerLit...🔥"
streamlit run main.py --server.headless true

