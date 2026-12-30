# ADR-020 — The wallet every attempt was going to

## Status
Accepted (2026-12-30; roadmap `ST-14.1`). Extends [ADR-008](008-transaction-record.md).

## Context
`card_wallet_id` is the wallet the issuer charged, or would have charged on a
decline for balance. It is empty when the decline came before a wallet was
chosen: 367,436 of the 702,589 declines of v1.0.0 (52%). That is what an
issuer's record says, and it stays.

But approval per wallet needs every attempt to have a wallet. Computed on
`wallet_id` it leaves those declines out and comes out too high.

The simulator does know which wallet the cardholder meant to spend: the
generator draws it. A real issuer doesn't, so a column with it would leak the
simulation into the dataset.

## Decision
- **A second pair of columns**, `intended_card_wallet_id` (OLTP and
  `fact_transactions`) and `intended_wallet_id` (`fact_transactions`).
  `card_wallet_id` and `wallet_id` keep their meaning.
- **Inferred from what the issuer knows**: the option picked on the terminal,
  the place, the card's wallets and their balances at that moment. The wallet
  charged when there is one; otherwise the routing, even when another check
  declined the attempt.
- **One routing**: `_route` walks it once and gives both answers;
  `route_wallet` returns the first, `intended_wallet` the second.
- **Empty rather than guessed**: when a step rules out every candidate and
  several had got to it, the column stays empty. Taking the first by priority
  would pile those declines on MEAL (brands) or MOBILITY (*Others*).
- **A reversal** keeps the wallets of its purchase.
- The export checks that the intended wallet is the charged one when there is
  one, belongs to the card and, on the proprietary network, is in the option
  picked on the terminal.

## Consequences
- At the scale of v1.0.0, 338,303 of the 367,436 declines without a wallet get
  an intended one; 29,133 stay empty (4% of the declines), mostly brand cards at
  an MCC none of their wallets takes (12,921) and *Others* at a CNAE that takes
  none of them (10,087).
- Approval per wallet, reversals left out, on `wallet_id` → on
  `intended_wallet_id`: MEAL 92.87% → 87.57%, FOOD 95.81% → 89.82%,
  MOBILITY 90.63% → 84.68%, GIFT 93.69% → 87.22%.
- On a brand card, GIFT takes any MCC: a card with an active GIFT always gets an
  intended wallet, GIFT where no other wallet is accepted, even when the brand
  itself declines the MCC.
- No new random draw: with the same seed, every other column of every table
  has the values of v1.0.0.
- The order of the rows in the Parquet files is not that of v1.0.0, and
  `fact_transactions_sample.csv`, drawn over that order, has other rows. The
  order was never part of what a seed reproduces: the code before this change
  doesn't give v1.0.0's order at scale 4 either. It is the order Postgres
  stores the rows in, which depends on its free space and on how wide a row
  is. Sort by `date` or `sequence_number` when it matters.
