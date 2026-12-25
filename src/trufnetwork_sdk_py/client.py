"""
TRUF NETWORK Python SDK – Client

Migration notice (Cache API)
----------------------------
•   Version ≤ cache update: The methods get_records, get_first_record, and get_index returned
    bare lists / StreamRecord objects.
•   Version cache update+1 introduced cache-aware responses.  For backward compatibility we
    keep a *bridge* behavior: if `use_cache` is **omitted**, the old format is
    returned **with a DeprecationWarning**.
•   The bridge will be removed in **version cache update+1.0.0** (next major).  After that,
    ommitting `use_cache` will just return the new CacheAwareResponse structure, but without a warning, defaulting to False.
Action (current version):
    –   **Always pass** the `use_cache` keyword when you migrate:
         • `use_cache=False`  → bypass cache **and** return the **new** `CacheAwareResponse` structure (no warning).
         • `use_cache=True`   → consult cache and return `CacheAwareResponse`.
    –   Omitting `use_cache` continues to yield the **legacy** list/record structure but emits a `DeprecationWarning`.

After bridge removal (next major):
    • Omitting `use_cache` will behave exactly the same as `use_cache=False` – it will return a `CacheAwareResponse` **without** any warning.
    • The legacy structure will no longer be available.

See tests in `tests/test_cache_support.py` for working examples.
"""

import json
import math
import warnings
from collections.abc import Mapping

import trufnetwork_sdk_c_bindings.exports as truf_sdk
import trufnetwork_sdk_c_bindings.go as go

from typing import Any, TypedDict, Literal, cast, overload, Generic, TypeVar, Optional, Required, NotRequired

from pydantic import BaseModel

from .forecast import (
    BookLevel,
    BucketDepth,
    MarketForecast,
    forecast_from_depth,
)
from .market_buckets import bucket_bounds_from_market_data


T = TypeVar("T")

# Sentinel meaning "keyword not supplied"
_UNSET: Literal[None] = None

# Expose StreamType constants at the Python level
STREAM_TYPE_PRIMITIVE = cast(Literal["primitive"], truf_sdk.StreamTypePrimitive)
STREAM_TYPE_COMPOSED = cast(Literal["composed"], truf_sdk.StreamTypeComposed)
VISIBILITY_PUBLIC = truf_sdk.VisibilityPublic
VISIBILITY_PRIVATE = truf_sdk.VisibilityPrivate


class Record(TypedDict):
    date: int  # UNIX
    value: float


class RecordBatch(TypedDict):
    stream_id: str
    inputs: list[Record]


class StreamDefinitionInput(TypedDict, total=False):
    stream_id: Required[str]
    stream_type: Required[Literal["primitive", "composed"]]
    # allow_zeros (default False) toggles per-stream persistence of
    # value=0 inserts. Marked optional via total=False so existing
    # callers that only set stream_id/stream_type continue to work.
    allow_zeros: bool


class StreamLocatorInput(TypedDict):
    stream_id: str
    data_provider: str | None


class StreamExistsResult(TypedDict):
    stream_id: str
    data_provider: str
    exists: bool


class RoleMembershipStatus(TypedDict):
    wallet: str
    is_member: bool


class RoleMember(TypedDict):
    wallet: str
    granted_at: int
    granted_by: str


class AttestationMetadata(TypedDict):
    request_tx_id: str
    attestation_hash: bytes
    requester: bytes
    created_height: int
    signed_height: int | None
    encrypt_sig: bool


class AttestationSignatureVerification(TypedDict):
    """Result of attestation signature verification"""

    validator_address: str  # Ethereum address of validator who signed (0x...)
    canonical_payload: bytes  # The payload that was signed (excludes signature)
    signature: bytes  # The 65-byte signature (R || S || V)


class BridgeHistory(TypedDict):
    """Transaction history record from the bridge extension."""
    type: str
    amount: str
    from_address: str | None
    to_address: str | None
    internal_tx_hash: str | None
    external_tx_hash: str | None
    status: str
    block_height: int
    block_timestamp: int
    external_block_height: int | None


class ParsedAttestationPayload(BaseModel):
    """Parsed attestation payload structure

    Attributes:
        version: Payload format version (currently 1)
        algorithm: Signature algorithm (0 = secp256k1)
        block_height: Block height when attestation was created
        data_provider: Data provider address (0x...)
        stream_id: Stream identifier
        action_id: Numeric action identifier
        arguments: List of decoded arguments passed to the action
        result: List of decoded rows from the query result
    """

    version: int
    algorithm: int
    block_height: int
    data_provider: str
    stream_id: str
    action_id: int
    arguments: list[Any] = []
    result: list[dict[str, Any]] = []


class FeeDistribution(TypedDict):
    recipient: str
    amount: str


class TransactionEvent(TypedDict):
    tx_id: str
    block_height: int
    method: str
    caller: str
    fee_amount: str
    fee_recipient: str | None
    metadata: str | None
    fee_distributions: list[FeeDistribution]


class TransactionFeeEntry(TypedDict):
    tx_id: str
    block_height: int
    method: str
    caller: str
    total_fee: str
    fee_recipient: str | None
    metadata: str | None
    distribution_sequence: int
    distribution_recipient: str | None
    distribution_amount: str | None


class TaxonomyDetails(TypedDict):
    stream_id: str
    child_streams: list["TaxonomyDefinition"]
    # start_date: int
    created_at: int
    # group_sequence: int


class TaxonomyDefinition(BaseModel):
    stream: StreamLocatorInput
    weight: int | float


# Order Book type definitions


class MarketInfo(TypedDict):
    """Market information.

    ``winning_outcome`` is True when YES won and False when NO won. None means
    not settled while ``settled`` is False, and refunded while ``settled`` is
    True: the market settled INVALID, every YES and NO share was paid $0.50
    and every open bid refunded at its locked price. Use
    :func:`is_market_refunded`.
    """
    id: int
    hash: bytes
    query_components: bytes  # ABI-encoded (address, bytes32, string, bytes)
    bridge: str  # Bridge namespace (mainnet: eth_usdc, eth_truf)
    settle_time: int
    settled: bool
    winning_outcome: bool | None  # None: not settled, or refunded when settled
    settled_at: int | None
    max_spread: int
    min_order_size: int
    created_at: int
    creator: bytes


class MarketSummary(TypedDict):
    """Market summary for list results.

    ``winning_outcome`` reads as in :class:`MarketInfo`: None with ``settled``
    True means refunded, not unsettled.
    """
    id: int
    hash: bytes
    settle_time: int
    settled: bool
    winning_outcome: bool | None  # None: not settled, or refunded when settled
    max_spread: int
    min_order_size: int
    created_at: int


class MarketValidation(TypedDict):
    """Market collateral validation result"""
    valid_token_binaries: bool
    valid_collateral: bool
    total_true: int
    total_false: int
    vault_balance: str
    expected_collateral: str
    open_buys_value: int


class OrderBookEntry(TypedDict):
    """Single order book entry"""
    wallet_address: bytes
    price: int
    amount: int
    last_updated: int


class UserPosition(TypedDict):
    """User position in a market"""
    query_id: int
    outcome: bool
    price: int
    amount: int
    last_updated: int


class DepthLevel(TypedDict):
    """Market depth at price level"""
    price: int
    buy_volume: int
    sell_volume: int


class FullDepthLevel(TypedDict):
    """Market depth at one outcome's price level, as get_full_market_depth
    returns it.

    The ``outcome`` tag is what a ``DepthLevel`` leaves implicit, because the
    call it comes from asked for one outcome. True=YES, False=NO.
    """
    outcome: bool
    price: int
    buy_volume: int
    sell_volume: int


class MarketActivity(TypedDict):
    """One market's filled volume and participation over a time window, as
    get_market_activity returns it.

    Volume is in cents of ``bridge``'s collateral token and is never summable
    across bridges. ``volume_cents``, ``direct_cents`` and ``mint_burn_cents``
    are decimal strings because NUMERIC(78,0) exceeds what a JSON number holds
    exactly. Check ``coverage_complete`` before trusting a zero: when it is
    False, the market was created before the earliest block the node still
    holds, so fills may be missing.
    """
    bridge: str
    volume_cents: str
    direct_cents: str
    mint_burn_cents: str
    unique_traders: int
    fill_count: int
    direct_fill_count: int
    shares_traded: int
    first_event_ts: int | None
    last_event_ts: int | None
    coverage_from_block: int
    coverage_complete: bool


class ConsolidatedLevel(TypedDict):
    """One price level of a consolidated order book, in the requested frame.

    ``native`` rests in this outcome's own book and fills as a direct match.
    ``inverse`` rests in the opposite outcome's book at ``100 - price`` and
    fills by minting a share pair on the ask side or burning one on the bid
    side. ``total`` is their sum.
    """
    price: float
    total: float
    native: float
    inverse: float


class ConsolidatedOrderBook(TypedDict):
    """One outcome's book with the opposite outcome's quotes folded in.

    ``is_crossed`` reports the best bid sitting at or above the best ask. That
    is a real state a consolidated book can hold indefinitely, not bad data:
    a YES bid at 61 and a NO bid at 45 read as a bid at 61 over an ask at 55,
    and the engine never matches them because 61 + 45 is not 100.
    """
    query_id: int
    outcome: bool
    bids: list[ConsolidatedLevel]
    asks: list[ConsolidatedLevel]
    is_crossed: bool


ConsolidatedFillPath = Literal["direct", "mint", "burn"]


class ConsolidatedFill(TypedDict):
    """One leg of a quoted fill, and how it reaches the chain.

    ``direct`` matches an order resting in the same outcome's book. ``mint``
    pairs two buys and ``burn`` pairs two sells, and both need the two prices
    to sum to exactly 100.

    ``price`` is what each share on this leg pays or receives.
    ``level_price`` is the ladder level the liquidity rested at, and the two
    differ only on a sell: a direct match pays the seller the submitted limit
    rather than each resting bid's own price, so one order can take several
    bids and be paid the same on all of them. Anything showing which levels an
    order consumed reads ``level_price``; anything totalling money reads
    ``price``.
    """
    price: float
    level_price: float
    shares: float
    path: ConsolidatedFillPath


class ConsolidatedBuyQuote(TypedDict):
    """What a buy of a given size can expect.

    ``available_shares`` is the most one order can fill at any price, which is
    less than the ladder's total whenever inverse volume rests at more than one
    price. ``estimated_total_cost`` is in dollars: native legs pay their own
    price and the inverse leg pays the limit. ``limit_price`` and
    ``average_price`` are None when nothing fills.
    """
    limit_price: float | None
    filled_shares: float
    available_shares: float
    estimated_total_cost: float
    average_price: float | None
    is_fully_filled: bool
    fills: list[ConsolidatedFill]


class ConsolidatedSellQuote(TypedDict):
    """What a sell of a given size can expect.

    ``estimated_proceeds`` is in dollars and every share pays the submitted
    limit, so ``average_price`` is always that limit. A direct match pays the
    seller the ask price and refunds the buyer the difference, which is why
    crediting each resting bid its own price overstates a multi-level sell.
    """
    limit_price: float | None
    filled_shares: float
    available_shares: float
    estimated_proceeds: float
    average_price: float | None
    is_fully_filled: bool
    fills: list[ConsolidatedFill]


class BestPrices(TypedDict):
    """Best bid/ask spread"""
    best_bid: int | None
    best_ask: int | None
    spread: int | None


class UserCollateral(TypedDict):
    """User's total collateral locked"""
    total_locked: str
    buy_orders_locked: str
    shares_value: str


class DistributionSummary(TypedDict):
    """Fee distribution summary"""
    distribution_id: int
    total_fees_distributed: str
    total_lp_count: int
    block_count: int
    distributed_at: int


class LPRewardDetail(TypedDict):
    """LP reward detail"""
    wallet_address: bytes
    reward_amount: str
    total_reward_percent: str


class RewardHistory(TypedDict):
    """Reward history entry"""
    distribution_id: int
    query_id: int
    reward_amount: str
    total_reward_percent: str
    distributed_at: int


# Binary action TypedDicts


class BooleanResultOutput(TypedDict):
    """Output from parse_boolean_result"""
    result: bool  # The boolean outcome (TRUE/FALSE)
    action_id: int  # The action ID (one of the binary ones: 6-9 or 12)


class OutcomeResultOutput(TypedDict):
    """Output from parse_outcome_result"""
    outcome: Literal[1, 0, -1]  # OUTCOME_YES, OUTCOME_NO or OUTCOME_INVALID
    action_id: int  # The action ID (one of the outcome ones: 13-16)


class DecodedQueryComponents(TypedDict):
    """Decoded query components"""
    data_provider: str  # 0x-prefixed Ethereum address
    stream_id: str  # 32-character stream ID
    action_id: str  # Action name
    args: str  # Hex-encoded arguments


class MarketData(TypedDict):
    """Structured content of a prediction market's query components.

    ``timestamp`` (the point in the stream the query observes, unix seconds),
    ``frozen_at`` (the block height the data is pinned to; None means latest),
    ``base_time`` and ``time_interval`` are produced by
    ``contractsapi.DecodeMarketData`` in sdk-go, which this SDK calls through its
    compiled bindings. They are ``NotRequired`` so that a market decoded by
    bindings built against an older sdk-go still types, but
    ``get_market_forecast`` refuses such a market rather than forecasting on a
    weaker identity than sdk-go and sdk-js apply. Read them with ``.get()``.

    The outcome actions (ids 13-16) reuse the types whose rule they share:
    price_above_threshold_v2 is "above", price_below_threshold_v2 "below" and
    index_change_in_range_v2 "change_between". value_in_range_v2 is "range":
    its bounds are half-open and either may be open, unlike "between" (id 8),
    which includes both ends and always has two numbers. ``action_id`` tells a
    v2 market from a v1 one.
    """
    data_provider: str
    stream_id: str
    action_id: str
    type: Literal["above", "below", "between", "equals", "change_between", "range", "unknown"]
    # Strike values in the order the action declares them, one entry per slot.
    # A "change_between" or "range" market may strike an open tail, which
    # arrives as an empty string in place rather than a shorter list --
    # dropping it would slide the remaining bound into the wrong position.
    thresholds: list[str]
    timestamp: NotRequired[int | None]
    # None for the outcome actions, which have no frozen_at.
    frozen_at: NotRequired[int | None]
    # What a "change_between" market measures its change over: the index base
    # date, and how far back to look for the comparison value. None for every
    # other market type, which has no such argument; base_time is None for
    # index_change_in_range_v2 as well. Both are part of a market's identity
    # rather than presentation -- a year-over-year market and a
    # month-over-month one over the same stream and observation time are asking
    # different questions.
    base_time: NotRequired[int | None]
    time_interval: NotRequired[int | None]
    # Outcome actions (ids 13-16) only, in seconds: how long after timestamp
    # the market waits for the print before it is refunded, and how far from
    # timestamp a record's stamp may be. None for every other action.
    window: NotRequired[int | None]
    tolerance: NotRequired[int | None]


# ═══════════════════════════════════════════════════════════════
#           ACTION REGISTRY
# ═══════════════════════════════════════════════════════════════

# Action Registry - Maps action names to their metadata
# These correspond to the actions defined in the node's migrations
ACTION_REGISTRY: dict[str, dict[str, Any]] = {
    # Numeric actions (IDs 1-5) - return uint256[], int256[]
    "get_record": {
        "id": 1,
        "name": "get_record",
        "is_binary": False,
        "is_outcome": False,
        "description": "Get record value at a specific timestamp",
    },
    "get_index": {
        "id": 2,
        "name": "get_index",
        "is_binary": False,
        "is_outcome": False,
        "description": "Get index value at a specific timestamp",
    },
    "get_change_over_time": {
        "id": 3,
        "name": "get_change_over_time",
        "is_binary": False,
        "is_outcome": False,
        "description": "Get change in value over a time period",
    },
    "get_last_record": {
        "id": 4,
        "name": "get_last_record",
        "is_binary": False,
        "is_outcome": False,
        "description": "Get the most recent record value",
    },
    "get_first_record": {
        "id": 5,
        "name": "get_first_record",
        "is_binary": False,
        "is_outcome": False,
        "description": "Get the earliest record value",
    },
    # Binary actions - return bool (TRUE/FALSE).
    #
    # The ids here are not contiguous and the binary ones are not a range: the
    # node also defines 10 (get_high_value) and 11 (get_low_value), which are
    # numeric and have no input type, create helper or decode case in this SDK,
    # so they are deliberately absent. Anything deciding whether an action is
    # binary must ask this registry rather than compare against a bound --
    # widening a bound to reach 12 would admit 10 and 11 as well, and a high or
    # low price resolves YES for essentially any stream under the numeric
    # "value > 0" rule.
    "price_above_threshold": {
        "id": 6,
        "name": "price_above_threshold",
        "is_binary": True,
        "is_outcome": False,
        "description": "TRUE if value > threshold",
    },
    "price_below_threshold": {
        "id": 7,
        "name": "price_below_threshold",
        "is_binary": True,
        "is_outcome": False,
        "description": "TRUE if value < threshold",
    },
    "value_in_range": {
        "id": 8,
        "name": "value_in_range",
        "is_binary": True,
        "is_outcome": False,
        "description": "TRUE if min <= value <= max",
    },
    "value_equals": {
        "id": 9,
        "name": "value_equals",
        "is_binary": True,
        "is_outcome": False,
        "description": "TRUE if value = target ± tolerance",
    },
    "index_change_in_range": {
        "id": 12,
        "name": "index_change_in_range",
        "is_binary": True,
        "is_outcome": False,
        "description": (
            "TRUE if min <= percentage change < max "
            "(e.g., 'Will inflation land between 2% and 3%?')"
        ),
    },
    # Outcome actions (IDs 13-16, node migration 063) - return one numeric row
    # whose value is 1 (YES), 0 (NO) or -1 (INVALID). They are not binary:
    # parse_boolean_result refuses them and parse_outcome_result reads them. A
    # market on one is refunded when its print has not arrived by block time
    # timestamp + window.
    "index_change_in_range_v2": {
        "id": 13,
        "name": "index_change_in_range_v2",
        "is_binary": False,
        "is_outcome": True,
        "description": "YES if min <= percentage change < max, INVALID if the print never arrives",
    },
    "price_above_threshold_v2": {
        "id": 14,
        "name": "price_above_threshold_v2",
        "is_binary": False,
        "is_outcome": True,
        "description": "YES if value > threshold, INVALID if the print never arrives",
    },
    "price_below_threshold_v2": {
        "id": 15,
        "name": "price_below_threshold_v2",
        "is_binary": False,
        "is_outcome": True,
        "description": "YES if value < threshold, INVALID if the print never arrives",
    },
    "value_in_range_v2": {
        "id": 16,
        "name": "value_in_range_v2",
        "is_binary": False,
        "is_outcome": True,
        "description": "YES if min <= value < max, INVALID if the print never arrives",
    },
}

# Valid attestation actions (numeric, binary and outcome)
VALID_ATTESTATION_ACTIONS = list(ACTION_REGISTRY.keys())

# Binary action names
BINARY_ACTION_NAMES = [name for name, info in ACTION_REGISTRY.items() if info["is_binary"]]

# Binary action ids. A set rather than a range: see the registry comment above.
BINARY_ACTION_IDS = frozenset(
    info["id"] for info in ACTION_REGISTRY.values() if info["is_binary"]
)

# Outcome action names and ids (13-16)
OUTCOME_ACTION_NAMES = [name for name, info in ACTION_REGISTRY.items() if info["is_outcome"]]
OUTCOME_ACTION_IDS = frozenset(
    info["id"] for info in ACTION_REGISTRY.values() if info["is_outcome"]
)

# What parse_outcome_result returns as "outcome"
OUTCOME_YES = 1
OUTCOME_NO = 0
OUTCOME_INVALID = -1

# Node bounds on the outcome action args, in seconds. window and time_interval
# are at most OUTCOME_MAX_SPAN_SECONDS (10 years of 365 days), tolerance at
# most OUTCOME_MAX_TOLERANCE_SECONDS (45 days).
OUTCOME_MAX_SPAN_SECONDS = 315360000
OUTCOME_MAX_TOLERANCE_SECONDS = 3888000

# Added to MarketForecast.warnings by get_market_forecast when a bucket of the
# set is an outcome action (ids 13-16). INVALID pays $0.50 per YES and per NO
# share, so a v2 YES price is about P(YES) + 0.5 * P(INVALID).
OUTCOME_REFUND_WARNING = (
    "v2 outcome markets: each YES price includes the $0.50 per share an "
    "INVALID result pays, so these probabilities include that refund value "
    "and are not a distribution over valid outcomes only"
)

# Bridge identifiers come in two flavours that look similar but are NOT
# interchangeable:
#
# 1. Action prefixes — the SDK builds action names as ``<prefix>_<verb>``
#    (e.g. ``eth_truf_wallet_balance``, ``sepolia_transfer``). Methods that
#    fall in this group: get_wallet_balance, withdraw, get_withdrawal_proof,
#    transfer, get_history.
#
# 2. Extension namespaces — the order-book SQL routes on a ``$bridge``
#    literal (e.g. ``if $bridge = 'sepolia_bridge' { sepolia_bridge.lock(...) }``).
#    Methods that fall in this group: create_market and the binary-market
#    helpers.
#
# These two namespaces overlap on ``eth_truf`` / ``eth_usdc`` / ``hoodi_tt2``
# (where the extension name and action prefix coincide) but diverge on
# ``sepolia`` (action prefix) vs ``sepolia_bridge`` (extension), and
# ``ethereum`` vs ``ethereum_bridge``. Validating both against a single union
# list silently accepted nonsense (e.g.
# ``withdraw(bridge_identifier="sepolia_bridge")`` would build
# ``sepolia_bridge_bridge_tokens``, which does not exist).
#
# ``hoodi_tt`` belongs only to the first list. It is a real bridge namespace on
# testnet -- it is where the 2 TRUF market-creation fee is taken from -- but the
# node's validate_bridge never accepts it as a market's collateral bridge:
# testnet allows hoodi_tt2, sepolia_bridge and ethereum_bridge, and mainnet
# allows eth_usdc and eth_truf. Listing it below let a caller past this check
# only to fail inside the binding.

# Action-prefix allowlist — methods that build ``<prefix>_<verb>`` action names.
VALID_BRIDGES = [
    "eth_truf",
    "eth_usdc",
    "hoodi_tt",
    "hoodi_tt2",
    "sepolia",
    "ethereum",
]

# Extension-namespace allowlist — methods that pass the value to on-chain
# routing logic that compares against ``$bridge`` literals.
VALID_BRIDGE_EXTENSIONS = [
    "eth_truf",
    "eth_usdc",
    "hoodi_tt2",
    "sepolia_bridge",
    "ethereum_bridge",
]

# Permissive aliases: accept the "other side" of the same logical bridge
# and normalize before validation/dispatch.
_ACTION_PREFIX_ALIASES = {
    "sepolia_bridge": "sepolia",
    "ethereum_bridge": "ethereum",
}

_EXTENSION_NAMESPACE_ALIASES = {
    "sepolia": "sepolia_bridge",
    "ethereum": "ethereum_bridge",
}


def reflect_consolidated_order_book(
    book: ConsolidatedOrderBook,
) -> ConsolidatedOrderBook:
    """Return the same market in the opposite outcome's frame, with no new read.

    Both outcome views come from one ``get_full_market_depth`` response, so the
    opposite view is an exact reflection rather than new information: prices
    complement to 100, bids and asks swap, and native and inverse volume swap
    with them, because a resting order belongs to the other outcome once the
    frame flips.

    Anything rendering both outcomes wants this rather than a second
    :meth:`TNClient.get_consolidated_order_book` call. It halves the round trips
    and removes the chance of stitching two different moments of the chain into
    one view.

    Args:
        book: A book from :meth:`TNClient.get_consolidated_order_book`.
    """
    json_str = truf_sdk.ReflectConsolidatedBook(json.dumps(book))
    return cast(ConsolidatedOrderBook, json.loads(json_str))


def quote_consolidated_buy_from_book(
    book: ConsolidatedOrderBook, shares: float, limit_price: float | None = None
) -> ConsolidatedBuyQuote:
    """Quote a buy against a book you already hold, with no further chain read.

    A consolidated ladder is not sweepable. ``match_direct`` crosses through
    the order's limit, but ``match_mint`` and ``match_burn`` only fire when the
    two prices sum to exactly 100, so an order at limit P fills every native
    level past P plus exactly ONE inverse level. Summing the ladder overstates
    what a single order can take, and fillable size does not even grow
    monotonically with the limit price: raising it can lose the inverse level
    the fill was counting on.

    The estimate assumes the order reaches the front of the queue at its price.
    Matching is FIFO within a level, so an older order resting at the same
    price takes the counterparty first and the real fill comes up short.

    Args:
        book: A book from :meth:`TNClient.get_consolidated_order_book`. Its
            ``asks`` are what a buy hits.
        shares: The size to quote.
        limit_price: The limit to submit, in cents. Leave it None to have the
            model choose the cheapest limit that fills the most, which is what
            a market order wants. Pass a price when something downstream has
            already settled on one. An order can only carry a whole cent from
            1 through 99, so any other price quotes nothing.

    Returns:
        A ``ConsolidatedBuyQuote``. The model chooses one limit, so the whole
        order rests at one price rather than sweeping several.
    """
    json_str = truf_sdk.QuoteConsolidatedBuyFromBook(
        json.dumps(book), shares, limit_price if limit_price is not None else math.nan
    )
    return cast(ConsolidatedBuyQuote, json.loads(json_str))


def quote_consolidated_sell_from_book(
    book: ConsolidatedOrderBook, shares: float, limit_price: float | None = None
) -> ConsolidatedSellQuote:
    """Quote a sell against a book you already hold, with no further chain read.

    Every share pays the submitted limit. A direct match pays the seller the
    ask price and refunds the buyer the difference, and a burn pays each side
    its own price, so reaching down the ladder drags every share to the bottom
    price rather than paying each level its own.

    Args:
        book: A book from :meth:`TNClient.get_consolidated_order_book`. Its
            ``bids`` are what a sell hits.
        shares: The size to quote.
        limit_price: The limit to submit, in cents. Leave it None to have the
            model choose the highest limit that fills the most. An order can
            only carry a whole cent from 1 through 99, so any other price
            quotes nothing.

    Returns:
        A ``ConsolidatedSellQuote``.
    """
    json_str = truf_sdk.QuoteConsolidatedSellFromBook(
        json.dumps(book), shares, limit_price if limit_price is not None else math.nan
    )
    return cast(ConsolidatedSellQuote, json.loads(json_str))


def _normalize_bridge_for_action(bridge_identifier: str) -> str:
    """Map ``sepolia_bridge`` / ``ethereum_bridge`` to their action-prefix form."""
    return _ACTION_PREFIX_ALIASES.get(bridge_identifier, bridge_identifier)


def _normalize_bridge_for_extension(bridge: str) -> str:
    """Map ``sepolia`` / ``ethereum`` to their kwil-db extension-namespace form."""
    return _EXTENSION_NAMESPACE_ALIASES.get(bridge, bridge)


def is_binary_action(name: str) -> bool:
    """Returns True if the action name corresponds to a binary action"""
    return ACTION_REGISTRY.get(name, {}).get("is_binary", False)


def is_binary_action_id(action_id: int) -> bool:
    """Returns True if the action ID corresponds to a binary action.

    Derived from ACTION_REGISTRY rather than compared against a range. The
    binary ids are 6-9 and 12, with two numeric node actions sitting in the
    gap, so a range test cannot express the set.
    """
    return action_id in BINARY_ACTION_IDS


def is_outcome_action(name: str) -> bool:
    """Returns True if the action name is an outcome action (YES, NO or INVALID)"""
    return ACTION_REGISTRY.get(name, {}).get("is_outcome", False)


def is_outcome_action_id(action_id: int) -> bool:
    """Returns True if the action ID is an outcome action (13-16).

    The outcome actions are not binary: is_binary_action_id is False for them.
    """
    return action_id in OUTCOME_ACTION_IDS


def is_market_refunded(market: Mapping[str, Any]) -> bool:
    """Returns True if a market settled with no winner (INVALID).

    A refunded market paid every YES and NO share $0.50 and refunded every
    open bid at its locked price, with no fee. It reads as ``settled`` True
    with ``winning_outcome`` None. ``winning_outcome`` None alone does not mean
    unsettled.

    Args:
        market: A ``MarketInfo`` or ``MarketSummary``, or any mapping with
            ``settled`` and ``winning_outcome``, such as an indexer market, where
            a missing ``winning_outcome`` reads as None.
    """
    return bool(market.get("settled")) and market.get("winning_outcome") is None


def _outcome_threshold(threshold: str | None) -> str:
    """Refuse a missing threshold (ids 14, 15). The node refuses NULL too."""
    if threshold is None or threshold == "":
        raise ValueError("threshold is required")
    return threshold


def _outcome_bounds(
    min_param: str, max_param: str, min_value: str | None, max_value: str | None
) -> tuple[str, str]:
    """Turn a [min, max) pair (ids 13, 16) into the binding's args.

    The binding reads "" as an open tail, so "" from a caller is refused here:
    nothing below can tell it apart from None. min < max is left to sdk-go,
    which compares them as NUMERIC(36,18) ("2.0" and "2" are equal there, not
    as strings).
    """
    if min_value is None and max_value is None:
        raise ValueError(f"at least one of {min_param} or {max_param} is required")
    if min_value == "" or max_value == "":
        raise ValueError(
            f"{min_param} and {max_param} cannot be empty strings; "
            "use None for an open tail"
        )
    return (
        min_value if min_value is not None else "",
        max_value if max_value is not None else "",
    )


def get_action_id(name: str) -> int:
    """Returns the action ID for a given action name, or 0 if not found"""
    return ACTION_REGISTRY.get(name, {}).get("id", 0)


def get_action_name(action_id: int) -> str:
    """Returns the action name for a given action ID, or empty string if not found"""
    for name, info in ACTION_REGISTRY.items():
        if info["id"] == action_id:
            return name
    return ""


# Cache-related type definitions


class StreamRecord(BaseModel):
    """Represents a single stream record matching client.py response format"""

    # best would make it a int, but now we're not breaking it
    # TODO: make it a int on a major version bump
    EventTime: str  # Unix timestamp (matches Go capitalization)
    Value: float

    def __getitem__(self, item):
        return getattr(self, item)


class CacheMetadata(BaseModel):
    """Cache metadata information"""

    hit: bool  # Whether cache was hit
    cache_height: int | None  # Block height when data was cached


class CacheAwareResponse(BaseModel, Generic[T]):
    """Wrapper for cache-aware responses"""

    data: T  # Original response data (List[StreamRecord], Dict, etc.)
    cache: CacheMetadata | None  # Cache metadata (if available)


# --------------------------------------------------
#   Modular Agent Address (agent wallet) result types
# --------------------------------------------------


class MAANumericArg:
    """A NUMERIC argument for :py:meth:`TNClient.execute_agent_action`.

    ``execute_agent_action`` serializes the inner action's arguments to JSON, and JSON has no decimal
    type. The on-chain route does NOT coerce text to NUMERIC — it reconstructs each argument's native
    type and the engine requires a NUMERIC parameter to receive a NUMERIC value whose precision and
    scale match EXACTLY. So a plain string or int cannot drive a NUMERIC parameter (``maa_withdraw``'s
    ``$amount NUMERIC(78,0)``, ``insert_records``' ``$value NUMERIC(36,18)[]``, …): wrap it in this
    marker, which carries the value plus its precision/scale across the JSON boundary so the binding
    can rebuild a precision/scale-exact decimal.

    Example::

        client.execute_agent_action(
            maa, "maa_withdraw", ["eth_truf", MAANumericArg("110000000000000000000", 78, 0)]
        )
        client.execute_agent_action(
            maa, "insert_records",
            [[provider], [stream_id], [event_time], [MAANumericArg("42.5", 36, 18)]],
        )
    """

    __slots__ = ("value", "precision", "scale")

    def __init__(self, value: "str | int", precision: int, scale: int):
        self.value = str(value)
        self.precision = int(precision)
        self.scale = int(scale)
        if self.precision < 1 or self.precision > 1000:
            raise ValueError(f"precision must be between 1 and 1000, got {self.precision}")
        if self.scale < 0 or self.scale > self.precision:
            raise ValueError(f"scale must be between 0 and precision ({self.precision}), got {self.scale}")

    def _to_maa_json(self) -> dict:
        """The tagged object the maa_exec binding decodes back into a precision/scale-exact decimal."""
        return {
            "__tn_type__": "numeric",
            "value": self.value,
            "precision": self.precision,
            "scale": self.scale,
        }

    def __repr__(self) -> str:
        return f"MAANumericArg({self.value!r}, {self.precision}, {self.scale})"


class MAACreateRuleResult(TypedDict):
    """Result of TNClient.maa_create_rule."""
    tx_hash: str
    rule_id: str  # 0x-hex, derived locally (the handle a funder passes to join_agent_address)


class MAAJoinResult(TypedDict):
    """Result of TNClient.join_agent_address."""
    tx_hash: str
    maa_address: str  # 0x-hex, derived locally (the wallet to fund)


class MAARule(TypedDict):
    """A rule's terms (maa_get_rule)."""
    rule_id: str
    restricted_addr: str
    rules_hash: str
    fee_mode: str
    fee_bps: int
    fee_flat: str
    created_at: int


class MAAAllowedAction(TypedDict):
    """One allow-list entry (maa_get_allowed_actions)."""
    namespace: str
    action: str
    body_hash: Optional[str]  # None when unpinned


class MAAInstance(TypedDict):
    """An agent wallet and its two component keys (maa_get_instance)."""
    maa_address: str
    rule_id: str
    restricted_addr: str
    unrestricted_addr: str
    created_at: int


class MAAEvent(TypedDict):
    """One append-only audit row (maa_get_events)."""
    id: int
    maa_address: Optional[str]
    event_type: str
    actor_role: str
    actor_addr: str
    inner_namespace: Optional[str]
    inner_action: Optional[str]
    amount: Optional[str]
    tx_hash: str
    block_height: int
    block_timestamp: int


class TNClient:
    def __init__(self, url: str, token: str):
        """
        Initialize a new client.

        Args:
            url (str): The RPC endpoint URL of the TRUF.NETWORK node.
            token (str): The user's private key for signing transactions.

        Note:
            This client supports cache-aware operations for query methods
            (get_records, get_index, get_first_record) when use_cache=True
            is provided. Cache functionality improves performance by
            leveraging cached data when available.
        """
        self.client = truf_sdk.NewClient(url, token)

    # --------------------------------------------------
    #               Private Helper Methods
    # --------------------------------------------------

    def _coalesce_str(self, val: str | None, default: str = "") -> str:
        """
        Helper to coalesce an optional string into a non-empty string.
        If val is None, return default; otherwise return val.
        """
        return val if val is not None else default

    def _coalesce_int(self, val: int | None, default: int = -1) -> int:
        """
        Helper to coalesce an optional integer into a sentinel value.

        Args:
            val: The optional integer value
            default: The default value to use if val is None (-1 by default)

        Returns:
            The non-None integer value
        """
        return val if val is not None else default

    def _go_slice_of_maps_to_list_of_dicts(self, go_slice: Any) -> list[dict[str, Any]]:
        """
        Helper to convert a Go slice of maps into a Python list of dicts.

        Args:
            go_slice: The Go slice object returned from the bindings

        Returns:
            A list of Python dictionaries
        """
        result = []
        for record in go_slice:
            result.append(dict(record.items()))
        return result

    def _records_handle_to_list_of_dicts(self, records: Any) -> list[dict[str, Any]]:
        """
        Specialized helper for `call_procedure` that converts the returned records
        object into a list of dicts by reflecting over its fields.
        """
        if records is None:
            return []

        result = []
        record_dict = {}
        for field in dir(records):
            # Skip private/dunder attributes
            if not field.startswith("_") and field not in (
                    "handle",
                    "incref",
                    "decref",
            ):
                try:
                    value = getattr(records, field)
                    record_dict[field] = value
                except AttributeError:
                    continue

        if record_dict:
            result.append(record_dict)
        return result

    def _map_cache_metadata(self, response) -> CacheMetadata:
        """
        Map cache metadata from Go binding response to Python CacheMetadata structure.
        Handles any mapping errors gracefully.
        """
        try:
            # Handle both object attribute access and dict-like access patterns
            if hasattr(response, "CacheHit"):
                cache_hit = response.CacheHit
            else:
                cache_hit = response.get("CacheHit", False)

            if cache_hit:
                # Try to get height from Height field
                height = None
                if hasattr(response, "Height") and hasattr(response.Height, "IsSet") and response.Height.IsSet:
                    height = response.Height.Value
                elif "Height" in response and response["Height"].get("IsSet", False):
                    height = response["Height"]["Value"]

                return CacheMetadata(
                    hit=cache_hit,
                    cache_height=height,
                )
            else:
                return CacheMetadata(hit=False, cache_height=None)
        except (KeyError, TypeError, AttributeError) as e:
            warnings.warn(f"Failed to map cache metadata from Go: {e}", UserWarning)
            return CacheMetadata(hit=False, cache_height=None)

    def _extract_records_data(
            self, response: truf_sdk.DataResponse
    ) -> list[StreamRecord]:
        """Extract and format records data from DataResponse."""
        data = []
        for record in response.Data:
            data.append(
                StreamRecord(EventTime=str(record.Date), Value=float(record.Value))
            )
        return data

    def _extract_single_record_data(
            self, response: truf_sdk.DataResponse
    ) -> StreamRecord | None:
        """Extract and format single record data from SingleRecordResponse."""
        records = list(response.Data)
        if len(records) > 0:
            # warn if it's returning more than one record
            if len(records) > 1:
                warnings.warn(
                    "Returning more than one record, returning the first one. This is a bug, please report it.",
                    UserWarning,
                )
            # return the first record
            record = records[0]
            return StreamRecord(EventTime=str(record.Date), Value=float(record.Value))
        return None

    def _format_records_response(
            self, response: truf_sdk.DataResponse
    ) -> CacheAwareResponse[list[StreamRecord]]:
        """
        Format DataResponse into cache-aware response for list-based methods (get_records, get_index).
        """
        cache_metadata = self._map_cache_metadata(response)
        data = self._extract_records_data(response)

        return CacheAwareResponse(data=data, cache=cache_metadata)

    def _format_single_record_response(
            self, response: truf_sdk.DataResponse
    ) -> CacheAwareResponse[StreamRecord | None]:
        """
        Format SingleRecordResponse into cache-aware response for single record methods (get_first_record).
        """
        cache_metadata = self._map_cache_metadata(response)
        data = self._extract_single_record_data(response)

        return CacheAwareResponse(data=data, cache=cache_metadata)

    def _format_legacy_response[T](self, response: CacheAwareResponse[T]) -> T:
        """
        Format legacy response to match the new cache-aware response format.
        """
        return response.data

    # --------------------------------------------------
    #               Public API Methods
    # --------------------------------------------------

    def deploy_stream(
            self,
            stream_id: str,
            stream_type: str = truf_sdk.StreamTypePrimitive,
            wait: bool = True,
            allow_zeros: bool = False,
    ) -> str:
        """
        Deploy a stream with the given stream ID and stream type.
        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            stream_id: 32-character stream identifier (use generate_stream_id).
            stream_type: STREAM_TYPE_PRIMITIVE or STREAM_TYPE_COMPOSED.
            wait: Block until the deploy transaction is confirmed.
            allow_zeros: Default False (preserves the historical behavior
                of dropping value=0 inserts). Set True for streams where
                zero is a meaningful measurement (e.g., a "ships in transit"
                count that can legitimately be zero). Can be toggled later
                with `set_allow_zeros`.
        """
        deploy_tx_hash = truf_sdk.DeployStream(self.client, stream_id, stream_type, allow_zeros)
        if wait:
            self.wait_for_tx(deploy_tx_hash)
        return deploy_tx_hash

    def set_allow_zeros(
            self,
            stream_id: str,
            value: bool,
            wait: bool = True,
    ) -> str:
        """
        Toggle the per-stream allow_zeros flag for an existing stream.

        Owner-gated. The toggle is forward-only — historical inserts are
        not rewritten. Zeros that were dropped before the flip stay
        dropped; zeros that arrive after the flip persist.

        Returns the transaction hash.
        """
        tx_hash = truf_sdk.SetAllowZeros(self.client, stream_id, value)
        if wait:
            self.wait_for_tx(tx_hash)
        return tx_hash

    def get_allow_zeros(self, stream_id: str) -> bool:
        """
        Returns the current allow_zeros setting for the given stream.

        Returns False if the stream has no explicit metadata row, which
        matches the implicit default applied at insert time.
        """
        return truf_sdk.GetAllowZeros(self.client, stream_id)

    def insert_record(
            self, stream_id: str, record: dict[str, float | int], wait: bool = True
    ) -> str:
        """
        Insert a single record into a stream with the given stream ID.
        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Record is expected to have:
          - "date": int (UNIX timestamp)
          - "value": float or int

        Note:
            For inserting multiple records rapidly, use `batch_insert_records`
            instead to avoid potential nonce errors.
        """
        go_input = truf_sdk.NewInsertRecordInput(
            self.client, stream_id, record["date"], record["value"]
        )
        insert_tx_hash = truf_sdk.InsertRecord(self.client, go_input)

        if wait:
            truf_sdk.WaitForTx(self.client, insert_tx_hash)

        return insert_tx_hash

    def insert_records(
            self,
            stream_id: str,
            records: list[dict[str, float | int]],
            wait: bool = True,
    ) -> str:
        """
        Insert records into a stream with the given stream ID.
        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Each record is expected to have:
          - "date": int (UNIX timestamp)
          - "value": float or int

        Note:
            For inserting multiple records rapidly, use `batch_insert_records`
            instead to avoid potential nonce errors.
        """

        input_list = []
        for _, record in enumerate(records):
            # Create InsertRecordInput struct
            go_input = truf_sdk.NewInsertRecordInput(
                self.client, stream_id, record["date"], record["value"]
            )
            input_list.append(go_input)

        go_input_list = truf_sdk.Slice_s1_types_InsertRecordInput(input_list)
        insert_tx_hash = truf_sdk.InsertRecords(self.client, go_input_list)

        if wait:
            truf_sdk.WaitForTx(self.client, insert_tx_hash)

        return insert_tx_hash

    def batch_insert_records(
            self, batches: list[RecordBatch], wait: bool = True
    ) -> str:
        """
        Insert multiple batches of records into different streams in a single transaction.
        This is the most efficient way to insert large amounts of data.

        Each batch should be a dictionary conforming to the RecordBatch TypedDict:
            - stream_id: str
            - inputs: List[Record] where each record has:
                - date: int (UNIX timestamp)
                - value: float or int

        Parameters:
            - batches : A list of batch objects.
            - wait : Whether to wait for the transaction to be confirmed.

        Returns:
            A single transaction hash for all inserted records.

        Raises:
            ValueError: If the total batch size is too large for the network to process.
        """
        all_inputs = []

        # Collect all records from all batches into a single list
        for batch in batches:
            stream_id = batch["stream_id"]
            inputs = batch["inputs"]

            for record in inputs:
                # Create InsertRecordInput struct for each record
                go_input = truf_sdk.NewInsertRecordInput(
                    self.client, stream_id, record["date"], record["value"]
                )
                all_inputs.append(go_input)

        # Convert to Go slice and make a single call to InsertRecords
        go_input_list = truf_sdk.Slice_s1_types_InsertRecordInput(all_inputs)

        try:
            insert_tx_hash = truf_sdk.InsertRecords(self.client, go_input_list)
        except Exception as e:
            error_str = str(e)
            if "failed to estimate price" in error_str:
                raise ValueError(
                    "Request too large: The batch size exceeds the maximum allowed size"
                ) from e
            raise e

        if wait:
            truf_sdk.WaitForTx(self.client, insert_tx_hash)

        return insert_tx_hash

    @overload
    def get_records(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
            *,
            use_cache: bool,
    ) -> CacheAwareResponse[list[StreamRecord]]: ...

    @overload
    def get_records(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
    ) -> list[StreamRecord]: ...

    def get_records(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
            *,
            use_cache: bool | None = _UNSET,
    ) -> list[StreamRecord] | CacheAwareResponse[list[StreamRecord]]:
        """
        Get records from a stream with the given stream ID (cache-aware signature).
        Returns a list of records or CacheAwareResponse based on use_cache flag.

        Parameters:
            - stream_id : str
            - use_cache : bool
            - data_provider : Optional[str] (hex string). Defaults to the
              signer's own address (get_current_account()), so pass it to
              read a stream someone else deployed
            - date_from : Optional[int] (UNIX)
            - date_to : Optional[int] (UNIX)
            - frozen_at : Optional[int] (UNIX)
            - base_date : Optional[int] (UNIX)
            - prefix : Optional[str]

        Returns:
            A list of dictionaries or CacheAwareResponse, depending on use_cache flag.
            Note: Keys from the Go layer are capitalized (e.g., `EventTime`, `Value`).
        """
        data_provider = self._coalesce_str(data_provider)
        date_from = self._coalesce_int(date_from)
        date_to = self._coalesce_int(date_to)
        frozen_at = self._coalesce_int(frozen_at)
        base_date = self._coalesce_int(base_date)
        prefix = self._coalesce_str(prefix)

        input = truf_sdk.NewGetRecordInput(
            self.client,
            stream_id,
            data_provider,
            date_from,
            date_to,
            frozen_at,
            base_date,
            prefix,
            use_cache,
        )
        go_response = truf_sdk.GetRecords(self.client, input)
        response = self._format_records_response(go_response)

        if use_cache is _UNSET:
            warnings.warn(
                "get_records: Omitting 'use_cache' is deprecated (legacy response) and will be removed in the next major version. "
                "Pass use_cache=False or use_cache=True to receive the new response formats.",
                DeprecationWarning,
                stacklevel=2,
            )
            return response.data
        else:
            return response

    def get_type(self, stream_id: str, data_provider: str | None = None) -> str:
        """
        Get the type of a stream with the given stream ID.
        Returns the type of the stream.

        data_provider defaults to the signer's own address
        (get_current_account()), so pass it to read a stream someone else
        deployed.
        """
        data_provider = self._coalesce_str(data_provider)
        return truf_sdk.GetType(self.client, stream_id, data_provider)

    def wait_for_tx(self, tx_hash: str) -> None:
        """
        Wait for a transaction to be confirmed given its hash.

        Raises:
            Exception: If the transaction fails to execute on-chain (e.g., due to
                       a permission error, invalid input, or other logic error).
        """
        truf_sdk.WaitForTx(self.client, tx_hash)

    def get_current_account(self) -> str:
        """
        Get the current account address associated with this client.

        Returns:
            str: The hex-encoded address of the current account
        """
        return truf_sdk.GetCurrentAccount(self.client)

    def destroy_stream(self, stream_id: str, wait: bool = True) -> str:
        """
        Destroy a stream with the given stream ID.
        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.
        """
        destroy_tx_hash = truf_sdk.DestroyStream(self.client, stream_id)
        if wait:
            truf_sdk.WaitForTx(self.client, destroy_tx_hash)
        return destroy_tx_hash

    @overload
    def get_first_record(
            self,
            stream_id: str,
            data_provider: str | None = None,
            after_date: int | None = None,
            frozen_at: int | None = None,
            *,
            use_cache: bool,
    ) -> CacheAwareResponse[StreamRecord | None]: ...

    @overload
    def get_first_record(
            self,
            stream_id: str,
            data_provider: str | None = None,
            after_date: int | None = None,
            frozen_at: int | None = None,
    ) -> StreamRecord | None: ...

    def get_first_record(
            self,
            stream_id: str,
            data_provider: str | None = None,
            after_date: int | None = None,
            frozen_at: int | None = None,
            *,
            use_cache: bool | None = _UNSET,
    ) -> StreamRecord | None | CacheAwareResponse[StreamRecord | None]:
        """Get the first record of a stream after a given date.

        data_provider defaults to the signer's own address
        (get_current_account()), so pass it to read a stream someone else
        deployed.
        """
        data_provider = self._coalesce_str(data_provider)
        after_date = self._coalesce_int(after_date)
        frozen_at = self._coalesce_int(frozen_at)

        input = truf_sdk.NewGetFirstRecordInput(
            self.client, stream_id, data_provider, after_date, frozen_at, use_cache
        )
        go_response = truf_sdk.GetFirstRecord(self.client, input)
        response = self._format_single_record_response(go_response)

        if use_cache is _UNSET:
            warnings.warn(
                "get_first_record: Omitting 'use_cache' is deprecated (legacy response) and will be removed in the next major version. "
                "Pass use_cache=False or use_cache=True to receive the new response formats.",
                DeprecationWarning,
                stacklevel=2,
            )
            return response.data
        else:
            return response

    @overload
    def get_index(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
            *,
            use_cache: bool,
    ) -> CacheAwareResponse[list[StreamRecord]]: ...

    @overload
    def get_index(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
    ) -> list[StreamRecord]: ...

    def get_index(
            self,
            stream_id: str,
            data_provider: str | None = None,
            date_from: int | None = None,
            date_to: int | None = None,
            frozen_at: int | None = None,
            base_date: int | None = None,
            prefix: str | None = None,
            *,
            use_cache: bool | None = _UNSET,
    ) -> list[StreamRecord] | CacheAwareResponse[list[StreamRecord]]:
        """Get index from a stream with the given stream ID.

        data_provider defaults to the signer's own address
        (get_current_account()), so pass it to read a stream someone else
        deployed.
        """
        data_provider = self._coalesce_str(data_provider)
        date_from = self._coalesce_int(date_from)
        date_to = self._coalesce_int(date_to)
        frozen_at = self._coalesce_int(frozen_at)
        base_date = self._coalesce_int(base_date)
        prefix = self._coalesce_str(prefix)

        input = truf_sdk.NewGetRecordInput(
            self.client,
            stream_id,
            data_provider,
            date_from,
            date_to,
            frozen_at,
            base_date,
            prefix,
            use_cache,
        )
        go_response = truf_sdk.GetIndex(self.client, input)
        response = self._format_records_response(go_response)

        if use_cache is _UNSET:
            warnings.warn(
                "get_index: Omitting 'use_cache' is deprecated (legacy response) and will be removed in the next major version. "
                "Pass use_cache=False or use_cache=True to receive the new response formats.",
                DeprecationWarning,
                stacklevel=2,
            )
            return response.data
        else:
            return response

    def list_streams(
            self,
            limit: int | None = None,
            offset: int | None = None,
            data_provider: str | None = None,
            order_by: str | None = None,
            block_height: int | None = 0,
    ) -> list[dict[str, Any]]:
        """
        List all streams associated with client account
        """
        limit = self._coalesce_int(limit)
        offset = self._coalesce_int(offset)
        data_provider = self._coalesce_str(data_provider)
        order_by = self._coalesce_str(order_by)

        input = truf_sdk.NewListStreamsInput(
            limit, offset, data_provider, order_by, block_height
        )
        go_slice_of_maps = truf_sdk.ListStreams(self.client, input)

        return self._go_slice_of_maps_to_list_of_dicts(go_slice_of_maps)

    def set_taxonomy(
            self,
            stream_id: str,
            taxonomies: list[TaxonomyDefinition],
            start_date: int | None = None,
            wait: bool = True,
    ) -> str:
        """
        Set Taxonomy will define taxonomy of a composed stream.
        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            - stream_id: The composed stream to define.
            - taxonomies: A list of TaxonomyDefinition objects.
            - start_date: Optional UNIX timestamp for when the taxonomy becomes effective.
            - group_sequence: Optional integer for ordering taxonomies.
            - wait: If True, waits for the transaction to be confirmed.
        """
        start_date = self._coalesce_int(start_date)

        taxonomy_items = []
        for taxonomy in taxonomies:
            data_provider = self._coalesce_str(taxonomy.stream.get("data_provider"))
            taxonomy_item = truf_sdk.NewTaxonomyItemInput(
                self.client,
                data_provider,
                taxonomy.stream["stream_id"],
                taxonomy.weight,
            )
            taxonomy_items.append(taxonomy_item)

        taxonomy_items_go = truf_sdk.Slice_s1_types_TaxonomyItem(taxonomy_items)
        input = truf_sdk.NewTaxonomyInput(
            self.client, stream_id, taxonomy_items_go, start_date, 0
        )
        tx_hash = truf_sdk.SetTaxonomy(self.client, input)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def describe_taxonomy(
            self, stream_id: str, latest_version: bool = True
    ) -> TaxonomyDetails | None:
        """
        Get taxonomy structure of a composed stream

        If latest_version is true, then it will return only the latest version of the taxonomy

        Parameters:
            - stream_id : str
            - latest_version : bool
        """
        result = truf_sdk.DescribeTaxonomy(self.client, stream_id, latest_version)
        taxonomy_data = dict(result.items())

        if not taxonomy_data:
            return None

        child_streams_json = taxonomy_data.get("child_streams")
        raw_taxonomy_list = json.loads(child_streams_json) if child_streams_json else []

        processed_taxonomies = []
        for item in raw_taxonomy_list:
            processed_taxonomies.append(
                TaxonomyDefinition(
                    stream={
                        "stream_id": item.get("stream_id"),
                        "data_provider": item.get("data_provider"),
                    },
                    weight=float(item["weight"]),
                )
            )

        return TaxonomyDetails(
            stream_id=taxonomy_data.get("stream_id") or "",
            child_streams=processed_taxonomies,
            created_at=int(taxonomy_data.get("created_at", 0)),
        )

    def allow_compose_stream(self, stream_id: str, wait: bool = True) -> str:
        """
        Allows streams to use this stream as child, if composing is private.

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.
        """
        tx_hash = truf_sdk.AllowComposeStream(self.client, stream_id)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def disable_compose_stream(self, stream_id: str, wait: bool = True) -> str:
        """
        Disable streams from using this stream as child.

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.
        """
        tx_hash = truf_sdk.DisableComposeStream(self.client, stream_id)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def allow_read_wallet(self, stream_id: str, wallet: str, wait: bool = True) -> str:
        """
        Allows a wallet to read the stream, if reading is private

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            - stream_id : str
            - wallet : str (Ethereum Address)
        """

        input = truf_sdk.NewReadWalletInput(self.client, stream_id, wallet)
        tx_hash = truf_sdk.AllowReadWallet(self.client, input)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def disable_read_wallet(
            self, stream_id: str, wallet: str, wait: bool = True
    ) -> str:
        """
        Disables a wallet from reading the stream

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            - stream_id : str
            - wallet : str (Ethereum Address)
        """

        input = truf_sdk.NewReadWalletInput(self.client, stream_id, wallet)
        tx_hash = truf_sdk.DisableReadWallet(self.client, input)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def set_read_visibility(
            self, stream_id: str, visibilityVal: str, wait: bool = True
    ) -> str:
        """
        Sets the read visibility of the stream -- Private or Public

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            - stream_id : str
            - visibility : str ("public" or "private")
        """
        visibility = 0
        if visibilityVal == "private":
            visibility = 1

        input = truf_sdk.NewVisibilityInput(self.client, stream_id, visibility)
        tx_hash = truf_sdk.SetReadVisibility(self.client, input)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def get_read_visibility(self, stream_id: str) -> str:
        """
        Gets the read visibility of the stream -- Private or Public
        """

        visibility = truf_sdk.GetReadVisibility(self.client, stream_id)

        return "public" if visibility == truf_sdk.VisibilityPublic else "private"

    def set_compose_visibility(
            self, stream_id: str, visibilityVal: int | str, wait: bool = True
    ) -> str:
        """
        Sets the compose visibility of the stream -- Private or Public

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash.

        Parameters:
            - stream_id : str
            - visibility : str ("public" or "private")
        """

        visibility = 0
        if visibilityVal == "private":
            visibility = 1

        input = truf_sdk.NewVisibilityInput(self.client, stream_id, visibility)
        tx_hash = truf_sdk.SetComposeVisibility(self.client, input)

        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)

        return tx_hash

    def get_compose_visibility(self, stream_id: str) -> str:
        """
        Gets the compose visibility of the stream -- Private or Public
        """

        visibility = truf_sdk.GetComposeVisibility(self.client, stream_id)

        return "public" if visibility == truf_sdk.VisibilityPublic else "private"

    def get_allowed_read_wallets(self, stream_id: str) -> list[str]:
        """
        Gets the wallets allowed to read the stream, if read stream is private
        """

        wallets = truf_sdk.GetAllowedReadWallets(self.client, stream_id)
        return list(wallets)

    def get_allowed_compose_streams(self, stream_id: str) -> list[str]:
        """
        Gets the streams allowed to compose this stream, if compose stream is private
        """

        streams = truf_sdk.GetAllowedComposeStreams(self.client, stream_id)
        return list(streams)

    def batch_deploy_streams(
            self,
            definitions: list[StreamDefinitionInput],
            wait: bool = True,
    ) -> str:
        """
        Deploy multiple streams (primitive and composed).
        Each definition should be a dictionary containing:
            - stream_id: str
            - stream_type: str ("primitive" or "composed")

        If wait is True, it will wait for the transaction to be confirmed.
        Returns the transaction hash of the batch operation.
        """
        # Build a list of Go StreamDefinition objects.
        # allow_zeros defaults to False (today's drop-zeros behavior).
        # The TypedDict declares allow_zeros: bool, but TypedDicts are not
        # enforced at runtime — Python's bool("false") returns True, so a
        # plain bool() coercion would silently invert the user's intent.
        # Reject non-bool values up front to surface the bug instead.
        go_definitions = []
        for idx, def_input in enumerate(definitions):
            allow_zeros = def_input.get("allow_zeros", False)
            if not isinstance(allow_zeros, bool):
                raise TypeError(
                    f"definitions[{idx}].allow_zeros must be bool, "
                    f"got {type(allow_zeros).__name__}={allow_zeros!r}"
                )
            go_def = truf_sdk.NewStreamDefinitionForBinding(
                def_input["stream_id"],
                def_input["stream_type"],
                allow_zeros,
            )
            go_definitions.append(go_def)

        # Convert to Go slice type
        final_go_definitions = truf_sdk.Slice_s1_types_StreamDefinition(go_definitions)

        tx_hash = truf_sdk.BatchDeployStreams(self.client, final_go_definitions)
        if wait:
            truf_sdk.WaitForTx(self.client, tx_hash)
        return tx_hash

    def batch_stream_exists(
            self,
            locators: list[StreamLocatorInput],
    ) -> list[StreamExistsResult]:
        """
        Check for the existence of multiple streams.
        Each locator should be a dictionary containing:
            - stream_id: str
            - data_provider: str (hex string)

        Returns a list of results, each indicating if a stream exists.
        """
        py_list_of_go_locators = []
        for loc_input in locators:
            go_loc_handle = truf_sdk.NewStreamLocatorForBinding(
                loc_input["stream_id"], loc_input["data_provider"]
            )
            py_list_of_go_locators.append(go_loc_handle)

        final_go_locators = truf_sdk.Slice_s1_types_StreamLocator(
            py_list_of_go_locators
        )

        go_results = truf_sdk.BatchStreamExists(self.client, final_go_locators)

        results = []
        for go_map in go_results:
            item = dict(go_map.items())  # Convert Go map to Python dict
            results.append(
                {
                    "stream_id": item["stream_id"],
                    "data_provider": item["data_provider"],
                    "exists": item["exists"].lower()
                              == "true",  # Convert string "true"/"false" to bool
                }
            )
        return results

    def batch_filter_streams_by_existence(
            self,
            locators: list[StreamLocatorInput],
            return_existing: bool,
    ) -> list[
        StreamLocatorInput
    ]:  # Returns List[StreamLocatorInput] as they are just locators
        """
        Filters a list of streams based on their existence in the database.
        Each locator should be a dictionary containing:
            - stream_id: str
            - data_provider: str (hex string)

        Parameters:
            - locators: List of stream locators to filter.
            - return_existing: bool - If True, returns streams that exist. If False, returns streams that do not exist.

        Returns a list of stream locators that match the filter criteria.
        """
        py_list_of_go_locators = []
        for loc_input in locators:
            go_loc_handle = truf_sdk.NewStreamLocatorForBinding(
                loc_input["stream_id"], loc_input["data_provider"]
            )
            py_list_of_go_locators.append(go_loc_handle)

        final_go_locators = truf_sdk.Slice_s1_types_StreamLocator(
            py_list_of_go_locators
        )

        go_results = truf_sdk.BatchFilterStreamsByExistence(
            self.client, final_go_locators, return_existing
        )

        results = []
        for go_map in go_results:
            item = dict(go_map.items())  # Convert Go map to Python dict
            results.append(
                {
                    "stream_id": item["stream_id"],
                    "data_provider": item["data_provider"],
                }
            )
        return results

    def call_procedure(self, procedure: str, args: list[str | None]) -> dict[str, Any]:
        """Call a **read-only** stored procedure on the gateway.

        Parameters
        ----------
        procedure : str
            Name of the stored procedure to invoke.
        args : List[Any]
            Positional arguments expected by the procedure. Use ``None`` for SQL
            NULL / optional parameters you want to skip.

        Returns
        -------
        Dict[str, Any]
            A mapping with two keys:
                • ``column_names`` – list of column names returned
                • ``values`` – 2-D list with the result rows
        """
        # Convert Python list to Go slice wrapper
        str_args = ["" if a is None else str(a) for a in args]
        go_slice = go.Slice_string(str_args)
        result_json = truf_sdk.CallProcedureStrings(self.client, procedure, go_slice)
        return json.loads(result_json)

    # --------------------------------------------------
    #               Role Management Methods
    # --------------------------------------------------

    def grant_role(
            self,
            owner: str,
            role_name: str,
            wallets: list[str],
            wait: bool = True,
    ) -> str:
        """
        Grants a role to a list of wallets.

        Permissions:
        - Only the role owner or members of the designated manager role can execute this.

        Parameters:
            - owner: The owner of the role (e.g., 'system' or an Ethereum address).
            - role_name: The name of the role.
            - wallets: A list of wallet addresses to grant the role to.
            - wait: If True, waits for the transaction to be confirmed.

        Returns:
            The transaction hash.
        """
        go_wallets = go.Slice_string(wallets)
        tx_hash = truf_sdk.GrantRole(self.client, owner, role_name, go_wallets)

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def revoke_role(
            self,
            owner: str,
            role_name: str,
            wallets: list[str],
            wait: bool = True,
    ) -> str:
        """
        Revokes a role from a list of wallets.

        Permissions:
        - Only the role owner or members of the designated manager role can execute this.

        Parameters:
            - owner: The owner of the role.
            - role_name: The name of the role.
            - wallets: A list of wallet addresses to revoke the role from.
            - wait: If True, waits for the transaction to be confirmed.

        Returns:
            The transaction hash.
        """
        go_wallets = go.Slice_string(wallets)
        tx_hash = truf_sdk.RevokeRole(self.client, owner, role_name, go_wallets)

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def are_members_of(
            self,
            owner: str,
            role_name: str,
            wallets: list[str],
    ) -> list[RoleMembershipStatus]:
        """
        Checks if a list of wallets are members of a specific role.

        This is a public view action and requires no special permissions.

        Parameters:
            - owner: The owner of the role.
            - role_name: The name of the role.
            - wallets: A list of wallet addresses to check.

        Returns:
            A list of objects, each representing the membership status of a wallet.
        """
        go_wallets = go.Slice_string(wallets)
        go_results = truf_sdk.AreMembersOf(self.client, owner, role_name, go_wallets)

        results: list[RoleMembershipStatus] = []
        for go_map in go_results:
            item = dict(go_map.items())
            # The keys from Go are capitalized struct fields: `Wallet`, `IsMember`.
            # We map them to snake_case Python dict keys and correct types.
            wallet_address = item.get("Wallet", "")
            is_member_str = str(item.get("IsMember", "false")).lower()

            results.append(
                {
                    "wallet": wallet_address,
                    "is_member": is_member_str == "true",
                }
            )
        return results

    def list_role_members(
            self,
            owner: str,
            role_name: str,
            limit: int | None = None,
            offset: int | None = None,
    ) -> list[RoleMember]:
        """
        Lists the members of a role with optional pagination.

        Parameters:
            - owner: The owner namespace of the role (e.g., 'system').
            - role_name: The role to list members for.
            - limit: Maximum number of results to return. Defaults to SDK / DB default if None.
            - offset: Number of records to skip. Defaults to 0 if None.

        Returns:
            A list of RoleMember dictionaries.
        """
        # Coalesce optional ints into sentinel values expected by the Go layer.
        limit_val = self._coalesce_int(limit, 0) if limit is not None else 0
        offset_val = self._coalesce_int(offset, 0)

        go_results = truf_sdk.ListRoleMembers(
            self.client,
            owner,
            role_name,
            limit_val,
            offset_val,
        )

        members: list[RoleMember] = []
        for go_map in go_results:
            item = dict(go_map.items())
            wallet = item.get("Wallet", "")
            granted_at_str = item.get("GrantedAt", "0")
            granted_by = item.get("GrantedBy", "")

            try:
                granted_at = int(granted_at_str)
            except ValueError:
                granted_at = 0

            members.append(
                {
                    "wallet": wallet,
                    "granted_at": granted_at,
                    "granted_by": granted_by,
                }
            )

        return members

    # ==========================================
    #          ATTESTATION METHODS
    # ==========================================

    def request_attestation(
            self,
            data_provider: str,
            stream_id: str,
            action_name: str,
            args: list[Any],
            encrypt_sig: bool = False,
            max_fee: str = "100000000000000000000",
            wait: bool = True,
    ) -> str:
        """
        Request a signed attestation for query results.

        Args:
            data_provider: 0x-prefixed hex address (42 characters)
            stream_id: Stream ID (32 characters)
            action_name: Action to attest. Use a single-row read such as
                "get_last_record" or "get_first_record"; the node refuses the
                multi-row actions get_record, get_index and
                get_index_change for attestation.
            args: Action arguments
            encrypt_sig: Whether to encrypt signature (must be False in MVP)
            max_fee: Maximum fee willing to pay as string (NUMERIC(78,0), e.g., "100000000000000000000" for 100 TRUF)
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction ID (request_tx_id)

        Example:
            >>> data_provider = "0x4710a8d8f0d845da110086812a32de6d90d7ff5c"
            >>> stream_id = "stai0000000000000000000000000000"
            >>> tx_id = client.request_attestation(
            ...     data_provider=data_provider,
            ...     stream_id=stream_id,
            ...     action_name="get_last_record",
            ...     args=[data_provider, stream_id, None, None, False],
            ...     max_fee="100000000000000000000",
            ... )
        """
        # Validate inputs
        if len(data_provider) != 42:
            raise ValueError(
                f"data_provider must be 42 characters (0x + 40 hex), got {len(data_provider)}"
            )

        if not data_provider.startswith("0x"):
            raise ValueError("data_provider must start with '0x'")

        if len(stream_id) != 32:
            raise ValueError(f"stream_id must be 32 characters, got {len(stream_id)}")

        if not action_name:
            raise ValueError("action_name cannot be empty")

        if encrypt_sig:
            raise ValueError(
                "Signature encryption is not supported in MVP (encrypt_sig must be False)"
            )

        # Validate max_fee is a valid non-negative numeric string
        if max_fee:
            if not max_fee.isdigit():
                raise ValueError(f"max_fee must be a numeric string, got: {max_fee}")
            if int(max_fee) < 0:
                raise ValueError(f"max_fee must be non-negative, got {max_fee}")

        # Convert args to JSON string for passing to Go layer
        args_json = json.dumps(args)

        # Request attestation
        request_tx_id = truf_sdk.RequestAttestation(
            self.client,
            data_provider,
            stream_id,
            action_name,
            args_json,
            encrypt_sig,
            max_fee,
        )

        if wait:
            truf_sdk.WaitForTx(self.client, request_tx_id)

        return request_tx_id

    def get_signed_attestation(self, request_tx_id: str) -> bytes:
        """
        Retrieve the signed attestation payload.

        Args:
            request_tx_id: Transaction ID from request_attestation

        Returns:
            Signed attestation payload (bytes)

        Note:
            This may return an empty or incomplete payload if the attestation
            has not been signed by the validator yet. Poll this endpoint
            until you receive a non-empty payload.

        Example:
            >>> payload = client.get_signed_attestation(request_tx_id)
            >>> print(f"Payload size: {len(payload)} bytes")
        """
        if not request_tx_id:
            raise ValueError("request_tx_id cannot be empty")

        go_payload = truf_sdk.GetSignedAttestation(self.client, request_tx_id)

        # Convert Go bytes to Python bytes
        if hasattr(go_payload, "__iter__"):
            return bytes(go_payload)

        return go_payload

    def list_attestations(
            self,
            requester: bytes | None = None,
            limit: int | None = None,
            offset: int | None = None,
            order_by: str | None = None,
    ) -> list[AttestationMetadata]:
        """
        List attestation metadata with optional filtering.

        Args:
            requester: Optional filter by requester address (20 bytes)
            limit: Maximum results to return (default/max: 5000)
            offset: Pagination offset (default: 0)
            order_by: Sort order, one of:
                - "created_height asc"
                - "created_height desc" (default)
                - "signed_height asc"
                - "signed_height desc"
                The node sorts by created_height only. For the signed_height
                values it returns the default order.

        Returns:
            List of attestation metadata

        Example:
            >>> # Get my recent attestations
            >>> my_address = bytes.fromhex(client.get_current_account()[2:])
            >>> attestations = client.list_attestations(
            ...     requester=my_address,
            ...     limit=10,
            ...     order_by="created_height desc",
            ... )
            >>> for att in attestations:
            ...     print(f"TX: {att['request_tx_id']}, Height: {att['created_height']}")
        """
        # Validate inputs
        if requester is not None and len(requester) > 20:
            raise ValueError(f"requester must be at most 20 bytes, got {len(requester)}")

        if limit is not None and (limit <= 0 or limit > 5000):
            raise ValueError(f"limit must be between 1 and 5000, got {limit}")

        if offset is not None and offset < 0:
            raise ValueError(f"offset must be non-negative, got {offset}")

        # Validate order_by
        valid_order_by = [
            "created_height asc",
            "created_height desc",
            "signed_height asc",
            "signed_height desc",
        ]
        if order_by is not None and order_by.lower() not in valid_order_by:
            raise ValueError(f"order_by must be one of: {', '.join(valid_order_by)}")

        # Normalize order_by to lowercase for consistent Go API calls
        if order_by is not None:
            order_by = order_by.lower()

        # Convert None to sentinel values
        requester_bytes = go.Slice_byte(list(requester)) if requester else go.Slice_byte([])
        limit_val = self._coalesce_int(limit, -1)
        offset_val = self._coalesce_int(offset, -1)
        order_by_val = self._coalesce_str(order_by)

        # Call Go function
        go_results = truf_sdk.ListAttestations(
            self.client,
            requester_bytes,
            limit_val,
            offset_val,
            order_by_val,
        )

        # Convert to Python dicts
        results: list[AttestationMetadata] = []
        for go_map in go_results:
            item = dict(go_map.items())

            # Parse signed_height (handle null)
            signed_height_str = item.get("SignedHeight", "")
            signed_height: int | None = None
            if signed_height_str and signed_height_str != "null" and signed_height_str != "":
                try:
                    signed_height = int(signed_height_str)
                except ValueError:
                    pass

            # Parse with error handling for malformed data
            try:
                attestation_hash = (
                    bytes.fromhex(item.get("AttestationHash", ""))
                    if item.get("AttestationHash")
                    else b""
                )
                requester = (
                    bytes.fromhex(item.get("Requester", ""))
                    if item.get("Requester")
                    else b""
                )
                created_height = int(item.get("CreatedHeight") or "0")
            except (ValueError, TypeError) as e:
                raise ValueError(
                    f"Failed to parse attestation metadata: {e}. "
                    f"AttestationHash: {item.get('AttestationHash')}, "
                    f"Requester: {item.get('Requester')}, "
                    f"CreatedHeight: {item.get('CreatedHeight')}"
                ) from e

            results.append(
                {
                    "request_tx_id": item.get("RequestTxID", ""),
                    "attestation_hash": attestation_hash,
                    "requester": requester,
                    "created_height": created_height,
                    "signed_height": signed_height,
                    "encrypt_sig": item.get("EncryptSig", "false").lower() == "true",
                }
            )

        return results

    def parse_attestation_payload(self, payload: bytes) -> ParsedAttestationPayload:
        """
        Parse a canonical attestation payload (without signature).

        Args:
            payload: The canonical attestation payload bytes (signature already removed)

        Returns:
            ParsedAttestationPayload: Parsed payload with all fields decoded

        Raises:
            ValueError: If payload is malformed or cannot be parsed
            Exception: If Go binding call fails

        Example:
            ```python
            # Get signed attestation
            signed = client.get_signed_attestation(tx_id)

            # Option 1 (Recommended): Verify signature first
            verification = client.verify_attestation_signature(signed)
            parsed = client.parse_attestation_payload(verification['canonical_payload'])

            # Option 2: If signature already verified elsewhere, extract manually
            # canonical_payload = signed[:-65]
            # parsed = client.parse_attestation_payload(canonical_payload)

            print(f"Data Provider: {parsed.data_provider}")
            print(f"Stream ID: {parsed.stream_id}")
            print(f"Block Height: {parsed.block_height}")
            print(f"Results: {len(parsed.result)} rows")

            for i, row in enumerate(parsed.result):
                print(f"  Row {i+1}: {row['values']}")
            ```
        """
        if not isinstance(payload, bytes):
            raise ValueError(f"Payload must be bytes, got {type(payload).__name__}")

        if len(payload) == 0:
            raise ValueError("Payload cannot be empty")

        # Convert Python bytes to Go byte slice
        payload_go = go.Slice_byte(list(payload))

        # Call Go binding
        try:
            json_str = truf_sdk.ParseAttestationPayload(payload_go)
        except Exception as e:
            raise Exception(f"Failed to parse attestation payload: {e}") from e

        # Parse JSON response
        parsed_dict = json.loads(json_str)

        # Convert field names from Go (camelCase) to Python (snake_case)
        python_dict = {
            "version": parsed_dict.get("version", 0),
            "algorithm": parsed_dict.get("algorithm", 0),
            "block_height": parsed_dict.get("blockHeight", 0),
            "data_provider": parsed_dict.get("dataProvider", ""),
            "stream_id": parsed_dict.get("streamId", ""),
            "action_id": parsed_dict.get("actionId", 0),
            "arguments": parsed_dict.get("arguments", []),
            "result": parsed_dict.get("result", []),
        }

        # Convert to Pydantic model
        return ParsedAttestationPayload(**python_dict)

    def verify_attestation_signature(
            self, full_payload: bytes
    ) -> AttestationSignatureVerification:
        """
        Verify an attestation signature and extract validator address.

        This method:
        1. Validates the payload has minimum length (66 bytes)
        2. Extracts the canonical payload and signature (last 65 bytes)
        3. Recovers the validator's public key from the signature
        4. Derives the Ethereum address from the public key

        Args:
            full_payload: The complete attestation payload including signature

        Returns:
            AttestationSignatureVerification: Contains validator address, canonical payload, and signature

        Raises:
            ValueError: If payload is too short or malformed
            Exception: If signature verification fails

        Example:
            ```python
            # Get signed attestation
            signed = client.get_signed_attestation(tx_id)

            # Verify signature and get validator address
            verification = client.verify_attestation_signature(signed)

            print(f"Validator Address: {verification['validator_address']}")
            print("This address should be used in your smart contract's verify() function")

            # Now parse the canonical payload
            parsed = client.parse_attestation_payload(verification['canonical_payload'])
            ```
        """
        if not isinstance(full_payload, bytes):
            raise ValueError(
                f"Payload must be bytes, got {type(full_payload).__name__}"
            )

        if len(full_payload) < 66:
            raise ValueError(
                f"Payload too short: {len(full_payload)} bytes, expected at least 66 "
                "(minimum 1 byte data + 65 bytes signature)"
            )

        # Convert Python bytes to Go byte slice
        payload_go = go.Slice_byte(list(full_payload))

        # Call Go binding to verify and extract validator address
        try:
            validator_address = truf_sdk.VerifyAttestationSignature(payload_go)
        except Exception as e:
            raise Exception(f"Failed to verify attestation signature: {e}") from e

        # Extract canonical payload and signature for return
        canonical_payload = full_payload[:-65]
        signature = full_payload[-65:]

        return {
            "validator_address": validator_address,
            "canonical_payload": canonical_payload,
            "signature": signature,
        }

    # ==========================================
    #     TRANSACTION LEDGER METHODS
    # ==========================================

    def get_transaction_event(self, tx_id: str) -> TransactionEvent:
        """
        Retrieve detailed transaction information by transaction hash.

        Args:
            tx_id: Transaction hash (with or without 0x prefix)

        Returns:
            TransactionEvent with transaction details and fee distributions

        Raises:
            ValueError: If tx_id is empty
            Exception: If transaction not found or query fails

        Example:
            >>> tx_event = client.get_transaction_event("0xabcdef...")
            >>> print(f"Method: {tx_event['method']}")
            >>> print(f"Fee: {tx_event['fee_amount']} wei")
            >>> for dist in tx_event['fee_distributions']:
            ...     print(f"  → {dist['recipient']}: {dist['amount']}")
        """
        # Validate input
        if not tx_id or tx_id.strip() == "":
            raise ValueError("tx_id is required and cannot be empty")

        # Call Go binding
        go_result = truf_sdk.GetTransactionEvent(self.client, tx_id)

        # Convert to Python dict
        result_dict = dict(go_result.items())

        # Parse block height
        try:
            block_height = int(result_dict.get("BlockHeight", "0"))
        except (ValueError, TypeError) as e:
            raise ValueError(
                f"Failed to parse transaction event: Invalid BlockHeight. "
                f"BlockHeight: {result_dict.get('BlockHeight')}"
            ) from e

        # Parse fee distributions from JSON
        fee_distributions_json = result_dict.get("FeeDistributions", "[]")
        fee_distributions: list[FeeDistribution] = []

        if fee_distributions_json and fee_distributions_json != "[]":
            try:
                fee_distributions_data = json.loads(fee_distributions_json)
                for dist in fee_distributions_data:
                    fee_distributions.append({
                        "recipient": dist.get("recipient", ""),
                        "amount": dist.get("amount", "")
                    })
            except (json.JSONDecodeError, TypeError, KeyError) as e:
                raise ValueError(
                    f"Failed to parse fee distributions: {e}. "
                    f"FeeDistributions: {fee_distributions_json}"
                ) from e

        # Convert nullable fields (empty string → None)
        fee_recipient = result_dict.get("FeeRecipient")
        if fee_recipient == "":
            fee_recipient = None

        metadata = result_dict.get("Metadata")
        if metadata == "":
            metadata = None

        # Build result
        return {
            "tx_id": result_dict.get("TxID", ""),
            "block_height": block_height,
            "method": result_dict.get("Method", ""),
            "caller": result_dict.get("Caller", ""),
            "fee_amount": result_dict.get("FeeAmount", "0"),
            "fee_recipient": fee_recipient,
            "metadata": metadata,
            "fee_distributions": fee_distributions,
        }

    def list_transaction_fees(
            self,
            wallet: str,
            mode: str = "paid",
            limit: int | None = None,
            offset: int | None = None,
    ) -> list[TransactionFeeEntry]:
        """
        List transactions filtered by wallet address and mode.

        Args:
            wallet: Ethereum address to query (required)
            mode: Filter mode - one of: "paid", "received", "both" (default: "paid")
            limit: Maximum results to return (default: 20, max: 1000)
            offset: Pagination offset (default: 0)

        Returns:
            List of TransactionFeeEntry dictionaries.
            Note: Returns one row per fee distribution, so a transaction with
            multiple distributions will appear multiple times.

        Raises:
            ValueError: If wallet is empty or mode is invalid

        Example:
            >>> # List fees paid by wallet
            >>> entries = client.list_transaction_fees(
            ...     wallet="0x1234...",
            ...     mode="paid",
            ...     limit=10
            ... )
            >>> for entry in entries:
            ...     print(f"{entry['method']}: {entry['total_fee']} wei")
        """
        # Validate inputs
        if not wallet or wallet.strip() == "":
            raise ValueError("wallet is required and cannot be empty")

        valid_modes = ["paid", "received", "both"]
        if mode not in valid_modes:
            raise ValueError(f"mode must be one of: {', '.join(valid_modes)}")

        if limit is not None and (limit <= 0 or limit > 1000):
            raise ValueError("limit must be between 1 and 1000")

        if offset is not None and offset < 0:
            raise ValueError("offset cannot be negative")

        # Set defaults
        limit_val = limit if limit is not None else 20
        offset_val = offset if offset is not None else 0

        # Call Go binding
        go_results = truf_sdk.ListTransactionFees(
            self.client,
            wallet,
            mode,
            limit_val,
            offset_val,
        )

        # Convert to Python list of dicts
        results: list[TransactionFeeEntry] = []
        for go_map in go_results:
            item = dict(go_map.items())

            # Parse block height
            try:
                block_height = int(item.get("BlockHeight", "0"))
            except (ValueError, TypeError) as e:
                raise ValueError(
                    f"Failed to parse transaction fee entry: Invalid BlockHeight. "
                    f"BlockHeight: {item.get('BlockHeight')}, item: {item}"
                ) from e

            # Parse distribution sequence
            try:
                distribution_sequence = int(item.get("DistributionSequence", "0"))
            except (ValueError, TypeError) as e:
                raise ValueError(
                    f"Failed to parse transaction fee entry: Invalid DistributionSequence. "
                    f"DistributionSequence: {item.get('DistributionSequence')}, item: {item}"
                ) from e

            # Convert nullable fields (empty string → None)
            fee_recipient = item.get("FeeRecipient")
            if fee_recipient == "":
                fee_recipient = None

            metadata = item.get("Metadata")
            if metadata == "":
                metadata = None

            distribution_recipient = item.get("DistributionRecipient")
            if distribution_recipient == "":
                distribution_recipient = None

            distribution_amount = item.get("DistributionAmount")
            if distribution_amount == "":
                distribution_amount = None

            results.append({
                "tx_id": item.get("TxID", ""),
                "block_height": block_height,
                "method": item.get("Method", ""),
                "caller": item.get("Caller", ""),
                "total_fee": item.get("TotalFee", "0"),
                "fee_recipient": fee_recipient,
                "metadata": metadata,
                "distribution_sequence": distribution_sequence,
                "distribution_recipient": distribution_recipient,
                "distribution_amount": distribution_amount,
            })

        return results

    # ═══════════════════════════════════════════════════════════════
    # ORDER BOOK - MARKET OPERATIONS
    # ═══════════════════════════════════════════════════════════════

    def create_market(
        self,
        bridge: str,
        query_components: bytes,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        wait: bool = True,
    ) -> str:
        """
        Create a new prediction market.

        Args:
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            query_components: ABI-encoded tuple (address, bytes32, string, bytes)
                              Use encode_query_components() to create this
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash

        Raises:
            ValueError: If inputs are invalid
            RuntimeError: If market creation fails

        Example:
            >>> # Create a "Will BTC exceed $100k?" market
            >>> args = client.encode_action_args([
            ...     "0x1234...", "stbtcusd...", 1735689600, "100000", None
            ... ])
            >>> query_components = client.encode_query_components(
            ...     "0x1234...", "stbtcusd...", "price_above_threshold", args
            ... )
            >>> tx_hash = client.create_market(
            ...     "eth_usdc", query_components,
            ...     int(time.time()) + 3600, 5, 100
            ... )
        """
        bridge = _normalize_bridge_for_extension(bridge)
        if bridge not in VALID_BRIDGE_EXTENSIONS:
            raise ValueError(f"bridge must be one of: {', '.join(VALID_BRIDGE_EXTENSIONS)}")
        if len(query_components) < 128:
            raise ValueError("query_components too short for ABI-encoded tuple")
        if max_spread < 1 or max_spread > 50:
            raise ValueError("max_spread must be between 1 and 50")
        if min_order_size <= 0:
            raise ValueError("min_order_size must be positive")

        tx_hash = truf_sdk.CreateMarket(
            self.client,
            bridge,
            query_components,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def get_market_info(self, query_id: int) -> MarketInfo:
        """Get market details by ID."""
        json_str = truf_sdk.GetMarketInfo(self.client, query_id)

        if not json_str:
            raise RuntimeError(f"Market {query_id} not found")

        data = json.loads(json_str)

        # Validate required fields
        data_hash = data.get("hash")
        data_creator = data.get("creator")
        data_query_components = data.get("query_components")

        if not data_hash or not isinstance(data_hash, str):
            raise ValueError("MarketInfo response missing or invalid 'hash' field")
        if not data_creator or not isinstance(data_creator, str):
            raise ValueError("MarketInfo response missing or invalid 'creator' field")

        data["hash"] = bytes.fromhex(data_hash.replace("0x", ""))
        data["creator"] = bytes.fromhex(data_creator.replace("0x", ""))

        # Handle query_components (may be empty for legacy markets)
        if data_query_components:
            data["query_components"] = bytes.fromhex(data_query_components.replace("0x", ""))
        else:
            data["query_components"] = b""

        return cast(MarketInfo, data)

    def get_market_by_hash(self, query_hash: bytes) -> MarketInfo:
        """Get market details by query hash.

        The node's ``get_market_by_hash`` returns identity and timing only; it
        does not carry the query components or the bridge. Read those with
        ``get_market_info(result["id"])``.
        """
        if len(query_hash) != 32:
            raise ValueError("query_hash must be exactly 32 bytes")

        # The generated binding takes a Go slice, not Python bytes. Passing bytes
        # straight through raises AttributeError on .handle before any network
        # call, so this method never worked; the only test it had passed a
        # too-short hash and stopped at the guard above.
        json_str = truf_sdk.GetMarketByHash(self.client, go.Slice_byte(query_hash))

        if not json_str:
            raise RuntimeError("Market not found for given hash")

        data = json.loads(json_str)

        data_creator = data.get("creator")
        if not data_creator or not isinstance(data_creator, str):
            raise ValueError("MarketInfo response missing or invalid 'creator' field")
        data["creator"] = bytes.fromhex(data_creator.replace("0x", ""))

        # The node action returns nine columns and the hash is not among them,
        # so requiring one back would reject every well-formed response. Echo
        # the caller's hash instead: it is the key the row was found by, so it
        # is the hash of this market by construction.
        data["hash"] = bytes(query_hash)

        # query_components likewise only comes from get_market_info.
        data_query_components = data.get("query_components")
        if data_query_components:
            data["query_components"] = bytes.fromhex(data_query_components.replace("0x", ""))
        else:
            data["query_components"] = b""

        return cast(MarketInfo, data)

    def list_markets(
        self,
        settled_filter: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MarketSummary]:
        """List markets with optional filtering."""
        settled_int = -1 if settled_filter is None else (1 if settled_filter else 0)

        json_str = truf_sdk.ListMarkets(self.client, settled_int, limit, offset)

        if not json_str:
            return []

        markets = json.loads(json_str)

        for market in markets:
            market["hash"] = bytes.fromhex(market["hash"].replace("0x", ""))

        return cast(list[MarketSummary], markets)

    def market_exists(self, query_hash: bytes) -> bool:
        """Check if market exists by hash."""
        if len(query_hash) != 32:
            raise ValueError("query_hash must be exactly 32 bytes")

        return truf_sdk.MarketExists(self.client, go.Slice_byte(query_hash))

    def validate_market_collateral(self, query_id: int) -> MarketValidation:
        """Validate market collateral integrity."""
        json_str = truf_sdk.ValidateMarketCollateral(self.client, query_id)

        if not json_str:
            raise RuntimeError(f"Failed to validate market {query_id}")

        return cast(MarketValidation, json.loads(json_str))

    # ═══════════════════════════════════════════════════════════════
    # ORDER BOOK - ORDER OPERATIONS
    # ═══════════════════════════════════════════════════════════════

    def place_buy_order(
        self,
        query_id: int,
        outcome: bool,
        price: int,
        amount: int,
        wait: bool = True,
    ) -> str:
        """
        Place a buy order for YES or NO shares.

        Args:
            query_id: Market ID
            outcome: True for YES shares, False for NO shares
            price: Price per share in cents (1-99)
            amount: Number of shares to buy
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash

        Example:
            >>> tx_hash = client.place_buy_order(
            ...     query_id=1,
            ...     outcome=True,
            ...     price=56,
            ...     amount=100
            ... )
        """
        if price < 1 or price > 99:
            raise ValueError("price must be between 1 and 99 cents")
        if amount <= 0:
            raise ValueError("amount must be positive")

        tx_hash = truf_sdk.PlaceBuyOrder(self.client, query_id, outcome, price, amount)

        if not tx_hash:
            raise RuntimeError("Failed to place buy order")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def place_sell_order(
        self,
        query_id: int,
        outcome: bool,
        price: int,
        amount: int,
        wait: bool = True,
    ) -> str:
        """
        Place a sell order for shares you own.

        Args:
            query_id: Market ID
            outcome: True for YES shares, False for NO shares
            price: Price per share in cents (1-99)
            amount: Number of shares to sell
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        if price < 1 or price > 99:
            raise ValueError("price must be between 1 and 99 cents")
        if amount <= 0:
            raise ValueError("amount must be positive")

        tx_hash = truf_sdk.PlaceSellOrder(self.client, query_id, outcome, price, amount)

        if not tx_hash:
            raise RuntimeError("Failed to place sell order")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def place_split_limit_order(
        self,
        query_id: int,
        true_price: int,
        amount: int,
        wait: bool = True,
    ) -> str:
        """
        Mint binary share pairs and list unwanted side for sale.

        Args:
            query_id: Market ID
            true_price: YES price in cents (1-99)
            amount: Number of share PAIRS to mint
            wait: If True, wait for transaction confirmation

        Example:
            >>> tx_hash = client.place_split_limit_order(
            ...     query_id=1,
            ...     true_price=56,
            ...     amount=100
            ... )
        """
        if true_price < 1 or true_price > 99:
            raise ValueError("true_price must be between 1 and 99 cents")
        if amount <= 0:
            raise ValueError("amount must be positive")

        tx_hash = truf_sdk.PlaceSplitLimitOrder(self.client, query_id, true_price, amount)

        if not tx_hash:
            raise RuntimeError("Failed to place split limit order")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def cancel_order(
        self,
        query_id: int,
        outcome: bool,
        price: int,
        wait: bool = True,
    ) -> str:
        """
        Cancel an open buy or sell order.

        Args:
            query_id: Market ID
            outcome: True for YES shares, False for NO shares
            price: Price of order to cancel (negative for buy, positive for sell)
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        if price == 0:
            raise ValueError("Cannot cancel holdings (price=0), use place_sell_order instead")
        if price < -99 or price > 99:
            raise ValueError("price must be between -99 and 99 (excluding 0)")

        tx_hash = truf_sdk.CancelOrder(self.client, query_id, outcome, price)

        if not tx_hash:
            raise RuntimeError("Failed to cancel order")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def change_bid(
        self,
        query_id: int,
        outcome: bool,
        old_price: int,
        new_price: int,
        new_amount: int,
        wait: bool = True,
    ) -> str:
        """
        Atomically modify buy order price and amount.

        Args:
            query_id: Market ID
            outcome: True for YES shares, False for NO shares
            old_price: Current order price (negative for buy orders)
            new_price: New order price (negative for buy orders)
            new_amount: New order amount
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        if old_price >= 0 or new_price >= 0:
            raise ValueError("bid prices must be negative (buy orders)")
        if new_amount <= 0:
            raise ValueError("new_amount must be positive")

        tx_hash = truf_sdk.ChangeBid(
            self.client, query_id, outcome, old_price, new_price, new_amount
        )

        if not tx_hash:
            raise RuntimeError("Failed to change bid")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def change_ask(
        self,
        query_id: int,
        outcome: bool,
        old_price: int,
        new_price: int,
        new_amount: int,
        wait: bool = True,
    ) -> str:
        """
        Atomically modify sell order price and amount.

        Args:
            query_id: Market ID
            outcome: True for YES shares, False for NO shares
            old_price: Current order price (non-negative for sell orders)
            new_price: New order price (non-negative for sell orders)
            new_amount: New order amount
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        if old_price < 0 or new_price < 0:
            raise ValueError("ask prices must be non-negative (sell orders)")
        if new_amount <= 0:
            raise ValueError("new_amount must be positive")

        tx_hash = truf_sdk.ChangeAsk(
            self.client, query_id, outcome, old_price, new_price, new_amount
        )

        if not tx_hash:
            raise RuntimeError("Failed to change ask")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    # ═══════════════════════════════════════════════════════════════
    # ORDER BOOK - QUERY OPERATIONS
    # ═══════════════════════════════════════════════════════════════

    def get_order_book(self, query_id: int, outcome: bool) -> list[OrderBookEntry]:
        """Get all buy/sell orders for a market outcome."""
        json_str = truf_sdk.GetOrderBook(self.client, query_id, outcome)

        if not json_str:
            return []

        orders = json.loads(json_str)

        for order in orders:
            order["wallet_address"] = bytes.fromhex(order["wallet_address"].replace("0x", ""))

        return cast(list[OrderBookEntry], orders)

    def get_user_positions(self) -> list[UserPosition]:
        """Get caller's portfolio across all markets."""
        json_str = truf_sdk.GetUserPositions(self.client)

        if not json_str:
            return []

        return cast(list[UserPosition], json.loads(json_str))

    def get_market_depth(self, query_id: int, outcome: bool) -> list[DepthLevel]:
        """Get aggregated volume per price level."""
        json_str = truf_sdk.GetMarketDepth(self.client, query_id, outcome)

        if not json_str:
            return []

        return cast(list[DepthLevel], json.loads(json_str))

    def get_full_market_depth(self, query_id: int) -> list[FullDepthLevel]:
        """Get aggregated volume per price level for BOTH outcomes, in one read.

        Same aggregation as ``get_market_depth``, for the whole market instead
        of one outcome, with each level tagged by the outcome it rests on. Rows
        arrive YES first then NO, price ascending within each.

        One statement is one snapshot. Anything that compares the two outcomes
        to each other wants this rather than two ``get_market_depth`` calls,
        because between two calls an order can land on one side and not the
        other, and the pair then describes a market state that never existed.

        ``get_market_depth`` is unchanged and stays the right call when you want
        one outcome: a depth chart, or a bot quoting a single side.

        Args:
            query_id: The market to read.

        Requires a node carrying ``get_full_market_depth``.
        """
        json_str = truf_sdk.GetFullMarketDepth(self.client, query_id)

        if not json_str:
            return []

        return cast(list[FullDepthLevel], json.loads(json_str))

    def get_market_activity(self, query_id: int, from_ts: int, to_ts: int) -> MarketActivity:
        """Get one market's filled volume and unique traders over a time window.

        ``get_market_depth`` and the other book reads answer what is resting
        right now; this one answers how much traded. It reads the node action
        ``get_market_activity``, which holds the one definition of volume, so
        every SDK reads the same figures.

        Volume counts each trade once, in cents of the market's own collateral.
        A direct match counts its buy side at ``price * amount``, and a mint or
        burn counts its YES side at ``100 * amount``. Splits, placements,
        cancels, amends and settlement are not volume. ``volume_cents`` always
        equals ``direct_cents + mint_burn_cents``, and ``direct_fill_count``
        never exceeds ``fill_count``.

        Volume is per bridge. Base units differ between collateral tokens by
        orders of magnitude, so never add volumes from markets on different
        bridges. Unique traders do compare across bridges.

        A zero can be truncation. The node trims order events once they are
        indexed and keeps a rolling window. When ``coverage_complete`` is
        False, the market was created before the earliest block the node still
        holds, so fills may be missing and a zero says nothing about activity.

        Args:
            query_id: The market to read.
            from_ts: Window start, unix seconds, inclusive.
            to_ts: Window end, unix seconds, inclusive. A window that ends
                before it starts is an error rather than an empty result.

        Raises:
            RuntimeError: The market does not exist, an argument is out of
                range, or the node does not carry ``get_market_activity``.
        """
        json_str = truf_sdk.GetMarketActivity(self.client, query_id, from_ts, to_ts)
        return cast(MarketActivity, json.loads(json_str))

    def get_consolidated_order_book(
        self, query_id: int, outcome: bool = True
    ) -> ConsolidatedOrderBook:
        """Get one outcome's book with the opposite outcome's quotes folded in.

        ``get_market_depth`` returns a single outcome's ladder, but a binary
        market's two books are two views of one position and the matching
        engine fills across them. A resting SELL NO at 93c is a standing BID
        for YES at 7c: a trader hits it by SELLING YES, both sides sell, and
        the chain burns the share pair. Read only the YES book and that quote
        is invisible, which makes the market look thinner than it is.

        So, in the YES frame::

            consolidated bids = YES bids + (100 - p for every NO ask)
            consolidated asks = YES asks + (100 - p for every NO bid)

        The sides swap. A NO ask arrives as a YES bid, because hitting it means
        both parties sell and the pair burns; hitting a consolidated ask means
        both buy and a pair mints.

        **This is not a sweepable ladder.** A direct same-outcome match crosses
        prices, but mint and burn fire only when the two prices sum to exactly
        100. One order therefore fills every native level past its limit plus
        exactly ONE inverse level, so walking these levels the way you would
        walk ``get_market_depth`` quotes fills the chain will not produce. That
        is why each level keeps ``native`` and ``inverse`` separate rather than
        only their sum.

        Args:
            query_id: The market to read.
            outcome: The outcome the prices are framed in, True=YES. The
                NO-framed book is the YES-framed book reflected, so one call
                answers either tab.

        Returns:
            A ``ConsolidatedOrderBook`` with ``bids`` best (highest) first and
            ``asks`` best (lowest) first.

        Cost is one ``get_full_market_depth`` read, so both sides are one
        snapshot of the chain and ``is_crossed`` describes a state the book was
        really in. Requires a node carrying that action.
        """
        json_str = truf_sdk.GetConsolidatedOrderBook(self.client, query_id, outcome)

        if not json_str:
            return {
                "query_id": query_id,
                "outcome": outcome,
                "bids": [],
                "asks": [],
                "is_crossed": False,
            }

        return cast(ConsolidatedOrderBook, json.loads(json_str))

    def quote_consolidated_buy(
        self,
        query_id: int,
        shares: float,
        outcome: bool = True,
        limit_price: float | None = None,
    ) -> ConsolidatedBuyQuote:
        """Read a market's consolidated book and quote a buy against it.

        Costs one chain read. Hold the book yourself and call
        :func:`quote_consolidated_buy_from_book` instead when quoting
        repeatedly, such as a bot re-pricing on every tick.

        See :func:`quote_consolidated_buy_from_book` for what the quote means
        and why the ladder is not sweepable.

        Args:
            query_id: The market to read.
            shares: The size to quote.
            outcome: The outcome to buy, True=YES.
            limit_price: The limit to submit, in cents, or None to let the
                model choose. An order can only carry a whole cent from 1
                through 99, so any other price quotes nothing.
        """
        json_str = truf_sdk.QuoteConsolidatedBuy(
            self.client,
            query_id,
            outcome,
            shares,
            limit_price if limit_price is not None else math.nan,
        )
        return cast(ConsolidatedBuyQuote, json.loads(json_str))

    def quote_consolidated_sell(
        self,
        query_id: int,
        shares: float,
        outcome: bool = True,
        limit_price: float | None = None,
    ) -> ConsolidatedSellQuote:
        """Read a market's consolidated book and quote a sell against it.

        Costs one chain read. Hold the book yourself and call
        :func:`quote_consolidated_sell_from_book` instead when quoting
        repeatedly.

        Args:
            query_id: The market to read.
            shares: The size to quote.
            outcome: The outcome to sell, True=YES.
            limit_price: The limit to submit, in cents, or None to let the
                model choose. An order can only carry a whole cent from 1
                through 99, so any other price quotes nothing.
        """
        json_str = truf_sdk.QuoteConsolidatedSell(
            self.client,
            query_id,
            outcome,
            shares,
            limit_price if limit_price is not None else math.nan,
        )
        return cast(ConsolidatedSellQuote, json.loads(json_str))

    def get_best_prices(self, query_id: int, outcome: bool) -> BestPrices:
        """Get current bid/ask spread."""
        json_str = truf_sdk.GetBestPrices(self.client, query_id, outcome)

        if not json_str:
            return {"best_bid": None, "best_ask": None, "spread": None}

        return cast(BestPrices, json.loads(json_str))

    def get_market_forecast(self, query_ids: list[int]) -> MarketForecast | None:
        """Collapse a market's bucket books into the single value they imply.

        A prediction market prices ranges: each bucket is its own query_id with
        its own binary book. This reads every bucket's FULL YES and NO ladders
        and its bounds, then returns the one number the books collectively
        imply plus the band around it. See ``trufnetwork_sdk_py.forecast``.

        The YES and NO books are both fetched because the forecast consolidates
        them: on this venue a resting BUY NO at p is hittable by a BUY YES at
        100-p (mint match), so NO liquidity is executable YES liquidity and
        ignoring it would discard real quotes. That costs two order-book reads
        per bucket.

        On a v2 outcome market (action ids 13-16) the probabilities include
        the INVALID refund. Such a market pays $0.50 per YES and per NO share
        when it resolves INVALID, so a bucket's YES price is about
        P(YES) + 0.5 * P(INVALID). The forecast prices each bucket from its
        full YES and NO books, weighted by committed notional, and a NO price
        read as YES (1 minus the NO price) carries the same refund share. It
        normalises those bucket prices, so for a v2 set the bucket
        probabilities, the value and the band include that refund value and
        are not a distribution over valid outcomes only. The estimator is the
        same for v1 and v2 sets; a v2 set gets ``OUTCOME_REFUND_WARNING`` in
        ``warnings``.

        Args:
            query_ids: The bucket query_ids of ONE market. Order does not
                matter, they are sorted by lower bound here. The buckets are
                expected to tile the whole line, with the bottom one open below
                and the top one open above; a layout that does not is still
                estimated, with the problem reported in ``warnings``.

        Returns:
            A MarketForecast, or None when no bucket has a usable quote.

        Raises:
            ValueError: if fewer than two query_ids are given, or a market is
                missing the query_components needed to derive its bounds.
        """
        if len(query_ids) < 2:
            raise ValueError(
                f"a market forecast needs at least 2 bucket query_ids, got {len(query_ids)}"
            )
        if len(set(query_ids)) != len(query_ids):
            repeated = sorted({q for q in query_ids if query_ids.count(q) > 1})
            raise ValueError(
                f"duplicate bucket query_ids {repeated}; a repeated bucket would "
                "have its probability counted twice"
            )

        books: list[BucketDepth] = []
        identity: tuple | None = None
        has_outcome_bucket = False
        for query_id in query_ids:
            info = self.get_market_info(query_id)
            query_components = info.get("query_components") or b""
            if not query_components:
                raise ValueError(
                    f"market {query_id} has no query_components, so its bucket "
                    "bounds cannot be derived"
                )
            market_data = self.decode_market_data(query_components)

            # Buckets of one market differ only in their strike: they share a
            # data provider, a stream, a settlement time and the query time they
            # observe. Forecasting across two events would normalise unrelated
            # probabilities into one distribution and return a confident number
            # about nothing, so it is rejected rather than warned about.
            #
            # timestamp/frozen_at come from sdk-go's DecodeMarketData through the
            # compiled bindings. Two markets can settle at the same moment while
            # observing the stream at different points, which settle_time alone
            # cannot see.
            #
            # A binary action always carries its timestamp; only frozen_at is
            # nullable. A None timestamp would compare equal across buckets, so
            # two malformed markets would COLLIDE on that component and match
            # each other -- the check failing open in exactly the case it exists
            # to catch.
            #
            # A MISSING key is refused for the same reason rather than waved
            # through. It means the bindings were built against an sdk-go
            # predating these fields, which leaves this SDK accepting bucket
            # sets that sdk-go and sdk-js both reject. Failing loudly on a stale
            # build beats returning a confident number the other two SDKs would
            # have refused to produce.
            if (
                market_data.get("type") != "unknown"
                and market_data.get("timestamp") is None
            ):
                hint = (
                    ""
                    if "timestamp" in market_data
                    else " (the decoded market has no timestamp field at all, "
                    "which means the C bindings were built against an sdk-go "
                    "predating it -- rebuild them with `make gopy_build`)"
                )
                raise ValueError(
                    f"market {query_id} carries no readable query timestamp, so "
                    f"it cannot be matched against the other buckets of its "
                    f"market{hint}"
                )

            # A change market always carries a positive time_interval -- the node
            # action refuses to be created without one. Missing or None here
            # therefore means the same stale-bindings case as above, and letting
            # it through would drop the one field that separates a
            # year-over-year set from a month-over-month one, and a
            # percent-change bucket from a set struck in the stream's own units.
            if (
                market_data.get("type") == "change_between"
                and market_data.get("time_interval") is None
            ):
                raise ValueError(
                    f"market {query_id} is a change market with no readable "
                    f"time_interval, so it cannot be matched against the other "
                    f"buckets of its market (if the decoded market has no "
                    f"time_interval field at all, the C bindings were built "
                    f"against an sdk-go predating it -- rebuild them with "
                    f"`make gopy_build`)"
                )

            # An outcome action (ids 13-16) always carries a window and a
            # tolerance. Missing or None here is the same stale-bindings case,
            # and would let a v2 bucket join a v1 set on the same timestamp.
            is_outcome = is_outcome_action(market_data.get("action_id", ""))
            has_outcome_bucket = has_outcome_bucket or is_outcome
            if is_outcome and (
                market_data.get("window") is None
                or market_data.get("tolerance") is None
            ):
                raise ValueError(
                    f"market {query_id} is an outcome market with no readable "
                    f"window or tolerance, so it cannot be matched against the "
                    f"other buckets of its market (if the decoded market has no "
                    f"window field at all, the C bindings were built against an "
                    f"sdk-go predating it -- rebuild them with `make gopy_build`)"
                )

            # The bridge is the one identity field that lives outside the query
            # components: it is a create_market argument, so two markets can ask
            # an identical question while collateralising it differently. Those
            # are separate markets with separate books.
            #
            # base_time and time_interval are None for every market type except
            # "change_between". Carrying them keeps a year-over-year set apart
            # from a month-over-month one, and keeps a percent-change bucket out
            # of a set struck in the stream's own units -- a collision that is
            # reachable, because the index streams these markets are built on
            # already carry value_in_range sets observing at their own settle
            # time exactly as the new ones do. Bounds around 335 must never be
            # normalised against bounds around 2.5.
            #
            # window and tolerance are None for every action except the outcome
            # actions (ids 13-16). They keep a v1 set and a v2 set on the same
            # timestamp apart, and two v2 sets that read the stream over
            # different spans.
            #
            # The action id is deliberately NOT here: a complete set tiles the
            # line with one price_below_threshold bucket, one
            # price_above_threshold, and value_in_range between, so three
            # different actions is the normal shape of ONE market.
            this_identity = (
                market_data.get("data_provider"),
                market_data.get("stream_id"),
                info.get("bridge"),
                info.get("settle_time"),
                market_data.get("timestamp"),
                market_data.get("frozen_at"),
                market_data.get("base_time"),
                market_data.get("time_interval"),
                market_data.get("window"),
                market_data.get("tolerance"),
            )
            if identity is None:
                identity = this_identity
            elif this_identity != identity:
                raise ValueError(
                    f"market {query_id} belongs to a different event than the "
                    f"first bucket: (data_provider, stream_id, bridge, settle_time, "
                    f"timestamp, frozen_at, base_time, time_interval, window, "
                    f"tolerance) is "
                    f"{this_identity} against {identity}. One forecast covers "
                    f"the buckets of ONE market."
                )

            lower, upper = bucket_bounds_from_market_data(market_data)
            yes_bids, yes_asks = self._order_book_ladders(query_id, True)
            no_bids, no_asks = self._order_book_ladders(query_id, False)
            books.append(
                BucketDepth(
                    lower=lower,
                    upper=upper,
                    yes_bids=yes_bids,
                    yes_asks=yes_asks,
                    no_bids=no_bids,
                    no_asks=no_asks,
                    query_id=query_id,
                )
            )

        # None sorts first, which is where the open-below bucket belongs.
        books.sort(key=lambda b: (b.lower is not None, b.lower))

        layout: list[str] = []
        if books[0].lower is not None:
            layout.append("lowest bucket is not open below")
        if books[-1].upper is not None:
            layout.append("highest bucket is not open above")
        breaks = sum(
            1 for a, b in zip(books, books[1:]) if a.upper != b.lower
        )
        if breaks:
            layout.append(f"{breaks} gap(s) or overlap(s) between bucket bounds")

        forecast = forecast_from_depth(books)
        if forecast is None:
            return None
        forecast.warnings[:0] = layout
        # The estimator stays a port of the shared upstream code, so the v2
        # refund value is reported here rather than removed from the prices.
        if has_outcome_bucket:
            forecast.warnings.append(OUTCOME_REFUND_WARNING)
        return forecast

    def _order_book_ladders(
        self, query_id: int, outcome: bool
    ) -> tuple[list[BookLevel], list[BookLevel]]:
        """One outcome's resting book, split into (bids, asks) ladders.

        ``get_order_book`` marks bids with a NEGATIVE price and asks with a
        positive one; price 0 means shares held with no resting order, which is
        not part of the book. Prices come back to the forecast as the positive
        1-99 cent convention it expects.
        """
        bids: list[BookLevel] = []
        asks: list[BookLevel] = []
        for entry in self.get_order_book(query_id, outcome):
            price, amount = entry["price"], entry["amount"]
            if price < 0:
                bids.append(BookLevel(price=float(-price), size=float(amount)))
            elif price > 0:
                asks.append(BookLevel(price=float(price), size=float(amount)))
        return bids, asks

    def get_user_collateral(self) -> UserCollateral:
        """Get caller's total locked collateral value."""
        json_str = truf_sdk.GetUserCollateral(self.client)

        if not json_str:
            return {
                "total_locked": "0",
                "buy_orders_locked": "0",
                "shares_value": "0",
            }

        return cast(UserCollateral, json.loads(json_str))

    def get_positions_by_wallet(self, wallet_address: str) -> list[UserPosition]:
        """Get a wallet's portfolio (holdings + open orders) by address.

        Unlike get_user_positions (which reads the signer), this reads the wallet you
        pass in — so an owner can read an agent wallet's (MAA) positions without holding
        its key. ``wallet_address`` is a 0x-prefixed (or bare) 20-byte hex address.
        """
        json_str = truf_sdk.GetPositionsByWallet(self.client, wallet_address)

        if not json_str:
            return []

        return cast(list[UserPosition], json.loads(json_str))

    def get_collateral_by_wallet(self, wallet_address: str, bridge: str) -> UserCollateral:
        """Get a wallet's total locked collateral by address, on a given bridge.

        Unlike get_user_collateral (which reads the signer), this reads the wallet you
        pass in. ``bridge`` is required (per-bridge token decimals), e.g. "hoodi_tt" /
        "eth_truf". ``wallet_address`` is a 0x-prefixed (or bare) 20-byte hex address.
        """
        json_str = truf_sdk.GetCollateralByWallet(self.client, wallet_address, bridge)

        if not json_str:
            return {
                "total_locked": "0",
                "buy_orders_locked": "0",
                "shares_value": "0",
            }

        return cast(UserCollateral, json.loads(json_str))

    # ═══════════════════════════════════════════════════════════════
    # ORDER BOOK - SETTLEMENT & REWARDS
    # ═══════════════════════════════════════════════════════════════

    def settle_market(self, query_id: int, wait: bool = True) -> str:
        """
        Settle a market using attestation results.

        Args:
            query_id: Market ID
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        tx_hash = truf_sdk.SettleMarket(self.client, query_id)

        if not tx_hash:
            raise RuntimeError(f"Failed to settle market {query_id}")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def sample_lp_rewards(self, query_id: int, block: int, wait: bool = True) -> str:
        """
        Sample liquidity provider rewards for a block.

        Args:
            query_id: Market ID
            block: Block number to sample rewards for
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        tx_hash = truf_sdk.SampleLPRewards(self.client, query_id, block)

        if not tx_hash:
            raise RuntimeError(f"Failed to sample LP rewards for market {query_id}")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def get_distribution_summary(self, query_id: int) -> Optional[DistributionSummary]:
        """Get fee distribution summary for a market."""
        json_str = truf_sdk.GetDistributionSummary(self.client, query_id)

        if not json_str:
            return None

        return cast(DistributionSummary, json.loads(json_str))

    def get_distribution_details(self, distribution_id: int) -> list[LPRewardDetail]:
        """Get per-LP reward breakdown."""
        json_str = truf_sdk.GetDistributionDetails(self.client, distribution_id)

        if not json_str:
            return []

        details = json.loads(json_str)

        for detail in details:
            detail["wallet_address"] = bytes.fromhex(detail["wallet_address"].replace("0x", ""))

        return cast(list[LPRewardDetail], details)

    def get_participant_reward_history(self, wallet_hex: str) -> list[RewardHistory]:
        """Get reward history for a wallet."""
        json_str = truf_sdk.GetParticipantRewardHistory(self.client, wallet_hex)

        if not json_str:
            return []

        return cast(list[RewardHistory], json.loads(json_str))

    # ═══════════════════════════════════════════════════════════════
    # QUERY COMPONENTS ENCODING
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def encode_query_components(
        data_provider: str,
        stream_id: str,
        action_id: str,
        args: bytes,
    ) -> bytes:
        """
        ABI-encode query components for use with create_market.

        Args:
            data_provider: 0x-prefixed Ethereum address (42 chars)
            stream_id: 32-character stream ID
            action_id: Action name (e.g., "price_above_threshold"). The market
                settles from an attestation of this action, and the node
                refuses to attest the multi-row actions get_record, get_index
                and get_index_change, so a market on one of them cannot
                settle.
            args: Pre-encoded action arguments (from encode_action_args)

        Returns:
            ABI-encoded query_components bytes

        Example:
            >>> args = TNClient.encode_action_args([
            ...     "0x1234...", "stbtcusd...", 1735689600, "100000", None
            ... ])
            >>> qc = TNClient.encode_query_components(
            ...     "0x1234...", "stbtcusd...", "price_above_threshold", args
            ... )
        """
        # Ensure args is a go.Slice_byte for the bindings
        go_args = go.Slice_byte(args)
        res = truf_sdk.EncodeQueryComponents(data_provider, stream_id, action_id, go_args)
        return bytes(res)

    @staticmethod
    def encode_action_args(args: list[Any]) -> bytes:
        """
        Encode action arguments for use in query_components.

        Args:
            args: List of arguments for the action

        Returns:
            Encoded arguments bytes

        Example:
            >>> # For price_above_threshold:
            >>> args = TNClient.encode_action_args([
            ...     "0x1234...",  # data_provider
            ...     "stbtcusd...", # stream_id
            ...     1735689600,    # timestamp
            ...     "100000",      # threshold
            ...     None           # frozen_at (optional)
            ... ])
        """
        args_json = json.dumps(args)
        res = truf_sdk.EncodeActionArgs(args_json)
        return bytes(res)

    @staticmethod
    def build_index_change_in_range_query_components(
        data_provider: str,
        stream_id: str,
        timestamp: int,
        time_interval: int,
        min_change: str | None = None,
        max_change: str | None = None,
        base_time: int | None = None,
        frozen_at: int | None = None,
    ) -> bytes:
        """
        Build the query components for an index_change_in_range market without
        submitting anything.

        ``encode_action_args`` cannot express this action's arguments. It takes
        JSON, where a bound is either a string (encoded as TEXT rather than
        NUMERIC(36,18)) or a float (which loses digits at 18 decimal places),
        and a JSON null cannot say which of the two bounds is the open one. This
        goes through sdk-go instead, so the bytes are identical to the ones
        ``create_index_change_in_range_market`` sends.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to measure the change at
            time_interval: Seconds to look back (31536000 for year-over-year)
            min_change: Lower bound in percent, inclusive; None for an open tail
            max_change: Upper bound in percent, exclusive; None for an open tail
            base_time: Optional index base date
            frozen_at: Optional Unix timestamp to freeze the value lookup

        Returns:
            ABI-encoded query_components bytes

        Example:
            >>> qc = TNClient.build_index_change_in_range_query_components(
            ...     "0x4710...", "stcpiyoy...", 1735689600, 31536000,
            ...     min_change="2", max_change="3",
            ... )
            >>> TNClient.decode_market_data(qc)["type"]
            'change_between'
        """
        # "" is the sentinel the binding reads as an open tail, so it has to be
        # refused here for the same reason create_index_change_in_range_market
        # refuses it: nothing below this layer can tell an empty string apart
        # from a deliberate None, and a caller who passes one by accident would
        # get a market struck on different bounds than they asked for.
        if min_change == "" or max_change == "":
            raise ValueError(
                "min_change and max_change cannot be empty strings; "
                "use None for an open tail"
            )

        res = truf_sdk.BuildIndexChangeInRangeQueryComponents(
            data_provider,
            stream_id,
            timestamp,
            base_time if base_time is not None else -1,
            time_interval,
            min_change if min_change is not None else "",
            max_change if max_change is not None else "",
            frozen_at if frozen_at is not None else -1,
        )
        return bytes(res)

    @staticmethod
    def build_price_above_threshold_v2_query_components(
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        threshold: str,
    ) -> bytes:
        """
        Build the query components of a price_above_threshold_v2 market (id 14)
        without submitting anything. The bytes are the ones
        ``create_price_above_threshold_v2_market`` sends.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: T, unix seconds. The latest record stamped in
                [T - tolerance, T] is read.
            window: Seconds after T the market waits for the print before it
                is refunded
            tolerance: Seconds before T a record may be stamped
            threshold: Decimal string; YES if the value is above it

        Returns:
            ABI-encoded query_components bytes
        """
        res = truf_sdk.BuildPriceAboveThresholdV2QueryComponents(
            data_provider, stream_id, timestamp, window, tolerance,
            _outcome_threshold(threshold),
        )
        return bytes(res)

    @staticmethod
    def build_price_below_threshold_v2_query_components(
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        threshold: str,
    ) -> bytes:
        """
        Build the query components of a price_below_threshold_v2 market (id 15)
        without submitting anything. Same arguments as
        ``build_price_above_threshold_v2_query_components``; YES if the value
        is below the threshold.
        """
        res = truf_sdk.BuildPriceBelowThresholdV2QueryComponents(
            data_provider, stream_id, timestamp, window, tolerance,
            _outcome_threshold(threshold),
        )
        return bytes(res)

    @staticmethod
    def build_value_in_range_v2_query_components(
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        min_value: str | None = None,
        max_value: str | None = None,
    ) -> bytes:
        """
        Build the query components of a value_in_range_v2 market (id 16)
        without submitting anything.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: T, unix seconds. The latest record stamped in
                [T - tolerance, T] is read.
            window: Seconds after T the market waits for the print before it
                is refunded
            tolerance: Seconds before T a record may be stamped
            min_value: Lower bound, inclusive; None for an open tail
            max_value: Upper bound, exclusive; None for an open tail

        Returns:
            ABI-encoded query_components bytes
        """
        min_arg, max_arg = _outcome_bounds("min_value", "max_value", min_value, max_value)
        res = truf_sdk.BuildValueInRangeV2QueryComponents(
            data_provider, stream_id, timestamp, window, tolerance, min_arg, max_arg,
        )
        return bytes(res)

    @staticmethod
    def build_index_change_in_range_v2_query_components(
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        time_interval: int,
        min_change: str | None = None,
        max_change: str | None = None,
    ) -> bytes:
        """
        Build the query components of an index_change_in_range_v2 market
        (id 13) without submitting anything.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: T, unix seconds. The current record is the first one
                stamped in [T, T + tolerance].
            window: Seconds after T the market waits for the print before it
                is refunded
            tolerance: Seconds after T the current record may be stamped, and
                how far the prior record may sit from current - time_interval
            time_interval: Seconds between the prior and the current record
                (31536000 for year-over-year)
            min_change: Lower bound in percent, inclusive; None for an open tail
            max_change: Upper bound in percent, exclusive; None for an open tail

        Returns:
            ABI-encoded query_components bytes
        """
        min_arg, max_arg = _outcome_bounds("min_change", "max_change", min_change, max_change)
        res = truf_sdk.BuildIndexChangeInRangeV2QueryComponents(
            data_provider, stream_id, timestamp, window, tolerance, time_interval,
            min_arg, max_arg,
        )
        return bytes(res)

    @staticmethod
    def decode_query_components(query_components: bytes) -> DecodedQueryComponents:
        """
        Decode ABI-encoded query components back to its parts.

        Args:
            query_components: ABI-encoded query_components bytes

        Returns:
            DecodedQueryComponents with data_provider, stream_id, action_id, args
        """
        go_qc = go.Slice_byte(query_components)
        json_str = truf_sdk.DecodeQueryComponents(go_qc)
        return cast(DecodedQueryComponents, json.loads(json_str))

    @staticmethod
    def decode_market_data(query_components: bytes) -> MarketData:
        """
        Decode ABI-encoded query_components into high-level MarketData.

        Args:
            query_components: ABI-encoded query_components bytes

        Returns:
            MarketData dictionary with type and thresholds
        """
        go_qc = go.Slice_byte(query_components)
        json_str = truf_sdk.DecodeMarketData(go_qc)
        return cast(MarketData, json.loads(json_str))

    # ==========================================
    #           BRIDGE FUNCTIONS
    # ==========================================

    def get_wallet_balance(self, bridge_identifier: str, wallet_address: str) -> str:
        """
        Get the wallet balance for a specific bridge instance.

        Args:
            bridge_identifier: The bridge instance identifier (e.g., "eth_usdc", "eth_truf")
            wallet_address: The wallet address to check

        Returns:
            str: The balance in wei (as a string to preserve precision)
        """
        bridge_identifier = _normalize_bridge_for_action(bridge_identifier)
        if bridge_identifier not in VALID_BRIDGES:
            raise ValueError(f"bridge_identifier must be one of: {', '.join(VALID_BRIDGES)}")
        return truf_sdk.GetWalletBalance(self.client, bridge_identifier, wallet_address)

    def withdraw(self, bridge_identifier: str, amount: str, recipient: str, wait: bool = True) -> str:
        """
        Initiate a withdrawal by burning tokens on the Kwil network.

        .. warning::
           Argument order differs from :py:meth:`transfer`. ``withdraw`` takes
           ``(bridge_identifier, amount, recipient)``; ``transfer`` takes
           ``(bridge_identifier, recipient, amount)``. Prefer keyword arguments
           when calling either method.

        Args:
            bridge_identifier: Action-prefix identifier — one of
                ``"eth_truf"``, ``"eth_usdc"``, ``"hoodi_tt"``, ``"hoodi_tt2"``,
                ``"sepolia"``, ``"ethereum"``. The extension-namespace aliases
                ``"sepolia_bridge"`` / ``"ethereum_bridge"`` are also accepted
                and normalized to ``"sepolia"`` / ``"ethereum"`` before
                dispatch (see ``_normalize_bridge_for_action``).
            amount: The amount to withdraw in wei (as a string)
            recipient: The EVM address to receive the funds
            wait: If True, wait for the transaction to be confirmed on-chain

        Returns:
            str: The transaction hash of the burn operation
        """
        bridge_identifier = _normalize_bridge_for_action(bridge_identifier)
        if bridge_identifier not in VALID_BRIDGES:
            raise ValueError(f"bridge_identifier must be one of: {', '.join(VALID_BRIDGES)}")
        tx_hash = truf_sdk.Withdraw(self.client, bridge_identifier, amount, recipient)

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def transfer(
        self,
        bridge_identifier: str,
        recipient: str,
        amount: str,
        wait: bool = True,
    ) -> str:
        """
        Send tokens from the caller to another in-network wallet.

        Binds to the on-chain action ``<bridge_identifier>_transfer`` —
        ``eth_truf_transfer`` / ``eth_usdc_transfer`` (mainnet),
        ``hoodi_tt_transfer`` / ``hoodi_tt2_transfer`` /
        ``sepolia_transfer`` / ``ethereum_transfer`` (dev/test).

        The caller pays a 1-token action fee on top of ``amount``, denominated
        in the same token as the bridge (e.g. 1 TRUF for ``eth_truf``,
        1 USDC for ``eth_usdc``). The action reverts if the caller balance is
        below ``amount + 1 token``.

        .. warning::
           Argument order differs from :py:meth:`withdraw`. ``transfer`` takes
           ``(bridge_identifier, recipient, amount)``; ``withdraw`` takes
           ``(bridge_identifier, amount, recipient)``. Prefer keyword arguments
           when calling either method.

        Args:
            bridge_identifier: Action-prefix identifier — one of
                ``"eth_truf"``, ``"eth_usdc"``, ``"hoodi_tt"``, ``"hoodi_tt2"``,
                ``"sepolia"``, ``"ethereum"``. The extension-namespace aliases
                ``"sepolia_bridge"`` / ``"ethereum_bridge"`` are also accepted
                and normalized to ``"sepolia"`` / ``"ethereum"`` before
                dispatch (see ``_normalize_bridge_for_action``).
            recipient: The destination wallet address (Ethereum 0x… format).
                Must already exist as an in-network address.
            amount: The transfer amount in wei (as a string to preserve
                precision).
            wait: If True, wait for the transaction to be confirmed on-chain.

        Returns:
            str: The transaction hash of the transfer.

        Example:
            >>> client.transfer("eth_truf", "0x7E5F...Bdf", "1000000000000000000")
        """
        bridge_identifier = _normalize_bridge_for_action(bridge_identifier)
        if bridge_identifier not in VALID_BRIDGES:
            raise ValueError(f"bridge_identifier must be one of: {', '.join(VALID_BRIDGES)}")
        tx_hash = truf_sdk.Transfer(self.client, bridge_identifier, recipient, amount)

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def get_withdrawal_proof(self, bridge_identifier: str, wallet: str) -> list[dict]:
        """
        Get withdrawal proofs for claiming funds on the destination chain.

        Args:
            bridge_identifier: The bridge instance identifier (e.g., "eth_usdc")
            wallet: The wallet address that initiated the withdrawal

        Returns:
            list[dict]: A list of withdrawal proof objects containing signatures and merkle data
        """
        bridge_identifier = _normalize_bridge_for_action(bridge_identifier)
        if bridge_identifier not in VALID_BRIDGES:
            raise ValueError(f"bridge_identifier must be one of: {', '.join(VALID_BRIDGES)}")
        json_str = truf_sdk.GetWithdrawalProof(self.client, bridge_identifier, wallet)
        if not json_str:
            return []
        return cast(list[dict], json.loads(json_str))

    # ═══════════════════════════════════════════════════════════════
    # BOOLEAN RESULT PARSING
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def parse_boolean_result(payload: bytes) -> BooleanResultOutput:
        """
        Parse a boolean result from a binary action attestation payload.

        This is specifically for binary attestation actions:
          - price_above_threshold (6)
          - price_below_threshold (7)
          - value_in_range (8)
          - value_equals (9)
          - index_change_in_range (12)

        Ids 10 and 11 sit in that gap and are numeric, so the binary set is not
        a range. The outcome actions (13-16) are refused, since a boolean
        cannot carry INVALID; read them with ``parse_outcome_result``.

        Args:
            payload: The canonical attestation payload (without signature)

        Returns:
            BooleanResultOutput with result (bool) and action_id (int)

        Raises:
            ValueError: If the payload is too short
            RuntimeError: If the payload is not from a binary action
        """
        if len(payload) < 20:
            raise ValueError(f"payload too short ({len(payload)} bytes)")

        # The binding takes a Go slice; Python bytes raise AttributeError.
        json_str = truf_sdk.ParseBooleanResult(go.Slice_byte(list(payload)))
        return cast(BooleanResultOutput, json.loads(json_str))

    @staticmethod
    def parse_outcome_result(payload: bytes) -> OutcomeResultOutput:
        """
        Parse the result of an outcome action attestation payload:
          - index_change_in_range_v2 (13)
          - price_above_threshold_v2 (14)
          - price_below_threshold_v2 (15)
          - value_in_range_v2 (16)

        The result is one row whose value is 1e18, 0 or -1e18. ``outcome`` is
        OUTCOME_YES (1), OUTCOME_NO (0) or OUTCOME_INVALID (-1). INVALID means
        the print never arrived and a market on this query is refunded.

        Args:
            payload: The canonical attestation payload (without signature)

        Returns:
            OutcomeResultOutput with outcome (1, 0 or -1) and action_id (int)

        Raises:
            ValueError: If the payload is too short
            RuntimeError: If the payload is not from an outcome action, or the
                result is not exactly one of those three values
        """
        if len(payload) < 20:
            raise ValueError(f"payload too short ({len(payload)} bytes)")

        json_str = truf_sdk.ParseOutcomeResult(go.Slice_byte(list(payload)))
        return cast(OutcomeResultOutput, json.loads(json_str))

    # ═══════════════════════════════════════════════════════════════
    # BINARY MARKET CREATION HELPERS
    # ═══════════════════════════════════════════════════════════════

    def create_price_above_threshold_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        threshold: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        frozen_at: int | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a binary prediction market that settles TRUE if the stream value
        exceeds the threshold at the specified timestamp.

        Example: "Will BTC exceed $100,000 by December 31, 2025?"

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to check the value at
            threshold: Threshold value as decimal string (e.g., "100000")
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            frozen_at: Optional Unix timestamp to freeze the value lookup
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_binary_market_inputs(
            data_provider, stream_id, bridge, max_spread, min_order_size
        )

        tx_hash = truf_sdk.CreatePriceAboveThresholdMarket(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            threshold,
            frozen_at if frozen_at is not None else -1,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create price above threshold market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_price_below_threshold_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        threshold: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        frozen_at: int | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a binary prediction market that settles TRUE if the stream value
        is below the threshold at the specified timestamp.

        Example: "Will unemployment drop below 4% by Q2 2025?"

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to check the value at
            threshold: Threshold value as decimal string (e.g., "4.0")
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            frozen_at: Optional Unix timestamp to freeze the value lookup
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_binary_market_inputs(
            data_provider, stream_id, bridge, max_spread, min_order_size
        )

        tx_hash = truf_sdk.CreatePriceBelowThresholdMarket(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            threshold,
            frozen_at if frozen_at is not None else -1,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create price below threshold market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_value_in_range_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        min_value: str,
        max_value: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        frozen_at: int | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a binary prediction market that settles TRUE if the stream value
        is within the specified range (inclusive) at the timestamp.

        Example: "Will BTC stay between $90k-$110k on settlement date?"

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to check the value at
            min_value: Minimum value (inclusive) as decimal string
            max_value: Maximum value (inclusive) as decimal string
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            frozen_at: Optional Unix timestamp to freeze the value lookup
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_binary_market_inputs(
            data_provider, stream_id, bridge, max_spread, min_order_size
        )

        tx_hash = truf_sdk.CreateValueInRangeMarket(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            min_value,
            max_value,
            frozen_at if frozen_at is not None else -1,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create value in range market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_value_equals_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        target_value: str,
        tolerance: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        frozen_at: int | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a binary prediction market that settles TRUE if the stream value
        equals the target (within tolerance) at the timestamp.

        Example: "Will the Fed rate be exactly 5.25%?"

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to check the value at
            target_value: Target value as decimal string (e.g., "5.25")
            tolerance: Tolerance for equality check (e.g., "0.01")
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            frozen_at: Optional Unix timestamp to freeze the value lookup
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_binary_market_inputs(
            data_provider, stream_id, bridge, max_spread, min_order_size
        )

        tx_hash = truf_sdk.CreateValueEqualsMarket(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            target_value,
            tolerance,
            frozen_at if frozen_at is not None else -1,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create value equals market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_index_change_in_range_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        time_interval: int,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        min_change: str | None = None,
        max_change: str | None = None,
        base_time: int | None = None,
        frozen_at: int | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a binary prediction market that settles TRUE if the stream's
        percentage change over ``time_interval`` falls in
        ``[min_change, max_change)`` at the timestamp.

        Example: "Will year-over-year inflation land between 2% and 3%?"

        Unlike the other binary markets, this one strikes on how far a stream
        moved rather than on the level it published, so the bounds are in
        percent and either may be left open.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID
            timestamp: Unix timestamp to measure the change at
            time_interval: Seconds to look back for the comparison value
                (31536000 for year-over-year)
            bridge: Bridge namespace. Mainnet: "eth_usdc" (collateral) or
                "eth_truf". Server-side validate_bridge rejects all other
                values. Legacy testnet aliases are not accepted on mainnet.
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            min_change: Lower bound in percent, inclusive, as a decimal string.
                None strikes an open tail, which is how the bottom bucket of a
                set is struck.
            max_change: Upper bound in percent, exclusive. None strikes an open
                tail. Passing None for both is rejected.
            base_time: Optional index base date; None uses the stream's default
            frozen_at: Optional Unix timestamp to freeze the value lookup
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash

        Raises:
            ValueError: if the inputs cannot describe a market. ``min_change <
                max_change`` is checked in sdk-go, where both bounds are already
                parsed to NUMERIC(36,18) -- comparing them here as strings would
                be wrong, since "2.0" and "2" are unequal and "10" sorts below
                "9".
        """
        bridge = self._validate_binary_market_inputs(
            data_provider, stream_id, bridge, max_spread, min_order_size
        )
        if time_interval <= 0:
            raise ValueError("time_interval must be positive")
        if min_change is None and max_change is None:
            raise ValueError(
                "at least one of min_change or max_change is required"
            )
        # "" is the sentinel the bindings read as an open tail, so a caller who
        # passes it meaning "no bound" would silently get one, and a caller who
        # passes it by accident would silently lose a bound.
        if min_change == "" or max_change == "":
            raise ValueError(
                "min_change and max_change cannot be empty strings; "
                "use None for an open tail"
            )

        tx_hash = truf_sdk.CreateIndexChangeInRangeMarket(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            base_time if base_time is not None else -1,
            time_interval,
            min_change if min_change is not None else "",
            max_change if max_change is not None else "",
            frozen_at if frozen_at is not None else -1,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create index change in range market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    # ═══════════════════════════════════════════════════════════════
    # OUTCOME MARKET CREATION HELPERS (ids 13-16, node v2.6.8)
    # ═══════════════════════════════════════════════════════════════
    #
    # A market on an outcome action always settles: YES or NO once the print
    # arrives, or INVALID at block time timestamp + window when it has not.
    # INVALID refunds the market: every YES and NO share is paid $0.50, every
    # open bid is refunded at its locked price, and no fee is taken.
    #
    # The query inputs (data_provider, stream_id, timestamp, window,
    # tolerance, time_interval, threshold, bounds) are checked by sdk-go
    # against the node's bounds, never stricter:
    #   0 <= timestamp; 0 < window <= OUTCOME_MAX_SPAN_SECONDS;
    #   0 <= tolerance <= OUTCOME_MAX_TOLERANCE_SECONDS; window >= tolerance;
    #   id 13: 0 < time_interval <= OUTCOME_MAX_SPAN_SECONDS and
    #   2 * tolerance < time_interval; bounds not both None; min < max.
    #
    # Defaults:
    #   month-start series (CPI, PCE) on id 13: timestamp = the data month
    #     start, tolerance 172800, window 7776000, time_interval 31536000;
    #   daily ladders on 14-16: timestamp = the market's reference time,
    #     tolerance 86400, window 259200;
    #   EPS level markets on 14-16: timestamp after the stamp (the settle
    #     time), tolerance 1728000, window 1728000.
    # Strike every bucket of a ladder with value_in_range_v2, the outer two
    # with an open tail: a top bucket on price_above_threshold_v2 would pay no
    # bucket when the value lands exactly on its strike.

    def create_price_above_threshold_v2_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        threshold: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        wait: bool = True,
    ) -> str:
        """
        Create a market on price_above_threshold_v2 (id 14). It settles YES if
        the latest record stamped in [timestamp - tolerance, timestamp] is above
        the threshold, NO if not, and is refunded if no such record exists by
        block time timestamp + window.

        Example: "Will BTC close above $100,000 on 31 Dec?" with timestamp at
        the reference time, tolerance 86400 and window 259200.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID (a primitive stream)
            timestamp: T, unix seconds
            window: Seconds after T the market waits for the print
            tolerance: Seconds before T a record may be stamped
            threshold: Decimal string; YES if the value is above it
            bridge: Bridge namespace. Mainnet: "eth_usdc" or "eth_truf".
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_market_params(bridge, max_spread, min_order_size)
        threshold = _outcome_threshold(threshold)

        tx_hash = truf_sdk.CreatePriceAboveThresholdV2Market(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            window,
            tolerance,
            threshold,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create price above threshold v2 market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_price_below_threshold_v2_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        threshold: str,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        wait: bool = True,
    ) -> str:
        """
        Create a market on price_below_threshold_v2 (id 15). It settles YES if
        the latest record stamped in [timestamp - tolerance, timestamp] is below
        the threshold, NO if not, and is refunded if no such record exists by
        block time timestamp + window.

        Args: same as ``create_price_above_threshold_v2_market``.

        Returns:
            Transaction hash
        """
        bridge = self._validate_market_params(bridge, max_spread, min_order_size)
        threshold = _outcome_threshold(threshold)

        tx_hash = truf_sdk.CreatePriceBelowThresholdV2Market(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            window,
            tolerance,
            threshold,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create price below threshold v2 market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_value_in_range_v2_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        min_value: str | None = None,
        max_value: str | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a market on value_in_range_v2 (id 16). It settles YES if the
        latest record stamped in [timestamp - tolerance, timestamp] is in
        [min_value, max_value), NO if not, and is refunded if no such record
        exists by block time timestamp + window.

        Unlike ``create_value_in_range_market``, the range is half-open and
        either bound may be None for an open tail, so the buckets of a ladder
        tile the line and exactly one settles YES.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID (a primitive stream)
            timestamp: T, unix seconds
            window: Seconds after T the market waits for the print
            tolerance: Seconds before T a record may be stamped
            bridge: Bridge namespace. Mainnet: "eth_usdc" or "eth_truf".
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            min_value: Lower bound, inclusive, as a decimal string; None for an
                open tail
            max_value: Upper bound, exclusive; None for an open tail. Passing
                None for both is refused.
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_market_params(bridge, max_spread, min_order_size)
        min_arg, max_arg = _outcome_bounds("min_value", "max_value", min_value, max_value)

        tx_hash = truf_sdk.CreateValueInRangeV2Market(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            window,
            tolerance,
            min_arg,
            max_arg,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create value in range v2 market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def create_index_change_in_range_v2_market(
        self,
        data_provider: str,
        stream_id: str,
        timestamp: int,
        window: int,
        tolerance: int,
        time_interval: int,
        bridge: str,
        settle_time: int,
        max_spread: int,
        min_order_size: int,
        min_change: str | None = None,
        max_change: str | None = None,
        wait: bool = True,
    ) -> str:
        """
        Create a market on index_change_in_range_v2 (id 13). It settles YES if
        the stream's percent change over ``time_interval`` is in
        [min_change, max_change), NO if not, and is refunded if a record is
        missing by block time timestamp + window, or the prior is zero.

        The current record is the first one stamped in
        [timestamp, timestamp + tolerance]; the prior is the one nearest
        current - time_interval, at most tolerance away. There is no base_time:
        the change is read from the stream's own records.

        Example: "Will year-over-year CPI land between 2% and 3%?" with
        timestamp at the data month start, tolerance 172800, window 7776000
        and time_interval 31536000.

        Args:
            data_provider: 0x-prefixed Ethereum address of the data provider
            stream_id: 32-character stream ID (a primitive stream)
            timestamp: T, unix seconds: the earliest stamp the current record
                may carry
            window: Seconds after T the market waits for the print
            tolerance: Seconds after T the current record may be stamped
            time_interval: Seconds between the prior and the current record
            bridge: Bridge namespace. Mainnet: "eth_usdc" or "eth_truf".
            settle_time: Unix timestamp when market can be settled
            max_spread: Maximum spread for LP rewards (1-50 cents)
            min_order_size: Stored with the market and not enforced on orders (must be at least 1)
            min_change: Lower bound in percent, inclusive; None for an open tail
            max_change: Upper bound in percent, exclusive; None for an open
                tail. Passing None for both is refused.
            wait: If True, wait for transaction confirmation

        Returns:
            Transaction hash
        """
        bridge = self._validate_market_params(bridge, max_spread, min_order_size)
        min_arg, max_arg = _outcome_bounds("min_change", "max_change", min_change, max_change)

        tx_hash = truf_sdk.CreateIndexChangeInRangeV2Market(
            self.client,
            data_provider,
            stream_id,
            timestamp,
            window,
            tolerance,
            time_interval,
            min_arg,
            max_arg,
            bridge,
            settle_time,
            max_spread,
            min_order_size,
        )

        if not tx_hash:
            raise RuntimeError("Failed to create index change in range v2 market")

        if wait:
            self.wait_for_tx(tx_hash)

        return tx_hash

    def get_history(
        self,
        bridge_identifier: str,
        wallet_address: str,
        limit: int = 20,
        offset: int = 0,
    ) -> list[BridgeHistory]:
        """
        Retrieves the unified transaction history for a wallet on a specific bridge.

        Args:
            bridge_identifier: The name of the bridge instance (e.g., "eth_usdc", "eth_truf")
            wallet_address: The wallet address to query
            limit: Max number of records to return (default 20)
            offset: Number of records to skip (default 0)

        Returns:
            A list of BridgeHistory records
        """
        if not bridge_identifier:
            raise ValueError("bridge_identifier is required")
        bridge_identifier = _normalize_bridge_for_action(bridge_identifier)
        if bridge_identifier not in VALID_BRIDGES:
            raise ValueError(f"bridge_identifier must be one of: {', '.join(VALID_BRIDGES)}")

        if not wallet_address or wallet_address.strip() == "":
            raise ValueError("wallet_address is required and cannot be empty")

        if limit <= 0 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        if offset < 0:
            raise ValueError("offset must be non-negative")

        action_name = f"{bridge_identifier}_get_history"
        resp = self.call_procedure(action_name, [wallet_address, str(limit), str(offset)])

        columns = resp.get("column_names", [])
        rows = resp.get("values", [])

        result: list[BridgeHistory] = []
        for row in rows:
            record: dict = {}
            for i, col in enumerate(columns):
                val = row[i]
                snake_col = to_snake_case(col)
                # Coerce numeric fields to int
                if snake_col in ("block_height", "block_timestamp") or snake_col.lower().endswith("height"):
                    if val is not None:
                        try:
                            val = int(val)
                        except (ValueError, TypeError):
                            # For nullable fields, parse error sets to None
                            # unless it's a mandatory field where we might prefer 0
                            val = 0 if snake_col in ("block_height", "block_timestamp") else None
                    elif snake_col in ("block_height", "block_timestamp"):
                        val = 0
                    else:
                        val = None
                record[snake_col] = val
            result.append(cast(BridgeHistory, record))

        return result

    def _validate_binary_market_inputs(
        self,
        data_provider: str,
        stream_id: str,
        bridge: str,
        max_spread: int,
        min_order_size: int,
    ) -> str:
        """Validate common inputs for binary market creation.

        Returns the bridge value normalized to its on-chain extension namespace
        (e.g. ``"sepolia"`` → ``"sepolia_bridge"``); callers should forward this
        return value to the underlying ``truf_sdk.CreateXxxMarket`` call so the
        on-chain ``$bridge`` literal matches one of the routing branches.
        """
        if not data_provider.startswith("0x") or len(data_provider) != 42:
            raise ValueError("data_provider must be 0x-prefixed 40-character hex string")
        if len(stream_id) != 32:
            raise ValueError("stream_id must be exactly 32 characters")
        return self._validate_market_params(bridge, max_spread, min_order_size)

    def _validate_market_params(
        self,
        bridge: str,
        max_spread: int,
        min_order_size: int,
    ) -> str:
        """Validate the market (not query) inputs of a create helper.

        The outcome market helpers use this alone: sdk-go checks their query
        inputs against the node's bounds. Returns the normalized bridge, as
        ``_validate_binary_market_inputs`` does.
        """
        bridge = _normalize_bridge_for_extension(bridge)
        if bridge not in VALID_BRIDGE_EXTENSIONS:
            raise ValueError(f"bridge must be one of: {', '.join(VALID_BRIDGE_EXTENSIONS)}")
        if max_spread < 1 or max_spread > 50:
            raise ValueError("max_spread must be between 1 and 50")
        if min_order_size <= 0:
            raise ValueError("min_order_size must be positive")
        return bridge

    # --------------------------------------------------
    #   Modular Agent Addresses (agent wallets) — migration 048
    # --------------------------------------------------

    def maa_create_rule(
        self,
        fee_mode: str,
        fee_bps: int = 0,
        fee_flat: str = "0",
        namespaces: Optional[list[str]] = None,
        actions: Optional[list[str]] = None,
        body_hashes: Optional[list] = None,
        salt: Optional[bytes | str] = None,
        wait: bool = True,
    ) -> MAACreateRuleResult:
        """
        Register an agent-wallet rule. The caller (signer) becomes the restricted agent. Returns the
        rule_id (the handle a funder passes to join_agent_address; derived by the underlying Go SDK) and
        the tx hash. The rule is immutable once created; no funds move here.

        body_hashes is parallel to namespaces/actions; each element may be bytes, a 0x-hex string, or
        None (unpinned). salt may be bytes, a 0x-hex string, or None.
        """
        if fee_mode not in ("bps", "flat"):
            raise ValueError("fee_mode must be 'bps' or 'flat'")
        if int(fee_bps) < 0 or int(fee_bps) > 10000:
            raise ValueError("fee_bps must be between 0 and 10000 (10000 = 100%)")
        ns = list(namespaces or [])
        acts = list(actions or [])
        body_hashes_hex = self._maa_body_hashes_hex(ns, body_hashes)
        salt_bytes = self._maa_to_bytes(salt)
        fee_flat_str = str(fee_flat) if fee_flat is not None else "0"

        result = json.loads(
            truf_sdk.MAACreateRule(
                self.client,
                go.Slice_byte(list(salt_bytes)),
                fee_mode,
                int(fee_bps),
                fee_flat_str,
                go.Slice_string(ns),
                go.Slice_string(acts),
                go.Slice_string(body_hashes_hex),
            )
        )
        if wait:
            self.wait_for_tx(result["tx_hash"])
        return {"tx_hash": result["tx_hash"], "rule_id": result["rule_id"]}

    def join_agent_address(self, rule_id: bytes | str, wait: bool = True) -> MAAJoinResult:
        """
        Join an existing rule as the unrestricted owner/funder. The caller (signer) becomes the owner.
        Returns the MAA address (the wallet to fund; derived by the underlying Go SDK, which looks up
        the rule's restricted creator on-chain) and the tx hash.
        """
        rid = self._maa_to_bytes(rule_id)
        if len(rid) != 32:
            raise ValueError(f"rule_id must be 32 bytes, got {len(rid)}")
        result = json.loads(truf_sdk.MAAJoin(self.client, go.Slice_byte(list(rid))))
        if wait:
            self.wait_for_tx(result["tx_hash"])
        return {"tx_hash": result["tx_hash"], "maa_address": result["maa_address"]}

    def execute_agent_action(
        self,
        maa_address: bytes | str,
        action: str,
        args: Optional[list] = None,
        namespace: str = "main",
        wait: bool = True,
    ) -> str:
        """
        Run one allow-listed action AS the agent wallet (a maa_exec transaction) and return the tx hash.
        The caller (signer) acts as its component key — the restricted agent or the unrestricted owner —
        and the node rewrites @caller to the wallet after checking the rule's role and allow-list. The
        owner-exit actions (maa_withdraw / maa_bridge_out) are reachable here for the unrestricted owner.

        maa_address is the 20-byte wallet (bytes or 0x-hex). action is the inner action name; namespace
        defaults to "main". args is the inner action's argument list (a single call); it is serialized as
        JSON, so each element must be JSON-encodable. Ints stay ints (at any nesting depth) and strings
        stay strings (TEXT). A NUMERIC parameter — e.g. maa_withdraw's $amount NUMERIC(78,0) or
        insert_records' $value NUMERIC(36,18)[] — must be wrapped in :py:class:`MAANumericArg` so the
        node receives a precision/scale-exact decimal; a bare string would arrive as TEXT and be
        rejected (the engine does not coerce text to NUMERIC). Nested arrays are supported, so
        array-valued parameters (e.g. create_streams / insert_records) are passed as lists.
        """
        addr, ns, act, args_json = self._maa_exec_args(maa_address, action, namespace, args)
        tx_hash = truf_sdk.MAAExec(self.client, go.Slice_byte(list(addr)), ns, act, args_json)
        if wait:
            self.wait_for_tx(tx_hash)
        return tx_hash

    def maa_get_rule(self, rule_id: bytes | str) -> Optional[MAARule]:
        """Read a rule's terms (maa_get_rule). Returns None if no such rule exists."""
        rows = self._maa_rows(truf_sdk.MAAGetRule(self.client, go.Slice_byte(list(self._maa_to_bytes(rule_id)))))
        if not rows:
            return None
        r = rows[0]
        return {
            "rule_id": r.get("rule_id", ""),
            "restricted_addr": r.get("restricted_addr", ""),
            "rules_hash": r.get("rules_hash", ""),
            "fee_mode": r.get("fee_mode", ""),
            "fee_bps": int(r.get("fee_bps") or 0),
            "fee_flat": r.get("fee_flat", ""),
            "created_at": int(r.get("created_at") or 0),
        }

    def maa_get_allowed_actions(self, rule_id: bytes | str) -> list[MAAAllowedAction]:
        """Read a rule's allow-list (maa_get_allowed_actions), in canonical order."""
        rows = self._maa_rows(
            truf_sdk.MAAGetAllowedActions(self.client, go.Slice_byte(list(self._maa_to_bytes(rule_id))))
        )
        return [
            {
                "namespace": r.get("namespace", ""),
                "action": r.get("action", ""),
                "body_hash": (r.get("body_hash") or None),
            }
            for r in rows
        ]

    def maa_get_instance(self, maa_address: bytes | str) -> Optional[MAAInstance]:
        """Read an agent wallet and its two component keys (maa_get_instance). None if unknown."""
        rows = self._maa_rows(
            truf_sdk.MAAGetInstance(self.client, go.Slice_byte(list(self._maa_to_bytes(maa_address))))
        )
        if not rows:
            return None
        r = rows[0]
        return {
            "maa_address": r.get("maa_address", ""),
            "rule_id": r.get("rule_id", ""),
            "restricted_addr": r.get("restricted_addr", ""),
            "unrestricted_addr": r.get("unrestricted_addr", ""),
            "created_at": int(r.get("created_at") or 0),
        }

    def maa_get_balance(self, maa_address: bytes | str, bridge: str) -> str:
        """Read an agent wallet's escrow balance on a bridge (maa_get_balance), in base units (wei)
        as a string. Returns "0" when the wallet holds nothing. ``bridge`` is the action-prefix
        identifier (e.g. "eth_truf" / "hoodi_tt"). Unlike call_procedure, the wallet address is sent
        as BYTEA, matching the action's parameter type."""
        rows = self._maa_rows(
            truf_sdk.MAAGetBalance(
                self.client, go.Slice_byte(list(self._maa_to_bytes(maa_address))), bridge
            )
        )
        if not rows:
            return "0"
        return str(rows[0].get("balance", "0") or "0")

    def maa_list_by_restricted(self, agent: str, limit: int = 100, offset: int = 0) -> list[dict]:
        """List the rules an agent created (maa_list_by_restricted). agent is a 0x-hex address."""
        rows = self._maa_rows(truf_sdk.MAAListByRestricted(self.client, agent, int(limit), int(offset)))
        return [{"rule_id": r.get("rule_id", ""), "created_at": int(r.get("created_at") or 0)} for r in rows]

    def maa_list_by_unrestricted(self, owner: str, limit: int = 100, offset: int = 0) -> list[dict]:
        """List the wallets an owner funded (maa_list_by_unrestricted). owner is a 0x-hex address."""
        rows = self._maa_rows(truf_sdk.MAAListByUnrestricted(self.client, owner, int(limit), int(offset)))
        return [
            {
                "maa_address": r.get("maa_address", ""),
                "rule_id": r.get("rule_id", ""),
                "created_at": int(r.get("created_at") or 0),
            }
            for r in rows
        ]

    def maa_list_instances_by_rule(self, rule_id: bytes | str, limit: int = 100, offset: int = 0) -> list[dict]:
        """List every wallet funded under a rule (maa_list_instances_by_rule)."""
        rows = self._maa_rows(
            truf_sdk.MAAListInstancesByRule(
                self.client, go.Slice_byte(list(self._maa_to_bytes(rule_id))), int(limit), int(offset)
            )
        )
        return [
            {
                "maa_address": r.get("maa_address", ""),
                "unrestricted_addr": r.get("unrestricted_addr", ""),
                "created_at": int(r.get("created_at") or 0),
            }
            for r in rows
        ]

    def maa_get_events(self, rule_id: bytes | str, limit: int = 100, offset: int = 0) -> list[MAAEvent]:
        """Read a rule's append-only audit log (maa_get_events)."""
        rows = self._maa_rows(
            truf_sdk.MAAGetEvents(
                self.client, go.Slice_byte(list(self._maa_to_bytes(rule_id))), int(limit), int(offset)
            )
        )
        return [
            {
                "id": int(r.get("id") or 0),
                "maa_address": (r.get("maa_address") or None),
                "event_type": r.get("event_type", ""),
                "actor_role": r.get("actor_role", ""),
                "actor_addr": r.get("actor_addr", ""),
                "inner_namespace": (r.get("inner_namespace") or None),
                "inner_action": (r.get("inner_action") or None),
                "amount": (r.get("amount") or None),
                "tx_hash": r.get("tx_hash", ""),
                "block_height": int(r.get("block_height") or 0),
                "block_timestamp": int(r.get("block_timestamp") or 0),
            }
            for r in rows
        ]

    def maa_is_known(self, maa_address: bytes | str) -> bool:
        """Report whether an address is a known (joined) agent wallet (maa_is_known)."""
        rows = self._maa_rows(
            truf_sdk.MAAIsKnown(self.client, go.Slice_byte(list(self._maa_to_bytes(maa_address))))
        )
        if not rows:
            return False
        return str(rows[0].get("known", "")).lower() == "true"

    # --- MAA helpers ---

    @staticmethod
    def _maa_exec_args(
        maa_address: bytes | str, action: str, namespace: str, args: Optional[list]
    ) -> tuple[bytes, str, str, str]:
        """Validate and normalize execute_agent_action inputs to the (addr, namespace, action, args_json)
        the binding expects. Pure (no client/network) so it can be unit-tested without a node."""
        addr = TNClient._maa_to_bytes(maa_address)
        if len(addr) != 20:
            raise ValueError(f"maa_address must be 20 bytes, got {len(addr)}")
        if not action:
            raise ValueError("action must not be empty")
        ns = namespace or "main"  # mirror the node's empty-namespace normalization
        try:
            # allow_nan=False rejects NaN/Infinity here (they serialize to invalid JSON the Go
            # decoder rejects with a cryptic error); it raises ValueError, hence the wider except.
            # default= renders MAANumericArg markers (at any nesting depth) as the tagged object the
            # binding rebuilds into a precision/scale-exact decimal.
            args_json = json.dumps(
                list(args) if args else [], allow_nan=False, default=TNClient._maa_json_default
            )
        except (TypeError, ValueError) as e:
            raise ValueError(f"maa_exec arguments must be finite and JSON-serializable: {e}") from e
        return addr, ns, action, args_json

    @staticmethod
    def _maa_json_default(o):
        """json.dumps hook: serialize MAANumericArg markers; reject anything else not JSON-native."""
        if isinstance(o, MAANumericArg):
            return o._to_maa_json()
        raise TypeError(f"object of type {type(o).__name__} is not a valid maa_exec argument")

    @staticmethod
    def _maa_to_bytes(value: bytes | str | None) -> bytes:
        """Normalize bytes / a 0x-hex string (with or without prefix) / None to raw bytes."""
        if value is None:
            return b""
        if isinstance(value, (bytes, bytearray)):
            return bytes(value)
        if isinstance(value, str):
            s = value.strip()
            if s == "":
                return b""
            if s.startswith(("0x", "0X")):
                s = s[2:]
            return bytes.fromhex(s)
        raise TypeError(f"expected bytes or hex string, got {type(value).__name__}")

    @staticmethod
    def _maa_body_hashes_hex(namespaces: list[str], body_hashes: Optional[list]) -> list[str]:
        """Normalize body_hashes (bytes/hex/None) to hex strings parallel to namespaces ('' = unpinned)."""
        n = len(namespaces)
        if not body_hashes:
            return [""] * n
        out: list[str] = []
        for bh in body_hashes:
            if bh is None or bh == "" or bh == b"":
                out.append("")
            elif isinstance(bh, (bytes, bytearray)):
                out.append(bytes(bh).hex())
            elif isinstance(bh, str):
                out.append(bh[2:] if bh.startswith(("0x", "0X")) else bh)
            else:
                raise TypeError(f"body_hash must be bytes, hex string, or None, got {type(bh).__name__}")
        if len(out) != n:
            raise ValueError("body_hashes length must match namespaces length")
        return out

    @staticmethod
    def _maa_rows(json_str: str) -> list[dict]:
        """Parse the {column_names, values} JSON a read binding returns into a list of row dicts."""
        data = json.loads(json_str)
        cols = data.get("column_names") or []
        vals = data.get("values") or []
        return [dict(zip(cols, row, strict=True)) for row in vals]


# ═══════════════════════════════════════════════════════════════════════
# Local stream types + client (tn_local extension, admin port)
# ═══════════════════════════════════════════════════════════════════════


class LocalStreamInfo(TypedDict):
    """A single row from LocalClient.list_streams.

    data_provider is always equal to the node's own Ethereum address —
    local streams are owned by the node operator and the server derives
    the provider from its secp256k1 key. Kept on the response for parity
    with the consensus list_streams shape.
    """
    data_provider: str
    stream_id: str
    stream_type: Literal["primitive", "composed"]
    created_at: int


class LocalRecord(TypedDict):
    """A single row from LocalClient.get_record."""
    event_time: int
    value: str  # decimal string, NUMERIC(36,18)
    created_at: int  # block height at which the record was inserted


class LocalIndex(TypedDict):
    """A single row from LocalClient.get_index."""
    event_time: int
    value: str  # decimal string, NUMERIC(36,18)


class LocalClient:
    """Client for local (off-chain, node-only) stream operations.

    Local streams are stored on a single node, bypass consensus, incur no
    transaction fees, and are always owned by the node operator. The
    client connects to the node's admin JSON-RPC server directly; the
    admin server handles its own transport auth (unix socket by default,
    mTLS for remote TCP).

    Application-level auth (opt-in): when the node has
    [extensions.tn_local] require_signature=true, every admin call must
    be signed by the node operator's secp256k1 key. Pass the operator
    key as ``private_key`` and the SDK attaches a ``_auth`` envelope to
    every request transparently. Leave it unset (default) to work
    against nodes with the flag off.

    Ownership model: the server derives data_provider from the node's
    secp256k1 key. Clients never supply a data_provider — any signed
    request (or any request on a flag-off node) is attributed to the
    node operator.

    Example (unsigned, flag-off node):

        from trufnetwork_sdk_py import LocalClient, STREAM_TYPE_PRIMITIVE

        local = LocalClient("http://127.0.0.1:8485")
        local.create_stream("st00000000000000000000000000demo", STREAM_TYPE_PRIMITIVE)

    Example (signed, flag-on node):

        local = LocalClient("http://127.0.0.1:8485", private_key=operator_hex)

    Args:
        admin_url: Base URL of the Kwil admin JSON-RPC server, e.g.
            "http://127.0.0.1:8485" for loopback TCP.
        private_key: Optional operator secp256k1 key (hex, with or
            without the 0x prefix). Required when the target node has
            require_signature=true; ignored otherwise.
    """

    # Sentinel: mirrors bindings.LocalSentinelUnset. Passed through to the
    # binding layer to mean "optional parameter not set".
    _UNSET: int = -1

    def __init__(self, admin_url: str, private_key: Optional[str] = None):
        self._local = truf_sdk.NewLocalClient(admin_url, private_key or "")

    def create_stream(self, stream_id: str, stream_type: str = STREAM_TYPE_PRIMITIVE) -> None:
        """Create a local stream owned by the node operator.

        Args:
            stream_id: 32-character stream identifier, must start with "st".
            stream_type: STREAM_TYPE_PRIMITIVE or STREAM_TYPE_COMPOSED.
        """
        if stream_type not in (STREAM_TYPE_PRIMITIVE, STREAM_TYPE_COMPOSED):
            raise ValueError(
                f"stream_type must be STREAM_TYPE_PRIMITIVE or STREAM_TYPE_COMPOSED, got {stream_type!r}"
            )
        truf_sdk.LocalCreateStream(self._local, stream_id, stream_type)

    def delete_stream(self, stream_id: str) -> None:
        """Delete a local stream and all associated data (records, taxonomies).

        Mirrors consensus delete_stream — ON DELETE CASCADE removes child rows.

        Args:
            stream_id: 32-character stream identifier to delete.
        """
        truf_sdk.LocalDeleteStream(self._local, stream_id)

    def disable_taxonomy(self, stream_id: str, group_sequence: int) -> None:
        """Disable a taxonomy group on a local composed stream.

        Mirrors consensus disable_taxonomy — sets disabled_at to current
        block height. The taxonomy group is soft-deleted and will no longer
        be used in composed stream calculations.

        Args:
            stream_id: Parent composed stream.
            group_sequence: The group sequence number to disable.
        """
        if group_sequence < 0:
            raise ValueError(f"group_sequence must be >= 0, got {group_sequence}")
        truf_sdk.LocalDisableTaxonomy(self._local, stream_id, group_sequence)

    def insert_records(self, stream_id: str, records: list[dict[str, Any]]) -> None:
        """Insert records into a single local primitive stream.

        Args:
            stream_id: Target stream. Must exist and be a primitive stream.
            records: List of dicts with keys "event_time" (int) and "value"
                (str or number). Values are stored as decimal strings.
        """
        stream_ids: list[str] = []
        event_times: list[int] = []
        values: list[str] = []
        for r in records:
            stream_ids.append(stream_id)
            event_times.append(int(r["event_time"]))
            values.append(str(r["value"]))
        truf_sdk.LocalInsertRecords(
            self._local,
            go.Slice_string(stream_ids),
            go.Slice_int64(event_times),
            go.Slice_string(values),
        )

    def batch_insert_records(self, batches: list[dict[str, Any]]) -> None:
        """Insert records across multiple local streams in one call.

        Each batch is a dict with keys "stream_id" (str) and "inputs" (list
        of {"event_time": int, "value": str|number}). All target streams
        must already exist and be primitive streams owned by this node.
        """
        stream_ids: list[str] = []
        event_times: list[int] = []
        values: list[str] = []
        for batch in batches:
            sid = batch["stream_id"]
            for r in batch["inputs"]:
                stream_ids.append(sid)
                event_times.append(int(r["event_time"]))
                values.append(str(r["value"]))
        truf_sdk.LocalInsertRecords(
            self._local,
            go.Slice_string(stream_ids),
            go.Slice_int64(event_times),
            go.Slice_string(values),
        )

    def insert_taxonomy(
            self,
            stream_id: str,
            child_stream_ids: list[str],
            weights: list[str],
            start_date: int = 0,
    ) -> None:
        """Add a taxonomy group to a local composed stream.

        Args:
            stream_id: Parent composed stream.
            child_stream_ids: List of local child stream IDs. All children
                are implicitly owned by this node — no cross-provider
                taxonomies.
            weights: Decimal string weights, one per child (NUMERIC(36,18)).
            start_date: Unix timestamp at which this taxonomy group becomes
                active. Must be >= 0.
        """
        if not child_stream_ids:
            raise ValueError("child_stream_ids must not be empty")
        if len(child_stream_ids) != len(weights):
            raise ValueError(
                f"child_stream_ids and weights must have the same length "
                f"(got {len(child_stream_ids)} and {len(weights)})"
            )
        if start_date < 0:
            raise ValueError(f"start_date must be >= 0, got {start_date}")
        truf_sdk.LocalInsertTaxonomy(
            self._local,
            stream_id,
            go.Slice_string(list(child_stream_ids)),
            go.Slice_string([str(w) for w in weights]),
            start_date,
        )

    def get_record(
            self,
            stream_id: str,
            from_time: int | None = None,
            to_time: int | None = None,
    ) -> list[LocalRecord]:
        """Query records from a local stream.

        Args:
            stream_id: Stream to query. Can be primitive or composed.
            from_time: Optional lower bound (inclusive of the anchor record).
            to_time: Optional upper bound.

        Returns:
            List of {"event_time", "value", "created_at"} dicts. If both
            bounds are None, returns only the latest record.
        """
        raw = truf_sdk.LocalGetRecord(
            self._local,
            stream_id,
            from_time if from_time is not None else self._UNSET,
            to_time if to_time is not None else self._UNSET,
        )
        return json.loads(raw) if raw else []

    def get_index(
            self,
            stream_id: str,
            from_time: int | None = None,
            to_time: int | None = None,
            base_time: int | None = None,
    ) -> list[LocalIndex]:
        """Query computed index values (value / base * 100) from a local stream.

        Args:
            stream_id: Stream to query.
            from_time: Optional lower bound.
            to_time: Optional upper bound.
            base_time: Optional base timestamp. Defaults to the earliest
                event_time in the stream.

        Returns:
            List of {"event_time", "value"} dicts.
        """
        raw = truf_sdk.LocalGetIndex(
            self._local,
            stream_id,
            from_time if from_time is not None else self._UNSET,
            to_time if to_time is not None else self._UNSET,
            base_time if base_time is not None else self._UNSET,
        )
        return json.loads(raw) if raw else []

    def list_streams(self) -> list[LocalStreamInfo]:
        """List all local streams owned by this node.

        Returns:
            List of {"data_provider", "stream_id", "stream_type",
            "created_at"} dicts. data_provider is always the node's own
            address (mirrors the consensus list_streams shape).
        """
        raw = truf_sdk.LocalListStreams(self._local)
        return json.loads(raw) if raw else []


def all_is_list_of_strings[T](arg_list: list[T]) -> bool:
    return all(
        isinstance(arg, list) and all(isinstance(item, str) for item in arg)
        for arg in arg_list
    )


def all_is_list_of_floats[T](arg_list: list[T]) -> bool:
    return all(
        isinstance(arg, list) and all(isinstance(item, (float, int)) for item in arg)
        for arg in arg_list
    )


def to_snake_case(s: str) -> str:
    """Convert a string to snake_case."""
    import re
    s = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', s)
    return re.sub('([a-z0-9])([A-Z])', r'\1_\2', s).lower()
