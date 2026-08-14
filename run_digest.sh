#!/usr/bin/env bash
# Cron wrapper: run the daily economics digest, print a short status line.
cd "C:/Users/Fuad/Documents/personalproject/news-agent" || exit 1
python daily_digest.py --report --hours 24
