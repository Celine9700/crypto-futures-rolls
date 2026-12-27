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

## Development history

The [original commits](https://github.com/Celine9700/crypto-futures-rolls/commits/a3b071ee89cf21eb0c120a0abb9c1ad203731383) record the December 2026 study. The [step-by-step history](https://github.com/Celine9700/crypto-futures-rolls/commits/79b35a3b3ee42b769efd97be134b65ab70595026) reconstructs the roll rules, contract data and settlement checks from that work. The dates in this sequence are illustrative.

<details>
<summary>Browse all 42 changes by date</summary>

| Illustrative date | Change |
| --- | --- |
| [2021-08-12](https://github.com/Celine9700/crypto-futures-rolls/commit/b8736e5dc8ac250cea2f6f22458ad19da6babbca) | Roll the front contract a fixed number of days before expiry |
| [2021-08-14](https://github.com/Celine9700/crypto-futures-rolls/commit/040142dcf12e92ec751cb7fadd526284d9a3d687) | Add rules for holding to settlement and following volume |
| [2021-08-17](https://github.com/Celine9700/crypto-futures-rolls/commit/abdfdabc21fd2d43724200fce14d3abed8a3a9c3) | Set trading costs and collateral limits for the hedge |
| [2021-08-19](https://github.com/Celine9700/crypto-futures-rolls/commit/4b54b3b0c78e00fe8513eaeb0aad436f9dc89795) | Roll for better carry only when the gain covers both trades |
| [2021-08-24](https://github.com/Celine9700/crypto-futures-rolls/commit/637cad3758177943c0e8eae02dea6b793cf01a4e) | Track cash, coins and futures through trades and settlement |
| [2021-08-25](https://github.com/Celine9700/crypto-futures-rolls/commit/bd00175edbf4e013e6692d2e27591c5a592ce7c4) | Check that rolling to a pricier contract creates no profit |
| [2021-08-28](https://github.com/Celine9700/crypto-futures-rolls/commit/43839dbb04424b905d031ec9f267d7c421d4e649) | Check both roll fees and work through an inverse hedge by hand |
| [2021-08-31](https://github.com/Celine9700/crypto-futures-rolls/commit/c0cb1926c6f3c118cd255253cca54ef74736bdcc) | Test the delivery fee and the basis earned at settlement |
| [2021-09-03](https://github.com/Celine9700/crypto-futures-rolls/commit/feb3823bd72c874f71850c2fb2904ba3b7308c7d) | Resize the hedge a day after a margin breach |
| [2021-09-05](https://github.com/Celine9700/crypto-futures-rolls/commit/2cdbe54f9a7ca7b79ef0477f9906f7c75e3a105d) | Test the exact roll date and the cost threshold for switching |
| [2021-09-07](https://github.com/Celine9700/crypto-futures-rolls/commit/daa076ad0dc76d73564794f3c73b775d54364054) | Keep fill prices out of the roll decision |
| [2021-09-13](https://github.com/Celine9700/crypto-futures-rolls/commit/73c3537c7360ced52a142aad5dd0277ac36ada89) | Bootstrap blocks of daily returns for the annual mean |
| [2021-09-15](https://github.com/Celine9700/crypto-futures-rolls/commit/fdd1108534ee9c1b8cff8e078f3ab3e32ea01ebb) | Add Newey-West errors and Holm-adjusted p-values |
| [2021-09-16](https://github.com/Celine9700/crypto-futures-rolls/commit/20066825b8f015ec6f49e1fea26482061123c1fa) | Cross-check the standard errors and p-values with statsmodels |
| [2021-09-20](https://github.com/Celine9700/crypto-futures-rolls/commit/26e4ae6f9e4e79bf7fb872de183ac6542c586074) | Resample predictors and returns together for slope intervals |
| [2021-09-23](https://github.com/Celine9700/crypto-futures-rolls/commit/8c1c85fdfa510976b143b051b3b0e4846eed4d2d) | Fit each forecast on returns that have already finished |
| [2021-09-24](https://github.com/Celine9700/crypto-futures-rolls/commit/67a53cc0630e2b50b435133075a2c9cea871cfae) | Feed huge future returns into the forecast cutoff test |
| [2021-09-28](https://github.com/Celine9700/crypto-futures-rolls/commit/e923aa1b2148333d691cc13be61e846a633c6f74) | Extract the 90-day yield, curve slope and weekly change |
| [2021-09-30](https://github.com/Celine9700/crypto-futures-rolls/commit/8daad52d356a5cbd7b09616dd40ed4070ae6e331) | Measure forward returns on the same contracts from start to finish |
| [2021-10-04](https://github.com/Celine9700/crypto-futures-rolls/commit/5204e82e85cf1039b5bf041a34cb5cf2fd99db2e) | Score each forecast horizon and adjust across all comparisons |
| [2021-10-07](https://github.com/Celine9700/crypto-futures-rolls/commit/24ce9527c122a9d1503967085949127de7346eec) | Fit the spread on past closes and trade at the next close |
| [2021-10-09](https://github.com/Celine9700/crypto-futures-rolls/commit/79474ec92255b405e8aa9b7c492d90ac7e152594) | Rerun the spread trades on a shorter price history |
| [2024-05-02](https://github.com/Celine9700/crypto-futures-rolls/commit/cea03fbac55b1c99e6b595cecbc3c7abae5ae62d) | Read zipped candles with or without a header |
| [2024-05-04](https://github.com/Celine9700/crypto-futures-rolls/commit/a1c499510d749fb3f161b1690d75d34c6da1f237) | Stage bars and funding in Parquet up to the cutoff |
| [2024-05-08](https://github.com/Celine9700/crypto-futures-rolls/commit/526a149292d607b6e213803221f34fd810e055ee) | Parse contract terms and flag futures that stopped trading early |
| [2024-05-10](https://github.com/Celine9700/crypto-futures-rolls/commit/af7f64ce2a619ed40971be5aa94087b276b41f29) | Drop post-expiry bars and mark each close when it becomes known |
| [2024-05-14](https://github.com/Celine9700/crypto-futures-rolls/commit/25291161820cc62078d0d93c3decee516a858d24) | Test settlement against an hour of minute index prices |
| [2024-05-19](https://github.com/Celine9700/crypto-futures-rolls/commit/5dd518eb1853d01c288cb5f8c19a3ef62ffefc31) | Hide contracts until the first bar closes and drop them at expiry |
| [2024-05-22](https://github.com/Celine9700/crypto-futures-rolls/commit/2813e8956e2da76b77b42a87d389dd378f1a8b52) | Flag gaps, duplicate bars and prices stuck for a full day |
| [2024-05-23](https://github.com/Celine9700/crypto-futures-rolls/commit/c103b16aede9e4999b278741fd55c05e0fb664a6) | Catch a missing quarter even if every coin skips it |
| [2024-05-29](https://github.com/Celine9700/crypto-futures-rolls/commit/31f496a3b8693aa5e9e0818e6b00e1a1761b0005) | Freeze the basis and volume inputs an hour before the fill |
| [2024-06-01](https://github.com/Celine9700/crypto-futures-rolls/commit/8baa4d274282b98182953580c9d54403f45a80b8) | Match funding payments to the latest known perpetual close |
| [2024-06-05](https://github.com/Celine9700/crypto-futures-rolls/commit/9ebef1b530801ba2d601058935ab741f6d062e70) | Check both difference and ratio adjustments on roll days |
| [2024-06-10](https://github.com/Celine9700/crypto-futures-rolls/commit/57750967a760561896a47a4cae169aaf804f9147) | Line up daily contract snapshots with forward returns |
| [2024-06-14](https://github.com/Celine9700/crypto-futures-rolls/commit/18bee96e72ce764e48841ff22f4a60caa4790feb) | Run each hedge on the same dates and reconcile the fees |
| [2024-06-17](https://github.com/Celine9700/crypto-futures-rolls/commit/5439e3da5e56f3d20ab7c37a79090f8a49d6ae2c) | Test settlement at the index when a contract closes early |
| [2024-06-20](https://github.com/Celine9700/crypto-futures-rolls/commit/c1169e828f4f3a9ae461ca35c095272780373c45) | Rebuild the hedge one contract at a time |
| [2024-06-23](https://github.com/Celine9700/crypto-futures-rolls/commit/7ab87b3394388c2f9b63b017c689436d70ff3572) | Change later prices and check that earlier orders hold up |
| [2024-06-27](https://github.com/Celine9700/crypto-futures-rolls/commit/fa2841008d934ba2a141444b644b8833ef64d538) | Compare rules on matching days and list the roll-day entries |
| [2024-07-02](https://github.com/Celine9700/crypto-futures-rolls/commit/8535ab03cc7a99279f282a46f4b57fe24e30f793) | Split basis income into time decay and changes in yield |
| [2024-07-05](https://github.com/Celine9700/crypto-futures-rolls/commit/cf9ea959c6eaa0bf1ed14a494f315ab4d4514afa) | Match adjacent expiries only in hours when both traded |
| [2024-07-09](https://github.com/Celine9700/crypto-futures-rolls/commit/79b35a3b3ee42b769efd97be134b65ab70595026) | Test pairs for cointegration and report returns after costs |

</details>

## License

Copyright 2026 Celine Sana. The [Apache License 2.0](LICENSE) covers the original source code, tests and build scripts, subject to the exclusions below. See [NOTICE](NOTICE) for attribution.

The Apache license excludes documentation, reports, figures, data and third-party material. Third-party materials remain subject to their own terms.

Celine Sana
