"""Fraud attempts, by scenario (`simulation.yaml → fraud`).

Typologies of the benefits-card market: someone other than the cardholder
uses the card. Each incident is a short burst on one card (or, for a point of
compromise, on several cards skimmed at the same shop). The attempts go
through the same issuer as the legit ones; `is_fraud` and `fraud_scenario`
label them.

An incident draws its day first, then a victim and terminals that exist by
then (ADR-021). A day weighs as much as the calendar says times the cards in
use that day, so each card in use runs the same risk whenever it was issued.
"""

import random
from bisect import bisect_right
from datetime import date, datetime, timedelta
from itertools import accumulate

from src.config import load_simulation
from src.domain.status import out_from
from src.entities import fake
from src.entities.establishments import CATEGORIES
from src.simulation.generator import TransactionGenerator
from src.simulation.seasons import Calendar

FRAUD = load_simulation()["fraud"]

# Shops with a physical terminal; each scenario keeps those the card's wallets fit
IN_PERSON = [c for c, rule in CATEGORIES.items() if not rule.get("online") and not rule.get("atm")]
WALLET_CAPTURES = ["APPLE_PAY", "GOOGLE_PAY", "MOBILE_NFC"]
SKIMMED_AT = ["fuel", "supermarket"]
# Tries to find an eligible victim before giving up on an incident
TRIES = 20
# Incidents also start in the days before the window, so its first days hold the
# rest of theirs: as many as the longest scenario lasts, from the skimmer's first
# day to the last use of a clone
LEAD_DAYS = FRAUD["skimming_days"] + FRAUD["clone_use_days"]["max"] + 1


class Victims:
    """The cards a scenario can hit, and the days it can: a day's weight is the
    calendar's times the cards in use."""

    def __init__(self, cards: list[dict], days: list[datetime], calendar: Calendar) -> None:
        self.cards = sorted(cards, key=lambda c: c["issue_date"])
        self.issued = [c["issue_date"] for c in self.cards]
        self.days = days
        outs = sorted(out for c in self.cards if (out := out_from(c)))
        in_use = [bisect_right(self.issued, d.date()) - bisect_right(outs, d.date()) for d in days]
        self.cum = list(
            accumulate(calendar.weight(d) * n for d, n in zip(days, in_use, strict=True))
        )

    def day(self) -> datetime | None:
        if not self.cum or not self.cum[-1]:
            return None
        return random.choices(self.days, cum_weights=self.cum)[0]

    def on(self, day: date) -> list[dict]:
        """The cards in use on `day`."""
        return [c for c in self.cards[: bisect_right(self.issued, day)] if in_use(c, day)]

    def draw(self, day: date) -> dict | None:
        """A card in use on `day`, each with the same chance."""
        issued = bisect_right(self.issued, day)
        for _ in range(TRIES if issued else 0):
            card = self.cards[random.randrange(issued)]
            if in_use(card, day):
                return card
        return None


def in_use(card: dict, day: date) -> bool:
    """Issued by `day` and still active on it."""
    out = out_from(card)
    return card["issue_date"] <= day and (out is None or day < out)


class FraudGenerator:
    def __init__(self, generator: TransactionGenerator) -> None:
        """Uses the legit generator's cards, terminals and calendar."""
        self.g = generator
        self.start, self.end = generator.days[0], generator.days[-1] + timedelta(days=1)
        lead = [self.start - timedelta(days=d) for d in range(LEAD_DAYS, 0, -1)]
        days = [*lead, *generator.days]

        def victims(condition) -> Victims:
            return Victims([c for c in generator.cards if condition(c)], days, generator.calendar)

        self.any_card = victims(lambda c: True)
        self.physical = victims(lambda c: c["card_type"] == "physical")
        self.open_wallet = victims(
            lambda c: c["modality_id"] != "OWN" and "GIFT" in generator.wallets_by_card[c["id"]]
        )
        self.new_cards = [c for c in self.physical.cards if c["issue_date"] >= days[0].date()]
        # States with terminals of each category, for "far from home"
        self.states: dict[str, list[str]] = {}
        self.state_of: dict[str, str] = {}  # terminal id → state
        for key, pool in generator.local.items():
            if len(key) == 2:
                category, state = key
                self.states.setdefault(category, []).append(state)
                self.state_of |= {t["id"]: state for t in pool.terminals}

    # --- helpers ------------------------------------------------------------

    def _home_state(self, card: dict) -> str:
        return self.g.home[card["cardholder_id"]][1]

    def _terminal(
        self, category: str, state: str, types: tuple[str, ...], day: date
    ) -> dict | None:
        """A terminal of these types installed by `day`, by popularity."""
        pool = self.g.local.get((category, state))
        if pool is None:
            return None
        usable = [
            (t, w)
            for t, w in zip(pool.terminals, pool.weights, strict=True)
            if t["type"] in types and t["installation_date"] <= day
        ]
        if not usable:
            return None
        return random.choices([t for t, _ in usable], weights=[w for _, w in usable])[0]

    def _far(self, card: dict, categories: list[str], types: tuple[str, ...], day: date):
        """(category, terminal) installed by `day` in a state other than the
        cardholder's, where the card's wallets work: fraudsters learn fast where
        a card passes."""
        home = self._home_state(card)
        categories = [c for c in categories if self.g._fits(c, card)] or categories
        for _ in range(TRIES):
            category = random.choice(categories)
            states = [s for s in self.states.get(category, []) if s != home]
            if not states:
                continue
            terminal = self._terminal(category, random.choice(states), types, day)
            if terminal:
                return category, terminal
        return None

    def _installed(self, category: str, types: tuple[str, ...], day: date) -> dict | None:
        """Any terminal of the category and types installed by `day`."""
        terminals = [
            t
            for t in self.g.terminals.get(category, [])
            if t["type"] in types and t["installation_date"] <= day
        ]
        return random.choice(terminals) if terminals else None

    @staticmethod
    def _after(moment: datetime, minutes: tuple[int, int]) -> datetime:
        return moment + timedelta(minutes=random.randint(*minutes))

    # --- scenarios ----------------------------------------------------------

    def account_takeover_wallet(self) -> list[dict]:
        """The app account is taken over and the card added to a mobile wallet: a
        burst of wallet payments in shops of another state, within hours."""
        day = self.any_card.day()
        card = self.any_card.draw(day.date()) if day else None
        if not card:
            return []
        attempts, moment = [], None
        for _ in range(random.randint(3, 8)):
            if moment:
                moment = self._after(moment, (5, 60))
            found = self._far(card, IN_PERSON, ("POS",), (moment or day).date())
            if not found:
                break
            category, terminal = found
            moment = moment or self.g.calendar.at(day, category)
            attempts.append(
                self.g.attempt(
                    card,
                    category,
                    terminal,
                    moment,
                    random.choice(WALLET_CAPTURES),
                    amount=self.g.amount(category, 1.8),
                    fraud_scenario="account_takeover_wallet",
                )
            )
        return attempts

    def card_not_present(self) -> list[dict]:
        """A brand card's number used online: purchases over a few days that drain
        the open wallet."""
        online = [c for c in CATEGORIES if CATEGORIES[c].get("online") and c in self.g.terminals]
        day = self.open_wallet.day()
        card = self.open_wallet.draw(day.date()) if day else None
        if not card or not online:
            return []
        attempts, moment = [], None
        for _ in range(random.randint(4, 12)):
            category = random.choice(online)
            moment = self._after(moment, (10, 600)) if moment else self.g.calendar.at(day, category)
            terminal = self._installed(category, ("ECOMMERCE",), moment.date())
            if not terminal:
                continue
            attempts.append(
                self.g.attempt(
                    card,
                    category,
                    terminal,
                    moment,
                    "ECOMMERCE",
                    amount=self.g.amount(category, 2.0),
                    fraud_scenario="card_not_present",
                )
            )
        return attempts

    def intercepted_card(self) -> list[dict]:
        """A new card used before the cardholder gets it, in another state:
        contactless where no PIN is asked, chip attempts with a wrong PIN. The
        day follows the card's issue: this fraud follows the cards issued, not
        the cards in use."""
        if not self.new_cards:
            return []
        card = random.choice(self.new_cards)
        moment = datetime.combine(card["issue_date"], datetime.min.time()) + timedelta(
            days=random.randint(1, 5), hours=random.randint(8, 20)
        )
        if not in_use(card, moment.date()):
            return []
        attempts = []
        for _ in range(random.randint(2, 6)):
            moment = self._after(moment, (15, 720))
            found = self._far(card, IN_PERSON, ("POS",), moment.date())
            if not found:
                break
            category, terminal = found
            chip = random.random() < 0.3
            attempts.append(
                self.g.attempt(
                    card,
                    category,
                    terminal,
                    moment,
                    "CHIP" if chip else "CONTACTLESS",
                    amount=self.g.amount(category, 1.5),
                    pin="wrong" if chip else None,
                    fraud_scenario="intercepted_card",
                )
            )
        return attempts

    def point_of_compromise(self) -> list[dict]:
        """Cards skimmed at one shop over a couple of weeks (legit visits), then
        each cloned stripe used with the captured PIN in another state, days later."""
        day = self.physical.day()
        category = random.choice([c for c in SKIMMED_AT if c in self.g.terminals])
        shop = self._installed(category, ("POS", "TEF"), day.date()) if day else None
        if not shop:
            return []
        state = self.state_of.get(shop["id"])
        cards = self.physical.on(day.date())
        nearby = [c for c in cards if self._home_state(c) == state] or cards
        delay = FRAUD["clone_use_days"]
        attempts = []
        for card in random.sample(nearby, min(len(nearby), random.randint(4, 10))):
            visit_day = day + timedelta(days=random.randrange(FRAUD["skimming_days"]))
            visit = self.g.calendar.at(visit_day, category)
            # The legit visit where the card was skimmed
            attempts.append(self.g.attempt(card, category, shop, visit, "CHIP", pin="ok"))
            moment = visit + timedelta(days=random.randint(delay["min"], delay["max"]))
            for _ in range(random.randint(1, 3)):
                moment = self._after(moment, (10, 240))
                found = self._far(card, IN_PERSON, ("POS", "TEF"), moment.date())
                if not found:
                    break
                far_category, terminal = found
                attempts.append(
                    self.g.attempt(
                        card,
                        far_category,
                        terminal,
                        moment,
                        "MAG_STRIPE",
                        amount=self.g.amount(far_category, 1.5),
                        pin="ok",
                        fraud_scenario="point_of_compromise",
                    )
                )
        return attempts

    def generate(self, n_attempts: int) -> list[dict]:
        """Incidents by scenario weight until about `n_attempts` fraud attempts in
        the window; the part of an incident out of it is left out."""
        attempts: list[dict] = []
        fraud = 0
        for _ in range(n_attempts * TRIES):
            if fraud >= n_attempts:
                break
            incident = getattr(self, fake.weighted_key(FRAUD["scenarios"]))()
            incident = [a for a in incident if self.start <= a["date"] < self.end]
            attempts += incident
            fraud += sum(a["is_fraud"] for a in incident)
        return attempts
