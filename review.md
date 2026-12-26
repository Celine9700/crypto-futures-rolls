# Mistakes I found in my own work

All of these were found before the test period was opened, except where it says so.

| What was wrong | How I found it | Fix |
|---|---|---|
| Settlement used a 30-minute average for every contract. Before 11 November 2024 the exchange used 60 minutes. My price was typically 17 basis points out. | Comparing with 134 published delivery prices in the development report | Window depends on the expiry date. A test checks a real contract on each side of the change. |
| EOS, ETC and TRX contracts stopped trading in January 2021, but the archive repeats the last price for a day and my accounts carried it until March. They showed gains of about 65% to 110% a year. | Those coins stood out in the development table | Early closures are detected and settled at the index. `test_a_contract_closed_early_is_settled_then_and_not_carried_at_a_dead_price` |
| The missing-contract alarm compared coins with each other. A quarter missing for every coin would have been silent. | `test_quality_checks_find_planted_faults` | The calendar is worked out from the last-Friday rule. |
| Forecasts could be fitted on a return that ended one hour after the decision. | Rereading the timing before the first run | One more row is held back. `test_out_of_sample_forecast_ignores_the_future` |
| A contract with no trade for 24 hours vanished from the list even while it was held, and the run crashed. | First development run | It can be kept but not entered. `test_a_held_contract_that_stops_trading_is_kept` |
| Three expiry-day index files are missing from the archive, so three contracts had no settlement price. | The download report | The monthly file holds the same minutes. |
| Four days in August 2023 were missing from every coin-margined monthly file. | The missing-bars check | Filled from daily files. |
| Collateral reached zero on some development days with a 10% floor. | The worst-margin column | Floor raised to 20% before the protocol was frozen. |
| The panel query ran for minutes because the database guessed the list of days had one row. | Timing each statement | A setting, explained in `warehouse.py`. |

## Checks that agreed

- Every test account was rebuilt from its trades and the raw files, without the database. Largest gap: under $0.000001 on $1 million.
- On invented prices, a contract-by-contract sum matches the daily accounts within $0.0001.
- Changing every price and volume from 07:00 on one day onward leaves all earlier decisions the same, for four rules and both contract types.
- The regression errors and Holm's correction match statsmodels.

## After the test

The test period was run once. I then added a field to the list of trades so accounts could be rebuilt. Repeating the calculation gave the same daily returns to nine decimal places, which is how they are saved.
