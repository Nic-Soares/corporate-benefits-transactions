# ADR-021 — Fraud draws its day first; nothing is dated after the window

## Status
Accepted (2026-12-30; roadmap `EP-16`). Refines [ADR-011](011-fraud-labels.md);
the same rule the legit attempts follow since roadmap `ST-08.9`.

## Context
On v1.1.0 the fraud grew with the calendar for no reason in the config: 984
attempts in the first month and 7,460 in the last, 668 on the last day alone,
383 before the card's issue and 941 before the terminal's installation. The
generator chose the victim first, any card active today with the same chance,
then a day between the later of (issue, installation) and the end of the
window:
- a card issued in August had its whole year of risk in August;
- a card issued on the reference day, after the window, had no day left: the
  calendar gave it the last one (all of the 383, and the peak);
- only the first purchase of a burst looked at the installation date.

The old cards rose too (36 to 67 per 1,000 a month) by the same cause, through
the terminals: a purchase at a terminal installed late pulls the incident
late. Over six seeds, calendar taken out, their monthly rate went from 0.82 to
1.21 of the year's mean; with every terminal installed before the window, from
0.90 to 1.02. What was left in the first month came from the clones, used at
least three days after a visit inside the window.

The entities ended on the reference day (`--today`), and the window ends on
its eve. Dates past the end were cut to it: 1,631 cards issued on that day.

## Decision
- **The day first.** An incident draws its day with the calendar's weight
  times the cards in use that day, then a card among those in use, then
  terminals installed by the moment of each purchase.
- **Times the cards in use**, not the calendar alone: with a fixed number of
  incidents a day, and more cards every month, the risk of each card would
  fall along the year.
- **In use that day**, not today. Choosing only cards active today left the
  cards blocked later without any fraud, and gave the status away.
- **`intercepted_card` follows the cards issued.** It needs a new card. It is
  the one scenario whose rate per card in use can move, with the issues.
- **A skimmer works two weeks** (`skimming_days`). Each card's visit used to
  fall anywhere in the year.
- **Incidents start before the window too**, and only the part inside is
  kept, so the first days aren't short of fraud.
- **The data ends on the window's last day.** `today` in `date_ranges` is that
  day. A card or terminal due later doesn't exist yet, instead of being cut to
  the last day, which would only move the pile. A wallet is activated within
  the days left, so a card always has its wallets active by the end.
- **The export checks it**: two rules, and three measures in the profile, on a
  dataset with at least `fraud_min_attempts` of fraud.

## Consequences
- The three measures and both rules fail on v1.1.0 and pass now. A year at
  scale 4 (seed 42), v1.1.0 → now: fraud ÷ legit attempts, last third ÷ first,
  2.50 → 1.11; fraud per card in use, issued in the window ÷ before, 3.90 →
  1.07; last day ÷ the days like it before, 2.94 → 0.88; fraud before the
  card, the shop or the terminal, 1,324 → 0.
- The first ratio isn't exactly 1: over eight seeds, per card in use and with
  the calendar out, 1.05 on average (0.96 to 1.16). Fraud comes in bursts, a
  clone is used weeks after its incident's day, and the cards with the open
  wallet, the only ones `card_not_present` hits, grow 4% faster than the rest.
- A cardholder hired in the last weeks may have no card, and a shop accredited
  in them no terminal.
- A clone used in the first weeks may have no skimming visit in the data.
- With the same seed the entities change, so all of the data does: a new
  version of the dataset.
- Not changed here: the cards issued per month still grow along the year, and
  the attempts with them ([ADR-022](022-online-antifraud-disputes.md), item 9).
