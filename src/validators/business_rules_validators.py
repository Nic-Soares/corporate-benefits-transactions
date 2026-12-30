"""Business-rule validations: where each wallet can be used.

Proprietary-network cards (`OWN`, the 3-party model): the cardholder picks an
option on the terminal (Food, Meal or Others) and the issuer routes inside it;
the establishment's CNAE must accept the wallet. Brand cards (Visa,
Mastercard, Elo: the 4-party model): the brand must accept the establishment's
MCC, and the issuer picks the wallet from that MCC.
"""

from typing import Any

import polars as pl

from src.domain.acceptance import Acceptance
from src.domain.status import status_on
from src.table import Table, as_table, find_all, find_one
from src.validators._common import (
    PASS,
    PROPRIETARY_MODALITIES,
    RULES,
    fail,
    not_found,
    transaction_date,
)

BUSINESS_RULES = RULES["business_rules_validations"]


def _card_and_establishment(
    transaction: dict[str, Any], cards_df: pl.DataFrame, establishments_df: pl.DataFrame
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """(card, establishment, failure) — failure is set when a record is missing."""
    card = find_one(cards_df, id=transaction["card_id"])
    if card is None:
        return None, None, not_found("card")
    establishment = find_one(establishments_df, id=transaction["establishment_id"])
    if establishment is None:
        return card, None, not_found("establishment")
    return card, establishment, None


def validate_mcc_brand(
    transaction: dict[str, Any],
    cards_df: pl.DataFrame,
    establishments_df: pl.DataFrame,
    mcc_modalities_df: pl.DataFrame,
) -> dict[str, Any]:
    """The card's brand accepts the establishment's MCC."""
    card, establishment, failure = _card_and_establishment(transaction, cards_df, establishments_df)
    if failure:
        return failure
    if card["modality_id"] in PROPRIETARY_MODALITIES:
        return PASS  # proprietary network: the CNAE rule applies

    error_code = BUSINESS_RULES["mcc_brand"]["error_code"]
    rule = find_one(
        mcc_modalities_df, mcc_code=establishment["mcc_code"], modality_id=card["modality_id"]
    )
    if rule is None:
        return fail(error_code, "mcc_not_accepted_by_brand")
    if not rule["active"]:
        return fail(error_code, "mcc_rule_inactive")
    return PASS


def _acceptance(cnae_wallets_df: pl.DataFrame | Table, mcc_wallets_df: pl.DataFrame | Table):
    """The acceptance rule of these tables (`src/domain/acceptance.py`), built once."""
    cnae, mcc = as_table(cnae_wallets_df), as_table(mcc_wallets_df)
    key = ("acceptance", id(mcc))
    if key not in cnae.memo:
        cnae.memo[key] = Acceptance(cnae.rows, mcc.rows)
    return cnae.memo[key]


def _sole(candidates: list[dict[str, Any]]) -> str | None:
    """The id of the only candidate; None when there are several: choosing one by
    priority would pile the declines on the first wallets of the list."""
    return candidates[0]["id"] if len(candidates) == 1 else None


def _route(
    transaction: dict[str, Any],
    cards_df: pl.DataFrame,
    establishments_df: pl.DataFrame,
    card_wallets_df: pl.DataFrame | Table,
    wallets_df: pl.DataFrame,
    cnae_wallets_df: pl.DataFrame,
    mcc_wallets_df: pl.DataFrame,
) -> tuple[dict[str, Any], str | None]:
    """(answer, intended card wallet id): one walk of the routing gives what the
    issuer charges (`route_wallet`) and where the attempt was going
    (`intended_wallet`).

    The candidates, in order: proprietary network — the wallets of the option
    picked on the terminal (`wallet_option`); brand — `wallet_priority`; cash
    withdrawal — `withdrawal_wallets`, brand cards only. Each must be held by
    the card, active (card wallet, already activated, and wallet), accepted here (CNAE on the
    proprietary network, MCC on a brand; GIFT takes any MCC) and have the
    balance; the first that passes wins. The first step no candidate passes
    gives the reason (57), and balance is last (51), with the first candidate.
    """
    card, establishment, failure = _card_and_establishment(transaction, cards_df, establishments_df)
    if failure:
        return failure, None

    rule = BUSINESS_RULES["wallet_routing"]
    proprietary = card["modality_id"] in PROPRIETARY_MODALITIES
    if transaction["transaction_type"] == "withdrawal":
        if proprietary:
            return fail(rule["error_code"], "withdrawal_not_allowed"), None
        priority = rule["withdrawal_wallets"]
    elif proprietary:
        priority = rule["proprietary_options"].get(transaction["wallet_option"], [])
    else:
        priority = rule["wallet_priority"]

    held = {row["wallet_id"]: row for row in find_all(card_wallets_df, card_id=card["id"])}
    candidates = [held[wallet] for wallet in priority if wallet in held]
    if not candidates:
        return fail(rule["error_code"], "wallet_not_on_card"), None

    enabled = {row["id"] for row in find_all(wallets_df, active=True)}
    today = transaction_date(transaction)
    active = [
        c
        for c in candidates
        if status_on(c, today) == "active"
        and c["wallet_id"] in enabled
        and c.get("activation_date", today) <= today
    ]
    if not active:
        return fail(rule["error_code"], "card_wallet_inactive"), _sole(candidates)

    acceptance = _acceptance(cnae_wallets_df, mcc_wallets_df)
    if proprietary:
        accepted = acceptance.by_cnae(establishment["main_cnae"])
        reason = "wallet_not_accepted_at_cnae"
    else:
        accepted = acceptance.by_mcc(establishment["mcc_code"])
        reason = "no_wallet_for_mcc"
    usable = [c for c in active if c["wallet_id"] in accepted]
    if not usable:
        return fail(rule["error_code"], reason), _sole(active)

    for card_wallet in usable:
        if card_wallet["current_balance"] >= transaction["amount"]:
            return PASS | {"card_wallet_id": card_wallet["id"]}, card_wallet["id"]
    # Declined for balance: the wallet it would have charged first comes back too
    balance_code = RULES["balance_and_limits_validations"]["current_balance"]["error_code"]
    first = usable[0]["id"]
    return fail(balance_code, "insufficient_balance") | {"card_wallet_id": first}, first


def route_wallet(transaction: dict[str, Any], *tables: pl.DataFrame | Table) -> dict[str, Any]:
    """The card wallet the issuer charges; it comes back as `card_wallet_id`.
    The tables and the rules are those of `_route`."""
    return _route(transaction, *tables)[0]


def intended_wallet(transaction: dict[str, Any], *tables: pl.DataFrame | Table) -> str | None:
    """The card wallet an attempt was going to, whatever declined it, from what the
    issuer knows: the one the routing (`_route`) reaches or, when a step rules out
    every candidate, the one that got to that step if it was alone. None when
    several did, or when the card holds none of the option's wallets."""
    return _route(transaction, *tables)[1]
