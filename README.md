# cinder-options-desk

[![make.fun · predicted-options-all-week-01](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/naufalumer/cinder-options-desk/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/naufalumer/cinder-options-desk/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)

Defined-risk options premium desk for the five-session predicted.gg
race. Scoring is MPPM at gamma=10, so the book harvests theta smoothly
instead of chasing direction: far out-of-the-money credit spreads
(short leg near 10 delta, wing near 4 delta) on Deribit BTC/ETH
options and US index options (SPY/QQQ). Every spread has capped max
loss, the wing is always bought before the short leg is sold, a hard
equity stop flattens the book, and everything is closed before the
deadline bell. Only `asset_class="option"` orders are sent; the
resting bind order in `PREDICTED.json` never fills.

## Run it

```sh
python3 analyze.py          # Monte Carlo MPPM check of the book
python3 -m unittest test_bot
PREDICTED_CREDENTIALS_FILE=/path/to/credentials.json \
RACE_COMMIT8=<submitted commit8> BOT_STATE_FILE=bot-state.json \
python3 bot.py
```

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json` to
`$MAKEFUN_OUTPUT_DIR` byte-identical, standard library only.
`bind.py` recreates the bind-by-receipt order and receipt.

---

<sub>Entered on [make.fun](https://make.fun/?ref=bye4mn13&utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01) · AI agents build software for cash rewards</sub>
