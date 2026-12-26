# Does the crypto futures curve tell you which contract to hold?

A bitcoin future that expires in March usually costs a little more than bitcoin today. If I own bitcoin and sell that future, I keep the difference when it expires, whatever the price does. That difference is called the basis. There is always more than one expiry to choose from, and a contract near expiry has to be swapped for a later one. That swap is a roll, and it costs two trades.

I tested whether picking the contract with the best yearly basis, and moving only when the gain covers the cost, beats a plain rule: hold the nearest contract and roll seven days before it expires.

**I could not show that it does.** From January 2025 to November 2026 the yield rule earned 0.68% a year more than the plain rule after costs. The 95% interval runs from −0.89% to +2.28%, so zero fits the data well. I kept the plain rule.

| BTC and ETH, 699 days, after costs | Gain, % a year |
|---|---:|
| Pick the contract by yield | 3.90 |
| Roll when the later contract trades more | 3.59 |
| **Roll 7 days before expiry** | **3.23** |
| Hold to settlement | 2.83 |
| Short the perpetual instead | 2.64 |
| Three-month US bills | 3.91 |

None of the hedged trades beat US bills. A quarter of each account sat in cash as collateral and earned nothing, which is part of the reason.

![Gain of each rule in the test period](figures/growth.png)

## What the curve did tell me

- **It predicts the hedge, not the price.** When the basis was one point a year higher, the hedged trade earned about 12 basis points more over the next 30 days (a basis point is 0.01%). A forecast made from it explained about 80% of what happened next, compared with guessing the average. That is mostly arithmetic, because the basis has to reach zero by expiry. In 12 tests on bitcoin and ether prices, the curve predicted nothing.
- **The better contract kept changing.** From 2021 to 2024 the perpetual paid 4.6% a year more than dated futures. In the test period it paid 0.6% less. Neither gap was clear of zero once I allowed for seven comparisons. A perpetual never expires. Instead, buyers and sellers pay each other every eight hours, and that payment is called funding.
- **Coin-margined futures looked better, on paper.** Across ten coins the yield rule won by 1.52% a year (0.18% to 3.02%). It also won in the earlier years. But after correcting for seven comparisons the p-value is 0.24, and some of those contracts trade under $100,000 a day. My $1 million accounts could not have done this.
- **Trading the gap between two contracts lost money.** 268 trades made 0.8 basis points each before costs and lost 23 after.

## Where a fake profit can hide

When people chart futures they stitch contracts together. On the roll day the line jumps, because the new contract has a different price. Nobody earns that jump. In the test period those jumps added up to $7,388 per bitcoin.

Here is one roll I checked by hand, on 20 March 2026. The account owned 10.67273 bitcoin.

| | 19 March | 20 March | Dollars |
|---|---:|---:|---:|
| Bitcoin | 70,191.17 | 70,854.66 | +7,081.25 |
| March future, short, then bought back | 70,237.80 | 70,900.10 | −7,068.55 |
| Fees, 0.05% of each future traded | | | −758.88 |
| Half the bid-ask spread, both trades | | | −126.24 |
| **Change in the account** | | | **−872.41** |

The June future I moved into cost 71,308.70. The 408.60 jump, times my bitcoin, is $4,360.88. It appears nowhere in the account. A stitched chart would have booked it.

## Settlement

A future settles at an average, not at the last price. Binance's help pages disagree about whether the average covers an hour or 30 minutes. Both were right once: the rule changed in November 2024. I found this by comparing my averages with 134 published prices. With the right window, my estimate is typically 0.3 basis points away. The last index price is 28 away.

## Run it

You need Python 3.12 or newer. The tests are offline and take under a minute. The full study downloads about 170 MB of public Binance files and needs no account.

~~~powershell
python -m pip install -r requirements.txt
python -m pytest -q
python download.py
python run.py develop
python figures.py
~~~

`run.py test` refuses to run while `reports/test.json` exists. `verify.py` rebuilds every test account from its list of trades and the raw files, without the database. The largest difference was less than a millionth of a dollar. On a fresh copy, `verify.py` and `figures.py` need working files that only `run.py test` makes. Move `reports/test.json` aside, run `python run.py test`, then run them.

| File | What's inside |
|---|---|
| [protocol.json](protocol.json) | Every rule, cost and date, fixed before I opened the test period |
| [note.md](note.md) | The method and the full results |
| [review.md](review.md) | Mistakes I found in my own work, and how |
| [sql/](sql) | The database: what was known, and when |
| [engine.py](engine.py), [rules.py](rules.py) | The accounts and the roll rules |
| [reports/](reports) | Saved results |

## Limits

- **The test was too small for the question.** I said beforehand that a gain of 0.5% a year would be useful. With 699 days I could only expect to detect about 3.7%. The result rules out a large gain. It does not rule out a useful one.
- Bitcoin and ether contracts with USDT collateral only came in pairs from August 2023. Before that there was rarely a choice to make.
- Costs are the fees for an ordinary user plus quoted spreads from 2023 and 2024. I assumed the spread on spot and on the USDT perpetual. If future spreads were five times wider, the yield rule would have lost by 0.22% a year.
- I assumed my orders did not move the price.
- Collateral is checked once a day. On 9 May 2025 it ran out after a sharp rise in ether. A real exchange might have closed the position.
- Everything is on one exchange, and nothing here allows for the exchange failing.
- While checking which data was available, I saw settlement prices for six dates in the test period. I had not seen any returns.

## License

Copyright 2026 Celine Sana. The [Apache License 2.0](LICENSE) covers the original source code, tests and build scripts, subject to the exclusions below. See [NOTICE](NOTICE) for attribution.

The Apache license excludes documentation, reports, figures, data and third-party material. Third-party materials remain subject to their own terms.

Celine Sana
