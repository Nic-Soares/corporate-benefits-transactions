# ADR-022 — Online purchases, an issuer that suspects, disputes with an outcome

## Status
Proposed (2026-12-30; roadmap `EP-17`). Nothing here is implemented. It would
revise [ADR-011](011-fraud-labels.md), which left the block after a fraud out.

## Context
A dashboard built on v1.1.0 showed where the dataset stops looking like an
issuer's. Measured on v1.1.0, reversals left out:

| # | Gap | Evidence |
|---|---|---|
| 1 | Almost no online purchases | 35,684 attempts (0.63%), 26.36% of them fraud; 66.51% of the legit ones approved. On the proprietary network, 7,142 attempts and none approved: the online CNAEs (`4923`, `6319`) have no line in `cnae_wallets`, so only off-pattern attempts get there. On the brands, `digital_services` takes no wallet but GIFT |
| 2 | The issuer never suspects | No decline for suspected fraud and no block. The approval of a fraud burst doesn't fall along it: 55% on the first attempt, 45–50% from the second to the twelfth |
| 3 | Fraud at shops out of use | 16.74% of the fraud attempts are at a shop or terminal out of use that day, against 1.59% of the legit ones. The generator of the legit attempts avoids them (`inactive_usage_factor`); the fraud's doesn't |
| 4 | `disputed` is a flag | No date, status, result or amount for 17,154 disputes (R$ 1.29 million) |
| 5 | No technical declines | Every decline is a business rule |
| 6 | Magnetic stripe flat | 5.3–5.5% of the attempts every month |
| 7 | Two reasons almost unused | `daily_limit_exceeded` 69, `capture_not_supported` 64 (all of them virtual cards at a cash machine) |
| 8 | One year | No comparison with the year before |
| 9 | Volume grows 1.7× in the year | Legit attempts per card in use are flat; the cards aren't: 794 issued in September 2025, 2,740 in August 2026. Four companies in five are branches, registered between their holding's date and today, and employees are hired between that date and today, so both pile up near today. Not in the dashboard's list; found on the way |

## Proposal

### 1. Online purchases
- `online_share` per category: the share of its purchases made online, at an
  `ECOMMERCE` terminal of the same shop. Synthetic starting values: restaurant
  12% and supermarket 5% (delivery), health 8%, retail and home_office 20%,
  education 15%; `ride_hailing` and `digital_services` stay 100%.
- Proprietary network: lines for `4923` (MOBILITY) and `6319` (GIFT,
  EDUCATION) in `cnae_wallets`; brands: MCC `4899` for EDUCATION.
- Card not present on the proprietary network too, through the app's virtual
  card, where the online shop takes the wallet.
- Targets: 8–12% of the attempts online, legit approval within 5 points of
  the contactless one, fraud below 3% of the online attempts.
- No new column: `capture_type = 'ECOMMERCE'` and the terminal's type say it.

### 2. An issuer that suspects
- A new last group in `validation_order`, `risk_validations`, on what an
  issuer sees: attempts of the card in the last hour, a state other than the
  last purchase's within hours, a first mobile-wallet use far from home, an
  amount far above the wallet's. Never `is_fraud`.
- Over a threshold: code `59`, reason `suspected_fraud`. Legit purchases are
  caught too; target 20–35% of the fraud attempts and under 0.3% of the legit.
- After the second suspicion in a day, or a confirmed dispute, the card is
  blocked: code `62`, reason `card_blocked_fraud`, and unblocked by a new
  plastic some days later (`fraud_block_days`).
- New table `fact_card_blocks` (`id`, `card_id`, `blocked_at`, `unblocked_at`,
  `reason`): `dim_cards` holds only the last status, and a block that ends
  can't live there.

### 3. Where fraud happens
- A fraudster tries what is open: the same rule as the legit attempts
  (`inactive_usage_factor`), so 1–3% of the attempts at places out of use.
  `before_accreditation` and `before_installation` are gone since ADR-021.
- Victims whose cardholder left the company stay: an old card nobody watches
  is a plausible target, and the decline says so.

### 4. Disputes
- New table `fact_disputes` (`id`, `transaction_id`, `opened_at`, `reason`,
  `status`, `resolved_at`, `outcome`, `amount_disputed`, `amount_recovered`).
  Status `open` or `closed`; outcome `won`, `lost` or `partial`, empty while
  open. A dispute opened near the end of the window is still open.
- `fact_transactions.disputed` stays and equals "has a row there".
- A dispute won gives the money back: a `dispute_refund` movement in
  `fact_balance_movements`, so the ledger still holds.

### 5. Technical declines
- `91` (`issuer_unavailable`, `network_timeout`) and `96` (`system_error`):
  about 0.3% of the attempts, plus two or three short outages a year, each on
  one acquirer or brand. The cardholder tries again within minutes: the retry
  of `ST-15.3`, with these reasons.

### 6. Magnetic stripe
- The share at a terminal falls along the window by a yearly factor
  (`mag_stripe_yearly_factor`, about 0.6), the rest going to chip and
  contactless: from 5.4% to about 3.2% in twelve months. Skimming keeps using
  it, so its fraud share rises as the legit use falls.

### 7. Limits
- `daily_limit_exceeded` is rare because the limits are far above the use: on
  MEAL the 99.9th percentile of a day's spending is R$ 362 against a limit of
  R$ 600; on FOOD, R$ 1,245 against R$ 2,500. Lower them to about R$ 350 and
  R$ 1,200, which should give some thousands of declines. To be calibrated.
- `capture_not_supported` stays as it is: a terminal offers only what it
  takes, so a rare reason is the right answer.

### 8. Twenty-four months
Measured with the code of ADR-021 at scale 0.25, seed 42: 24 months hold 1.78
times the transactions of 12 (the first year has fewer cards) and `simulate`
takes 1.8 times as long. On v1.1.0's size:

| | 12 months | 24 months (estimate) |
|---|---:|---:|
| Transactions | 5.7 million | about 10 million |
| Dataset (Parquet) | 0.9 GB | about 1.6 GB |
| DuckDB file, local | 4.3 GB | about 7.7 GB |

Peak memory doesn't grow: the simulation goes month by month (ADR-016). Scale
2 with 24 months would keep the size of today. If item 9 is fixed the first
year has nearly as many cards as the second, and the factor gets close to 2.

### 9. A steady client base
- Draw the branches' registration and the admissions so the cards in use grow
  by a configured yearly rate (`client_growth`, 10% to start), not by the way
  the dates pile up.

## Consequences
- With the same seed, all of the data changes. It ships together with
  `EP-15`, in one new version. New tables and codes, a different volume and
  mix: **2.0.0** by the rule in `docs/runbooks/releases.md` (a change in the
  data's shape is major).
- Two new tables (17 → 19), one new validator group, three new codes. The
  OLTP schema, the DBML, the ETL, the dictionary, the rules of the export and
  the Kaggle page follow.
- Dashboards on 1.x keep working: no column leaves or changes meaning.
- Every rate above is an assumption, not a market statistic.

## Alternatives left out
- Columns on `fact_transactions` for the dispute (`disputed_at`, `outcome`…):
  empty on 99.7% of the rows, and a dispute changes after the transaction.
- A fraud score column: it would invite training on the simulator's own rule.
