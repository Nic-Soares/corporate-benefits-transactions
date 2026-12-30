# Changelog

## 1.1.1 (unreleased)

### Fixes

* Fraud no longer piles up at the end of the year. It fell on the days before a card's issue (383 attempts) or a terminal's installation (941), rose from 984 attempts in the first month to 7,460 in the last, and peaked on 31 August (668). Now an incident draws its day first, then a card in use and terminals installed by then: fraud per card in use follows the calendar ([ADR-021](docs/adr/021-fraud-day-first.md))
* Nothing is dated after the window: 1,631 cards were issued, and 69 terminals installed, on 1 September 2026. A cardholder hired in the last weeks may have no card yet, and a shop accredited in them no terminal
* A skimmed shop's visits fall within two weeks, not anywhere in the year

### Quality

* 5 more checks (93): two rules on the dates and three measures of fraud over time

Same tables and columns as 1.1.0, but every generated record changes, ids included: recompute any reference number taken from 1.1.0, and don't join files of the two versions.

## 1.1.0 (2026-12-30)

### Features

* The wallet every attempt was going to: `intended_card_wallet_id` and `intended_wallet_id` in `fact_transactions` (the first also in the OLTP `transactions`), filled on declines that came before a wallet was chosen, so approval by wallet counts them; empty when several wallets were possible ([ADR-020](docs/adr/020-intended-wallet.md))
* 5 more quality checks (88): the new foreign keys and the rules of the intended wallet

`card_wallet_id` and `wallet_id` keep their meaning, and every column of 1.0.0 has the same values. The order of the rows can differ, so `fact_transactions_sample.csv` holds other rows.

## 1.0.0 (2026-11-03)

First public release.

### Features

* A synthetic dataset of Brazilian benefit-card transactions: programs, wallets, the issuer's proprietary network (CNAE) and the brands (MCC), answered by a simulated issuer with ISO 8583 codes and decline reasons
* `setup → simulate → etl → export` (`make dataset`): PostgreSQL as the OLTP model, a DuckDB star schema, Parquet with a data dictionary, a quality report and `dataset_metadata.json`
* Spending that follows each wallet's monthly credit; a calendar of weekdays, national holidays, Christmas Eve and Black Friday; monthly approval that varies between about 85% and 90%; a year-end credit
* Fraud labelled by scenario, and disputes including friendly fraud
* Statuses over time (`status_since`): records were active until their status began
* Reproducible runs: versioned public sources (IBGE, MCC), the seed, the window, the code commit and the config hashes in the metadata
* Volume: month-by-month simulation, `setup --scale N`; a year at scale 4 is 5.7 million transactions
* 83 quality checks and a statistical profile that stop the export when the data breaks its shape
