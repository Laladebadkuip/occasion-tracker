#!/bin/sh
cd "$(dirname "$0")"
python3 -m pip install --quiet -r requirements.txt
(sleep 2; open http://localhost:8642 2>/dev/null || xdg-open http://localhost:8642) &
python3 server.py
