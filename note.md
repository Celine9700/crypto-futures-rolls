# Research note: choosing and rolling dated crypto futures

## Question

At any moment Binance lists two or so quarterly futures on a coin. They have different prices, so a hedged short earns a different yearly yield on each. Does that curve tell me which one to hold and when to roll, once costs are paid?

The main comparison is one number: the daily net return of a rule that picks by yield, minus the return of a rule that rolls on a fixed day. I said in advance that 0.5% a year would be useful.

## Data

- Hourly prices for 272 dated contracts, plus perpetuals, spot and index prices, from Binance's public archive. Every archive file matched its published checksum. The database holds 3.45 million hourly bars.
- USDT-margined contracts on BTC and ETH, from February 2021.
- Coin-margined contracts on all 14 coins that ever had one, from September 2020. These are inverse: each contract is worth a fixed number of dollars and pays in coin. A short of face F from price P0 to P1 earns F × (1/P1 − 1/P0) coins, which I convert to dollars at the index price.
- Development ran to 31 December 2024. The test ran from 1 January 2025 to 30 November 2026 and was opened once.

Each row in the database has the time it happened and the time it could first be known. A contract is invisible until its first hourly bar has closed. Decisions use bars complete by 07:00 UTC and trade at 08:00, which is also the expiry time.

### Data checks

| Check | Found | What I did |
|---|---|---|
| Bars after a contract had expired | 4,649 | Dropped |
| Whole days missing from monthly files | 4 days in August 2023, all coin-margined series | Filled from daily files |
| Contracts closed months early | EOS, ETC and TRX, 11 January 2021 | Settled when trading stopped |
| Quarters with no contract listed | None, against a calendar worked out from the rule | |
| Spot timestamps in microseconds | From 2025 | Converted |
| Coin-margined hours with no trade | 16,326 | No trade allowed in that hour |

## Method

**Accounts.** Each coin starts with $1 million. For USDT contracts, 75% buys the coin and 25% is cash collateral. For coin-margined contracts, the coin is the collateral. If collateral leaves its allowed range, the position is resized a day later. Every day the change in value must equal the sum of price moves, funding, fees, spread and delivery fees, or the run stops.

**Rules.** The fixed rule holds the nearest contract and rolls N days before expiry. The yield rule moves when (new yield − held yield) × min(H, days left) / 365 is more than M times the cost of two trades. I also ran a volume rule, holding to settlement, and the perpetual. On development data I tried four values of N and six pairs of H and M, and chose N = 7, H = 60 days and M = 1.

**Costs.** Taker fees of 0.05% on futures and settlement and 0.10% on spot. Half-spreads came from best bid and ask files for the hour before 08:00: 0.5 basis points on the nearest USDT contract, 1.5 on the next, and about 2.7 on coin-margined ones.

**Statistics.** Intervals use a bootstrap that resamples 20-day blocks of paired daily differences. Holm's correction covers the seven secondary comparisons, and separately the 36 prediction tests.

## Results

### Main comparison

| Yield rule minus fixed rule, % a year | Mean | 95% interval | p | Days |
|---|---:|---:|---:|---:|
| Development | +0.30 | −0.86 to +1.47 | 0.61 | 1,427 |
| **Test** | **+0.68** | **−0.89 to +2.28** | **0.39** | **699** |
| Test, BTC only | +1.02 | −0.36 to +2.46 | | 699 |
| Test, ETH only | +0.33 | −1.61 to +2.28 | | 699 |

Blocks of 5 or 60 days give almost the same interval. The yield rule held the later contract on 62% of days, against 3% for the fixed rule. That made its account move more: 1.8% volatility a year against 1.1%.

| Costs, test period | Yield rule | Fixed rule | Difference |
|---|---:|---:|---:|
| None | 4.82 | 3.85 | +0.97 |
| Maker fees on futures, no spread | 4.30 | 3.51 | +0.79 |
| Base | 3.90 | 3.23 | +0.68 |
| Spreads five times wider | 2.73 | 2.96 | −0.22 |
| Everything doubled | 2.36 | 2.60 | −0.24 |

None of these differences is clear of zero.

### Secondary comparisons, test period

| Comparison | % a year | 95% interval | p after Holm |
|---|---:|---:|---:|
| USDT: volume rule minus fixed | +0.36 | −0.89 to +1.49 | 1.00 |
| USDT: settlement minus fixed | −0.39 | −0.93 to +0.10 | 0.80 |
| USDT: fixed minus perpetual | +0.59 | −0.99 to +2.14 | 1.00 |
| USDT: yield rule minus perpetual | +1.27 | −1.57 to +4.11 | 1.00 |
| USDT: fixed minus US bills | −0.69 | −2.05 to +0.74 | 1.00 |
| Coin-margined: yield rule minus fixed | +1.52 | +0.18 to +3.02 | 0.24 |
| Coin-margined: fixed minus perpetual | −0.33 | −2.86 to +2.29 | 1.00 |

The coin-margined gain was +1.74 (+0.21 to +3.26) in development, so it has the same sign and size twice. It is the most interesting lead here. It is also the least tradable: the median contract in BCH traded $27,000 a day and DOT $75,000.

### Where the income came from

For a hedge, basis = yield × time left. So the income over any period splits exactly into time passing and the yield changing.

| % of position a year | Income | Time passing | Yield change | Perpetual funding, same days |
|---|---:|---:|---:|---:|
| BTC, development | 8.9 | 9.6 | −0.7 | 12.3 |
| ETH, development | 9.5 | 9.0 | +0.5 | 12.7 |
| BTC, test | 5.8 | 5.0 | +0.8 | 4.3 |
| ETH, test | 4.9 | 4.2 | +0.7 | 3.6 |

![Yields on dated bitcoin futures and the perpetual](figures/curve.png)

The curve was above spot on every day of the test period, and on 97% of BTC observations and 92% of ETH observations before it. Yields were much lower in the test period, at about 5% against 10%.

### Does the curve predict anything?

I tested the level, slope and weekly change of the yield against three later outcomes, over 7 and 30 days, on two coins. Of 36 tests, four survive Holm's correction in the test period. All four are the level predicting the hedged return. The same four survived in development.

| Level predicts hedged return, test | Basis points per point of yield | R² against the running mean |
|---|---:|---:|
| BTC, 7 days | 3.7 | 0.31 |
| BTC, 30 days | 12.6 | 0.78 |
| ETH, 7 days | 3.6 | 0.38 |
| ETH, 30 days | 12.4 | 0.83 |

Time passing alone would give about 8 basis points over 30 days, so high yields also tended to fall. No predictor beat the running mean for spot prices by more than 0.0005 in R².

### Gaps between neighbouring contracts

I ran an Engle-Granger test, which asks whether two prices keep returning to a fixed relationship, on 16 pairs of contracts in the test period. None passed after correction. One of ten passed in development. A trading rule with a hedge ratio from the previous 30 days made 268 trades. They averaged +0.8 basis points before costs and −23.2 after (standard error 1.1, which treats trades as independent).

## What could be wrong

- **Power.** On development days with two contracts, I estimated that 699 days could detect a gap of about 3.7% a year. The useful amount was 0.5%.
- **Prices.** I trade at the last price of the hour. In thin contracts that price can be old. A trade needs at least one print in the hour, which helps but does not fix it.
- **Liquidity.** There is no market impact. That matters little for BTC and a lot for the small coin-margined contracts.
- **Collateral.** The daily check found one day, 9 May 2025, when cash collateral was below zero. Shorter spikes are not seen.
- **Settlement.** My averages use minutes and Binance uses seconds. Using the published prices changes the USDT results by less than 0.003% a year.
- **One history.** Four years of development and two of test cover only a few funding booms.

## Decision

Keep the fixed roll. The yield rule did not meet the standard I set, which needed the whole interval above zero. The coin-margined result deserves a new test with account sizes that fit the market, on data after November 2026.

Celine Sana
