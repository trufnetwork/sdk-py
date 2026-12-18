# API Reference

## Overview

The TRUF.NETWORK Python SDK provides a comprehensive interface for stream management, offering powerful primitives for data streaming, composition, and on-chain interactions.

## Client Initialization

### `TNClient(endpoint: str, private_key: str)`
Initializes a TrufNetwork client with specified configuration.

#### Parameters
- `endpoint: str` - RPC endpoint URL
- `private_key: str` - Ethereum private key (securely managed)

#### Example
```python
from trufnetwork_sdk_py.client import TNClient

client = TNClient(
    "http://localhost:8484", 
    "YOUR_PRIVATE_KEY"
)
```

## Stream Identification

### `generate_stream_id(name: str) -> str`
Generates a deterministic, unique stream identifier.

#### Parameters
- `name: str` - Descriptive name for the stream

#### Returns
- `str` - Unique stream identifier

#### Example
```python
from trufnetwork_sdk_py.utils import generate_stream_id

market_index_stream_id = generate_stream_id('market_index')
```

## Stream Deployment

> **Note: Stream Deployment Fee**
>
> Deploying streams needs no role. The node charges the signing wallet 100 TRUF for each stream it creates, through `deploy_stream` and `batch_deploy_streams` alike, and refuses the deployment when the wallet's TRUF balance is too low.

### `client.deploy_stream(stream_id: str, stream_type: str = truf_sdk.StreamTypePrimitive, wait: bool = True, allow_zeros: bool = False) -> str`
Deploys a new stream to the TRUF.NETWORK.

#### Parameters
- `stream_id: str` - Unique stream identifier
- `stream_type: str` - Stream type (`STREAM_TYPE_PRIMITIVE` or `STREAM_TYPE_COMPOSED`). Defaults to `truf_sdk.StreamTypePrimitive`, so primitive-stream callers can omit it (e.g., `client.deploy_stream(stream_id)`).
- `wait: bool` - Whether to block until the deploy transaction is confirmed (default `True`).
- `allow_zeros: bool` - Per-stream toggle controlling whether `value=0` inserts are persisted. Default `False` preserves the historical behavior (zeros are silently dropped on insert and excluded from `get_records` results). Set `True` for streams where zero is a meaningful measurement (e.g., a "ships in transit" count that can legitimately be zero). Can be toggled later via `set_allow_zeros`.

#### Returns
- `str` - Transaction hash of the deployment

#### Example
```python
from trufnetwork_sdk_py.client import STREAM_TYPE_PRIMITIVE

tx_hash = client.deploy_stream(market_index_stream_id, STREAM_TYPE_PRIMITIVE)

# Stream where zero is a valid value:
hormuz_stream_id = generate_stream_id("hormuz_ship_count")
client.deploy_stream(hormuz_stream_id, STREAM_TYPE_PRIMITIVE, allow_zeros=True)
```

### `client.set_allow_zeros(stream_id: str, value: bool, wait: bool = True) -> str`
Toggle the per-stream `allow_zeros` flag for an existing stream. Owner-gated.

The flip is forward-only — historical inserts are not rewritten. Zero records that were dropped before the flip stay dropped; zeros that arrive after the flip persist.

#### Example
```python
client.set_allow_zeros(stream_id, True)  # opt in
client.set_allow_zeros(stream_id, False) # opt back out
```

### `client.get_allow_zeros(stream_id: str) -> bool`
Returns the current `allow_zeros` setting for the given stream. Returns `False` when the stream has no explicit metadata row, matching the implicit default applied at insert time.

## Stream Destruction

### `client.destroy_stream(stream_id: str) -> str`
Permanently removes a stream from the network.

#### Parameters
- `stream_id: str` - Stream identifier to destroy

#### Returns
- `str` - Transaction hash of the destruction

#### Example
```python
tx_hash = client.destroy_stream(market_index_stream_id)
```

## Transaction Management

### `client.wait_for_tx(tx_hash: str) -> None`
Waits for a transaction to be confirmed on-chain given its hash.

#### Parameters
- `tx_hash: str` - Transaction hash to wait for

#### Returns
- `None` - Method returns when transaction is confirmed

#### Raises
- `Exception` - If transaction fails to execute on-chain (permission errors, invalid input, logic errors)

#### Example
```python
# Deploy stream and wait for confirmation
tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
client.wait_for_tx(tx_hash)  # Wait for on-chain confirmation

# Now safe to proceed with dependent operations
client.insert_record(stream_id, {"date": timestamp, "value": 123.45})
```

### Understanding Transaction Lifecycle

**IMPORTANT:** By default, stream operations return when transactions are submitted to the mempool, NOT when they're executed on-chain. This can cause race conditions in sequential workflows.

#### Best Practices

1. **Use `wait_for_tx()` for lifecycle operations**: Always wait for deployment and destruction confirmation.

```python
# Safe deployment pattern
tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
client.wait_for_tx(tx_hash)  # Wait for confirmation

# Safe destruction pattern  
tx_hash = client.destroy_stream(stream_id)
client.wait_for_tx(tx_hash)  # Wait for confirmation
```

2. **Proper error handling**: Always wrap transaction calls in try/catch blocks.

```python
try:
    tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
    client.wait_for_tx(tx_hash)
    print("✅ Stream deployed successfully")
except Exception as e:
    print(f"❌ Deployment failed: {e}")
```

3. **Sequential workflow patterns**: For operations that must happen in order.

```python
# Safe deployment → insertion → destruction workflow
tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
client.wait_for_tx(tx_hash)
client.insert_record(stream_id, {"date": timestamp, "value": 123.45})
tx_hash = client.destroy_stream(stream_id)
client.wait_for_tx(tx_hash)
```

For a comprehensive example demonstrating these patterns, see the [Transaction Lifecycle Example](../examples/transaction_lifecycle_example/).

## Record Insertion

### `client.insert_record(stream_id: str, record: Dict[str, Union[int, float]]) -> str`
Inserts a single record into a stream.

#### Parameters
- `stream_id: str` - Target stream identifier
- `record: Dict` 
  - `date: int` - UNIX timestamp
  - `value: float` - Record value

#### Returns
- `str` - Transaction hash of the record insertion

#### Example
```python
tx_hash = client.insert_record(
    stream_id, 
    {"date": int(datetime.now().timestamp()), "value": 100.50}
)
```

### `client.insert_records(stream_id: str, records: List[Dict[str, Union[int, float]]]) -> str`
Batch inserts multiple records for efficiency.

#### Parameters
- `stream_id: str` - Target stream identifier
- `records: List[Dict]` - List of records with `date` and `value`

#### Returns
- `str` - Transaction hash of the batch insertion

#### Example
```python
tx_hash = client.insert_records(stream_id, [
    {"date": timestamp1, "value": 150.25},
    {"date": timestamp2, "value": 75.10}
])
```

### `client.batch_insert_records(batches: List[RecordBatch], wait: bool = True) -> str`
Insert multiple batches of records into different streams in a single transaction. This is the most efficient way to insert large amounts of data.

#### Parameters
- `batches: List[RecordBatch]` - List of batch objects, each containing:
  - `stream_id: str` - Target stream identifier
  - `inputs: List[Record]` - List of records with `date` and `value`
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash for all inserted records

#### Example
```python
batches = [
    {
        "stream_id": "stream1",
        "inputs": [
            {"date": timestamp1, "value": 100.0},
            {"date": timestamp2, "value": 200.0}
        ]
    },
    {
        "stream_id": "stream2", 
        "inputs": [
            {"date": timestamp1, "value": 50.0}
        ]
    }
]
tx_hash = client.batch_insert_records(batches)
```

### `BulkInserter` — high-throughput pipelined insertion

When you need to push hundreds or thousands of records from a single signer,
use `BulkInserter` instead of looping `batch_insert_records`. It caches the
nonce locally and broadcasts each chunk fire-and-forget — admission (~50ms)
becomes the rate limit instead of inclusion (~1–2s per block).

#### `BulkInserter(client, batch_size=10, max_inflight=200, max_attempts=15, catchup_backoff_seconds=15, catchup_max_attempts=20, infra_max_attempts=10, progress_log_every_n=500)`

Wraps the sdk-go `BulkInserter` (see
[`sdk-go/core/contractsapi/bulk_inserter.go`](https://github.com/trufnetwork/sdk-go/blob/main/core/contractsapi/bulk_inserter.go)).
Mirrors the cached-nonce pattern from `node/extensions/tn_attestation/extension.go`
(PR `kwilteam/node#1356`) which solves the same problem on the node side.

#### Parameters

- `client: TNClient` — must use HTTP transport (the default).
- `batch_size: int = 10` — records per `insert_records` transaction. Must be ≤ the protocol cap (currently 10).
- `max_inflight: int = 200` — broadcasts queued before draining via `WaitTx`.
- `max_attempts: int = 15` — initial attempt + retries per chunk on **non-catchup** transient errors (`invalid nonce`, `mempool full`). With the default 2 s linear backoff, this totals ~3.5 min of wait time per chunk before bubbling up. Sized so a thousand-chunk insert can ride out brief mempool congestion without bottlenecking on outer retry layers.
- `catchup_backoff_seconds: int = 15` — base backoff in seconds when the broadcast backend rejects with `node is catching up`. Actual delay per attempt is `base * (attempt + 1)`. Combined with `catchup_max_attempts=20`, the loop runs 20 attempts with 19 backoffs (the 20th attempt's failure exits without sleeping), so worst-case wait per chunk is `15+30+...+285s = 2850s ≈ 47.5 min` — comfortably long enough to ride out every catch-up event seen in production.
- `catchup_max_attempts: int = 20` — initial attempt + retries per chunk on `node is catching up` rejections. **Separate budget from `max_attempts`** because real catch-up events on a public RPC backend (sentry replaying blocks after a peer flap) routinely run minutes long; sharing one budget previously aborted multi-hour bulk loads after just 75 seconds.
- `infra_max_attempts: int = 10` — initial attempt + retries per chunk on **pre-broadcast** infra errors (KGW `no available backend`, TCP `connection refused`, DNS `no such host`). Safe to retry because the request demonstrably never reached kwild — no risk of duplicate inserts. Reuses the 2 s base linear backoff, so default totals ~90 s wait per chunk before bubbling up. Mid-request errors (EOF, connection reset, context deadline) deliberately stay fatal at the SDK layer to avoid double-broadcast at a bumped nonce; they bubble up to the caller's resume layer instead.
- `progress_log_every_n: int = 500` — emit an `INFO` log line every N chunks reporting `chunks_done / chunks_total / rows_done / elapsed_sec / chunks_per_sec / eta_sec`. Set to `0` to disable. Logs go to stderr via the Go-side logger (the gopy binding wires a `kwillog` writer to `os.Stderr` at `INFO` level), which subprocess wrappers like Prefect's `prefect.engine` capture into task logs.

#### `inserter.insert_all(batches: List[RecordBatch]) -> List[str]`

Flattens `batches` into a single record list, chunks by `batch_size`,
broadcasts each chunk pipelined, and drains every `max_inflight` plus once at
the end. Returns the tx hashes in submission order.

Records may mix stream IDs within a chunk — the inserter chunks by total record
count, not by stream.

#### Raises

`BulkInsertError` — a chunk's broadcast failed after exhausting retries, a chunk's transaction was included in a block but failed, or waiting for the transactions failed. The exception carries:

- `tx_hashes: List[str]` — tx hashes broadcast successfully before the failure
- `drain_failure: bool` — `True` when all chunks broadcast but the final `WaitTx` failed
- `failed_chunk_index: int` — index of the failing chunk (broadcast or transaction failure) or total chunks broadcast (drain failure)

Use these to recover. When `drain_failure` is `False`, the chunk failed in one
of two ways:

- Its broadcast failed. `len(tx_hashes)` equals `failed_chunk_index`, and you
  can resume from `records[failed_chunk_index * batch_size:]` after fixing the
  underlying issue.
- Its transaction was included in a block but failed, for example because the
  wallet may not write to the stream. The message carries the node's result
  code and log, `tx_hashes[failed_chunk_index]` is the failed transaction, and
  `len(tx_hashes)` is greater than `failed_chunk_index`. The hashes after it
  were broadcast but not checked and may have succeeded. Resuming from
  `failed_chunk_index` sends them again, which inserts their records a second
  time and charges the write fee again, so check each of them first and resend
  only the chunks that did not succeed.

When `drain_failure` is `True`, all hashes are in `tx_hashes` — investigate
inclusion separately (the broadcast itself succeeded).

#### Example

```python
from trufnetwork_sdk_py import TNClient, BulkInserter, BulkInsertError

client = TNClient("https://gateway.testnet.truf.network", "YOUR_PRIVATE_KEY")
inserter = BulkInserter(client)

batches = [
    {
        "stream_id": "st...",
        "inputs": [
            {"date": 1700000000, "value": 1.5},
            # ... thousands more
        ],
    },
]

try:
    tx_hashes = inserter.insert_all(batches)
    print(f"broadcast {len(tx_hashes)} transactions")
except BulkInsertError as e:
    print(f"bulk insert failed: {e}")
    print(f"  partial hashes: {len(e.tx_hashes)}")
    print(f"  failed at chunk: {e.failed_chunk_index}")
    print(f"  drain failure: {e.drain_failure}")
    # If !e.drain_failure, resume from records[e.failed_chunk_index * 10:]
```

#### Constraints

- **One BulkInserter per signer key.** The cache is per-instance; concurrent
  inserters from the same signer collide on nonces because the mempool admits
  transactions strictly in nonce order.
- **Sequential per signer, not concurrent.** Out-of-order HTTP arrival from
  one signer triggers `invalid nonce` rejections; the helper is single-threaded
  by design.
- **Different signers run in parallel.** Per-signer nonces are independent.

#### Working example

See [`examples/bulk_insert_example`](../examples/bulk_insert_example) for a
full lifecycle demo: connect → drop existing → deploy → bulk-insert → fetch +
verify → drop.

## Stream Querying

### `client.get_records(stream_id: str, **kwargs) -> List[Dict]`
Retrieves records from a stream with advanced filtering.

#### Parameters
- `stream_id: str` - Target stream
- `data_provider: Optional[str]` - Address of the stream's data provider. Defaults to the signer's own address (`client.get_current_account()`), so pass it to read a stream someone else deployed
- `date_from: Optional[int]` - Start timestamp
- `date_to: Optional[int]` - End timestamp
- `frozen_at: Optional[int]` - Timestamp for frozen state
- `base_date: Optional[int]` - Base time for relative queries

#### Returns
- `List[Dict]` - Retrieved stream records

#### Example
```python
records = client.get_records(
    stream_id,
    date_from=int(datetime.now().timestamp()) - 86400,  # Last 24 hours
    date_to=int(datetime.now().timestamp())
)
```

> **What does `get_records` actually return?**  
> • **Primitive streams** – the raw numeric values recorded at each `date`.  When you request an interval (`date_from`/`date_to`) the function also injects the **last value _before_ the range** so that charts can be plotted without breaks.  
> • **Composed streams** – a synthetic value calculated on-the-fly by recursively aggregating the weighted values of *all* child primitives for every point in time.  The same gap-filling logic is applied so you always get a continuous series.  
> All permission checks (`read`, `compose`) are enforced server-side – if you don't have access the call fails with an explicit error.

### `client.get_first_record(stream_id: str, **kwargs) -> StreamRecord | None`
Get the first record of a stream after a given date. Supports cache-aware responses.

#### Parameters
- `stream_id: str` - Target stream
- `data_provider: Optional[str]` - Address of the stream's data provider. Defaults to the signer's own address (`client.get_current_account()`), so pass it to read a stream someone else deployed
- `after_date: Optional[int]` - Find first record after this timestamp
- `frozen_at: Optional[int]` - Timestamp for frozen state
- `use_cache: Optional[bool]` - Enable cache-aware response format

#### Returns
- `StreamRecord | None` or `CacheAwareResponse[StreamRecord | None]` - First record found, or cache-aware response if `use_cache` is specified

#### Example
```python
# Legacy format (deprecated)
first_record = client.get_first_record(stream_id, after_date=timestamp)

# Cache-aware format
response = client.get_first_record(stream_id, after_date=timestamp, use_cache=True)
print(f"Record: {response.data}, Cache hit: {response.cache.hit}")
```

### `client.get_type(stream_id: str, data_provider: Optional[str] = None) -> str`
Get the type of a stream (primitive or composed).

#### Parameters
- `stream_id: str` - Stream identifier
- `data_provider: Optional[str]` - Address of the stream's data provider. Defaults to the signer's own address (`client.get_current_account()`), so pass it to read a stream someone else deployed

#### Returns
- `str` - Stream type ("primitive" or "composed")

#### Example
```python
stream_type = client.get_type(stream_id)
print(f"Stream type: {stream_type}")
```

### `client.get_index(stream_id: str, **kwargs) -> List[Dict]`
Returns a **rebased index** of the stream where the value at `base_date` (defaults to the metadata key `default_base_time`) is normalised to **100**.

Mathematically:

```
index(t) = 100 × value(t) / value(baseDate)
```

`get_index` supports the same filtering arguments as `get_records` (`date_from`, `date_to`, `frozen_at`, etc.) and applies *exactly* the same gap-filling and permission rules – the only difference is the final normalisation step.

Typical use-cases include CPI or stock-index style charts where you want to visualise growth relative to a fixed point in time.

#### Additional Parameters
- `data_provider: Optional[str]` - Address of the stream's data provider. As in `get_records`, it defaults to the signer's own address (`client.get_current_account()`), so pass it to read a stream someone else deployed.
- `base_date: Optional[int]` – Unix timestamp to use as the rebasing point.  If omitted the server falls back to the stream's `default_base_time` metadata or, if that is missing, the first ever record.

#### Example
```python
indexed = client.get_index(
    stream_id,
    date_from=int(datetime.now().timestamp()) - 31_536_000,  # Last 12 months
    date_to=int(datetime.now().timestamp()),
    base_date=int(datetime.now().timestamp()) - 31_536_000    # Re-base 1y ago
)
```

### `client.get_index_change(stream_id: str, time_interval: int, **kwargs) -> List[Dict]`
Computes the **percentage change** of the **index** over a fixed time interval.  Internally the SDK:
1. Calls `get_index` to obtain the rebased series.
2. For every returned row at timestamp `t`, finds the closest index value *at or before* `t – time_interval`.
3. Emits the delta expressed in percent.

Formula:

```
Δindex(t) = ( index(t) − index(t − Δ) ) / index(t − Δ) × 100
```
where `Δ = time_interval` (seconds).

Only rows for which a matching *previous* value exists **and is non-zero** are returned, ensuring the output is well-defined.

#### Required Parameter
- `time_interval: int` – Interval in **seconds** used for the delta computation.  Common values: 86 400 (day-over-day), 31 536 000 (year-over-year).

#### Example – Year-on-Year (%) change
```python
yoy = client.get_index_change(
    stream_id,
    time_interval=31_536_000,             # 365 days
    date_from=int(datetime.now().timestamp()) - 31_536_000 * 2,  # Two years of data
    date_to=int(datetime.now().timestamp())
)
```

## Stream Management

### `client.list_streams(limit: Optional[int] = None, offset: Optional[int] = None, data_provider: Optional[str] = None, order_by: Optional[str] = None, block_height: Optional[int] = 0) -> List[Dict[str, Any]]`
List all streams associated with the client account.

#### Parameters
- `limit: Optional[int]` - Maximum number of results to return
- `offset: Optional[int]` - Number of records to skip for pagination
- `data_provider: Optional[str]` - Filter by specific data provider
- `order_by: Optional[str]` - Sort order for results
- `block_height: Optional[int]` - Query at specific block height (default: 0)

#### Returns
- `List[Dict[str, Any]]` - List of stream information dictionaries

#### Example
```python
streams = client.list_streams(limit=10, offset=0)
for stream in streams:
    print(f"Stream ID: {stream['stream_id']}, Type: {stream['stream_type']}")
```

### `client.get_current_account() -> str`
Get the current account address associated with this client.

#### Returns
- `str` - The hex-encoded address of the current account

#### Example
```python
account_address = client.get_current_account()
print(f"Current account: {account_address}")
```

### `client.batch_deploy_streams(definitions: List[StreamDefinitionInput], wait: bool = True) -> str`
Deploy multiple streams (primitive and composed) in a single transaction.

#### Parameters
- `definitions: List[StreamDefinitionInput]` - List of stream definitions, each containing:
  - `stream_id: str` - Unique stream identifier
  - `stream_type: str` - Stream type ("primitive" or "composed")
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash of the batch deployment

#### Example
```python
definitions = [
    {"stream_id": "stream1", "stream_type": "primitive"},
    {"stream_id": "stream2", "stream_type": "composed"}
]
tx_hash = client.batch_deploy_streams(definitions)
```

### `client.batch_stream_exists(locators: List[StreamLocatorInput]) -> List[StreamExistsResult]`
Check for the existence of multiple streams.

#### Parameters
- `locators: List[StreamLocatorInput]` - List of stream locators, each containing:
  - `stream_id: str` - Stream identifier
  - `data_provider: str` - Data provider address

#### Returns
- `List[StreamExistsResult]` - List of existence results, each containing:
  - `stream_id: str` - Stream identifier
  - `data_provider: str` - Data provider address
  - `exists: bool` - Whether the stream exists

#### Example
```python
locators = [
    {"stream_id": "stream1", "data_provider": "0x123..."},
    {"stream_id": "stream2", "data_provider": "0x456..."}
]
results = client.batch_stream_exists(locators)
for result in results:
    print(f"Stream {result['stream_id']} exists: {result['exists']}")
```

### `client.batch_filter_streams_by_existence(locators: List[StreamLocatorInput], return_existing: bool) -> List[StreamLocatorInput]`
Filters a list of streams based on their existence.

#### Parameters
- `locators: List[StreamLocatorInput]` - List of stream locators to filter
- `return_existing: bool` - If True, returns existing streams; if False, returns non-existing streams

#### Returns
- `List[StreamLocatorInput]` - Filtered list of stream locators

#### Example
```python
locators = [
    {"stream_id": "stream1", "data_provider": "0x123..."},
    {"stream_id": "stream2", "data_provider": "0x456..."}
]
existing_streams = client.batch_filter_streams_by_existence(locators, return_existing=True)
```

## Composition Management

### `client.set_taxonomy(stream_id: str, child_streams: Dict[str, float], start_date: Optional[int] = None) -> str`
Configures stream composition and weight distribution.

#### Parameters
- `stream_id: str` - Composed stream identifier
- `child_streams: Dict[str, float]` - Mapping of child stream IDs to their weights
- `start_date: Optional[int]` - Effective date for taxonomy

#### Returns
- `str` - Transaction hash of taxonomy configuration

#### Example
```python
tx_hash = client.set_taxonomy(
    composed_stream_id,
    {
        stock_stream: 0.6,      # 60% weight
        commodity_stream: 0.4   # 40% weight
    },
    start_date=int(datetime.now().timestamp())
)
```

### `client.describe_taxonomy(stream_id: str, latest_version: bool = True) -> TaxonomyDetails | None` 🔍
Get taxonomy structure of a composed stream. This is the primary method for discovering how composed streams aggregate their child streams and understanding composition relationships.

#### Parameters
- `stream_id: str` - Composed stream identifier
- `latest_version: bool` - If True, returns only the latest version of the taxonomy (default: True)

#### Returns
- `TaxonomyDetails | None` - Taxonomy details containing:
  - `stream_id: str` - The composed stream identifier
  - `child_streams: List[TaxonomyDefinition]` - List of child stream definitions with weights
  - `created_at: int` - Creation timestamp

#### Example
```python
# Get taxonomy information for a composed stream
taxonomy = client.describe_taxonomy(composed_stream_id)
if taxonomy:
    print(f"Stream: {taxonomy['stream_id']}")
    total_weight = 0
    for child in taxonomy['child_streams']:
        print(f"  Child: {child.stream['stream_id']}, Weight: {child.weight}")
        total_weight += child.weight
    print(f"Total weight: {total_weight}")
else:
    print("No taxonomy found for this stream")

# Example: Validate taxonomy weights sum to 1.0
if taxonomy:
    weights = [child.weight for child in taxonomy['child_streams']]
    total_weight = sum(weights)
    if abs(total_weight - 1.0) > 0.001:  # Allow small floating point differences
        print(f"Warning: Weights don't sum to 1.0 (actual: {total_weight})")
```

### `client.allow_compose_stream(stream_id: str, wait: bool = True) -> str`
Allows streams to use this stream as child, if composing is private.

#### Parameters
- `stream_id: str` - Stream identifier
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash

#### Example
```python
tx_hash = client.allow_compose_stream(stream_id)
```

### `client.disable_compose_stream(stream_id: str, wait: bool = True) -> str`
Disable streams from using this stream as child.

#### Parameters
- `stream_id: str` - Stream identifier
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash

#### Example
```python
tx_hash = client.disable_compose_stream(stream_id)
```

## Role Management

> Only wallets with manager privileges (e.g. `system:network_writers_manager`) can grant or revoke roles. Regular users should request access from the TRUF.NETWORK team.

### `client.grant_role(owner: str, role_name: str, wallets: List[str]) -> str`
Grants a specified role to a list of wallet addresses.

#### Parameters
- `owner: str` - The owner of the role (e.g., 'system' or an Ethereum address).
- `role_name: str` - The name of the role to grant.
- `wallets: List[str]` - A list of wallet addresses to grant the role to.

#### Returns
- `str` - Transaction hash of the role grant operation.

#### Example
```python
# Grant the system:network_writer role to a specific wallet
tx_hash = client.grant_role(
    "system",
    "network_writer",
    ["0xAbC...123"]
)
```

### `client.revoke_role(owner: str, role_name: str, wallets: List[str]) -> str`
Revokes a specified role from a list of wallet addresses.

#### Parameters
- `owner: str` - The owner of the role.
- `role_name: str` - The name of the role to revoke.
- `wallets: List[str]` - A list of wallet addresses from which to revoke the role.

#### Returns
- `str` - Transaction hash of the role revocation operation.

#### Example
```python
tx_hash = client.revoke_role(
    "system",
    "network_writer",
    ["0xAbC...123"]
)
```

### `client.are_members_of(owner: str, role_name: str, wallets: List[str]) -> List[Dict]`
Checks if a list of wallets are members of a specific role.

#### Parameters
- `owner: str` - The owner of the role to check against.
- `role_name: str` - The name of the role.
- `wallets: List[str]` - A list of wallet addresses to check.

#### Returns
- `List[Dict]` - A list of objects, each containing:
  - `wallet: str` - The wallet address checked.
  - `is_member: bool` - True if the wallet is a member, false otherwise.

#### Example
```python
wallets_to_check = ["0xAbC...123", "0xDeF...456"]
membership_status = client.are_members_of(
    "system",
    "network_writer",
    wallets_to_check
)
# Example output:
# [
#   {'wallet': '0xabc...123', 'is_member': True},
#   {'wallet': '0xdef...456', 'is_member': False}
# ]
```

### `client.list_role_members(owner: str, role_name: str, limit: Optional[int] = None, offset: Optional[int] = None) -> List[RoleMember]`
Lists the members of a role with optional pagination.

#### Parameters
- `owner: str` - The owner namespace of the role (e.g., 'system')
- `role_name: str` - The role to list members for  
- `limit: Optional[int]` - Maximum number of results to return
- `offset: Optional[int]` - Number of records to skip for pagination

#### Returns
- `List[RoleMember]` - List of role member dictionaries containing:
  - `wallet: str` - The wallet address
  - `granted_at: int` - Unix timestamp when role was granted
  - `granted_by: str` - Address that granted the role

#### Example
```python
members = client.list_role_members("system", "network_writer", limit=10)
for member in members:
    print(f"Wallet: {member['wallet']}, Granted: {member['granted_at']}")
```

## Visibility and Permissions

### System vs. User Roles

| Role Namespace | Example | Who can create/manage | Typical purpose |
|----------------|---------|-----------------------|-----------------|
| `system:`      | `system:network_writer` | Core protocol maintainers | Gate the node's admin actions (e.g. `create_data_provider`, the settlement and LP rewards config). Creating streams and requesting attestations need no role |
| `<wallet>:`    | `0x1234…abcd:pro_subscribers` | The wallet prefix (owner) | Business-specific read/write groups |

> Tip: You can list all roles owned by a wallet with `client.list_role_members(owner, role_name)`.

### `client.set_read_visibility(stream_id: str, visibility: str) -> str`
Controls stream read access.

#### Parameters
- `stream_id: str` - Stream identifier
- `visibility: str` - "public" or "private"

#### Example
```python
client.set_read_visibility(stream_id, "private")
```

### `client.allow_read_wallet(stream_id: str, wallet_address: str, wait: bool = True) -> str`
Grants read permissions to specific wallets.

#### Parameters
- `stream_id: str` - Stream identifier
- `wallet_address: str` - Ethereum wallet address
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash

#### Example
```python
tx_hash = client.allow_read_wallet(stream_id, "0x1234...")
```

### `client.disable_read_wallet(stream_id: str, wallet_address: str, wait: bool = True) -> str`
Disables a wallet from reading the stream.

#### Parameters
- `stream_id: str` - Stream identifier
- `wallet_address: str` - Ethereum wallet address
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash

#### Example
```python
tx_hash = client.disable_read_wallet(stream_id, "0x1234...")
```

### `client.get_read_visibility(stream_id: str) -> str`
Gets the read visibility of the stream.

#### Parameters
- `stream_id: str` - Stream identifier

#### Returns
- `str` - Visibility setting ("public" or "private")

#### Example
```python
visibility = client.get_read_visibility(stream_id)
print(f"Read visibility: {visibility}")
```

### `client.set_compose_visibility(stream_id: str, visibility: str, wait: bool = True) -> str`
Sets the compose visibility of the stream.

#### Parameters
- `stream_id: str` - Stream identifier
- `visibility: str` - Visibility setting ("public" or "private")
- `wait: bool` - Whether to wait for transaction confirmation (default: True)

#### Returns
- `str` - Transaction hash

#### Example
```python
tx_hash = client.set_compose_visibility(stream_id, "private")
```

### `client.get_compose_visibility(stream_id: str) -> str`
Gets the compose visibility of the stream.

#### Parameters
- `stream_id: str` - Stream identifier

#### Returns
- `str` - Visibility setting ("public" or "private")

#### Example
```python
visibility = client.get_compose_visibility(stream_id)
print(f"Compose visibility: {visibility}")
```

### `client.get_allowed_read_wallets(stream_id: str) -> List[str]`
Gets the wallets allowed to read the stream, if read stream is private.

#### Parameters
- `stream_id: str` - Stream identifier

#### Returns
- `List[str]` - List of allowed wallet addresses

#### Example
```python
allowed_wallets = client.get_allowed_read_wallets(stream_id)
print(f"Allowed read wallets: {allowed_wallets}")
```

### `client.get_allowed_compose_streams(stream_id: str) -> List[str]`
Gets the streams allowed to compose this stream, if compose stream is private.

#### Parameters
- `stream_id: str` - Stream identifier

#### Returns
- `List[str]` - List of allowed stream identifiers

#### Example
```python
allowed_streams = client.get_allowed_compose_streams(stream_id)
print(f"Allowed compose streams: {allowed_streams}")
```

## Transaction Handling

### `client.wait_for_tx(tx_hash: str) -> None`
Waits for transaction confirmation.

#### Parameters
- `tx_hash: str` - Transaction hash to wait for

#### Example
```python
client.wait_for_tx(tx_hash)
```

## Transaction Ledger

The transaction ledger provides comprehensive querying capabilities for transaction history, fees, and distributions. This is useful for auditing, analytics, and tracking transaction costs.

### `client.get_transaction_event(tx_id: str) -> TransactionEvent`
Retrieves detailed information about a specific transaction by its hash.

#### Parameters
- `tx_id: str` - Transaction hash (with or without 0x prefix)

#### Returns
- `TransactionEvent` - Dictionary containing:
  - `tx_id: str` - Transaction hash (normalized with 0x prefix)
  - `block_height: int` - Block height when transaction was included
  - `method: str` - Method name (e.g., "deployStream", "insertRecords")
  - `caller: str` - Ethereum address of the caller
  - `fee_amount: str` - Fee amount in wei as a string (for precision)
  - `fee_recipient: str | None` - Primary fee recipient address (if any)
  - `metadata: str | None` - Optional metadata JSON
  - `fee_distributions: List[FeeDistribution]` - List of fee distribution details
    - Each distribution has: `recipient: str`, `amount: str`

#### Raises
- `ValueError` - If tx_id is empty
- `Exception` - If transaction not found or query fails

#### Example
```python
from trufnetwork_sdk_py.client import TNClient

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

# Get transaction details
tx_event = client.get_transaction_event("0xabcdef123456...")

print(f"Method: {tx_event['method']}")
print(f"Caller: {tx_event['caller']}")
print(f"Fee: {tx_event['fee_amount']} wei")
print(f"Block: {tx_event['block_height']}")

# Check fee distributions
for dist in tx_event['fee_distributions']:
    print(f"  → {dist['recipient']}: {dist['amount']} wei")
```

### `client.list_transaction_fees(wallet: str, mode: str = "paid", limit: int | None = None, offset: int | None = None) -> List[TransactionFeeEntry]`
Lists transactions filtered by wallet address and mode, with pagination support.

#### Parameters
- `wallet: str` - Ethereum address to query (required)
- `mode: str` - Filter mode (default: "paid")
  - `"paid"` - Fees paid by this wallet (as transaction caller)
  - `"received"` - Fees received by this wallet (as fee recipient)
  - `"both"` - All transactions involving this wallet
- `limit: int | None` - Maximum results to return (default: 20, max: 1000)
- `offset: int | None` - Pagination offset (default: 0)

#### Returns
- `List[TransactionFeeEntry]` - List of transaction entries, each containing:
  - `tx_id: str` - Transaction hash
  - `block_height: int` - Block height
  - `method: str` - Method name
  - `caller: str` - Transaction caller address
  - `total_fee: str` - Total fee amount in wei
  - `fee_recipient: str | None` - Primary fee recipient (if any)
  - `metadata: str | None` - Optional metadata
  - `distribution_sequence: int` - Sequence number of this distribution
  - `distribution_recipient: str | None` - Specific distribution recipient
  - `distribution_amount: str | None` - Specific distribution amount

> **Note**: Returns one row per fee distribution. A transaction with multiple distributions will appear multiple times with different `distribution_sequence` values.

#### Raises
- `ValueError` - If wallet is empty, mode is invalid, or pagination parameters are invalid

#### Example: Basic Usage
```python
from trufnetwork_sdk_py.client import TNClient

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")
wallet = client.get_current_account()

# List fees paid by this wallet
entries = client.list_transaction_fees(
    wallet=wallet,
    mode="paid",
    limit=10
)

for entry in entries:
    print(f"{entry['method']}: {entry['total_fee']} wei at block {entry['block_height']}")
```

#### Example: Pagination
```python
# Get first page (records 1-20)
page1 = client.list_transaction_fees(wallet=wallet, limit=20, offset=0)

# Get second page (records 21-40)
page2 = client.list_transaction_fees(wallet=wallet, limit=20, offset=20)

# Get all transactions (up to max 1000)
all_entries = client.list_transaction_fees(wallet=wallet, limit=1000)
```

#### Example: Fees Received
```python
# Check if this wallet has received any fee distributions
received = client.list_transaction_fees(
    wallet=wallet,
    mode="received",
    limit=50
)

if received:
    print(f"This wallet has received fees from {len(received)} distributions")
    total = sum(int(e['distribution_amount'] or '0') for e in received)
    print(f"Total received: {total} wei")
```

#### Example: All Transactions
```python
# Get both paid and received transactions
all_txs = client.list_transaction_fees(
    wallet=wallet,
    mode="both",
    limit=100
)

paid_count = sum(1 for e in all_txs if e['caller'].lower() == wallet.lower())
received_count = sum(1 for e in all_txs if e['distribution_recipient'] and
                     e['distribution_recipient'].lower() == wallet.lower())

print(f"Paid {paid_count} transaction fees")
print(f"Received {received_count} fee distributions")
```

### `client.get_history(bridge_identifier: str, wallet_address: str, limit: int = 20, offset: int = 0) -> List[BridgeHistory]`
Retrieves the transaction history for a wallet on a specific bridge.

#### Parameters
- `bridge_identifier: str` - The name of the bridge instance (e.g., "hoodi_tt2")
- `wallet_address: str` - The wallet address to query
- `limit: int` - Max number of records to return (default: 20)
- `offset: int` - Number of records to skip (default: 0)

#### Returns
- `List[BridgeHistory]` - List of history records

#### Example
```python
history = client.get_history(
    bridge_identifier="hoodi_tt2",
    wallet_address="0x..."
)

for rec in history:
    print(f"{rec['type']} - Amount: {rec['amount']}")
```

#### `BridgeHistory` (TypedDict)

Dictionary representing a transaction history record.

```python
class BridgeHistory(TypedDict):
    type: str                # "deposit" or "withdrawal"
    amount: str              # NUMERIC(78,0) as string
    from_address: str | None # Sender address (if available)
    to_address: str | None   # Recipient address
    internal_tx_hash: str | None # Kwil TX hash (base64)
    external_tx_hash: str | None # Ethereum TX hash (base64)
    status: str              # "completed", "claimed", "pending_epoch"
    block_height: int        # Kwil block height
    block_timestamp: int     # Kwil block timestamp
    external_block_height: int | None # Ethereum block height
```

### Transaction Ledger Use Cases

**Auditing**: Track all fees paid and received by your wallets
```python
# Audit monthly spending
wallet = "0x1234..."
monthly_fees = client.list_transaction_fees(wallet, mode="paid", limit=1000)
total_spent = sum(int(e['total_fee']) for e in monthly_fees)
print(f"Total fees paid: {total_spent / 1e18:.4f} TRUF")
```

**Analytics**: Analyze transaction patterns
```python
# Count transactions by method
from collections import Counter
entries = client.list_transaction_fees(wallet, mode="paid", limit=500)
methods = Counter(e['method'] for e in entries)
print(f"Most common operations: {methods.most_common(5)}")
```

**Fee Distribution Tracking**: Monitor where fees go
```python
# Track fee recipients
tx_event = client.get_transaction_event(tx_hash)
if tx_event['fee_distributions']:
    print("Fee distribution breakdown:")
    for dist in tx_event['fee_distributions']:
        percentage = (int(dist['amount']) / int(tx_event['fee_amount'])) * 100
        print(f"  {dist['recipient']}: {percentage:.1f}%")
```

## Performance Recommendations
- Use `batch_insert_records` for multiple records to one or more streams to reduce network overhead and transaction costs.
- Handle errors with specific exception handling to build robust applications.

## SDK Compatibility
- Minimum Python Version: 3.12

## Custom Procedure Calls

### `client.call_procedure(procedure: str, args: List[Any]) -> Dict`
Invokes a **read-only stored procedure** (sometimes referred to as a _custom procedure_) that is deployed on the TRUF.NETWORK gateway.  This is useful for aggregations, analytics, or any bespoke SQL logic that cannot be expressed via the higher-level SDK helpers.

#### Parameters
- `procedure: str` – The name of the stored procedure to execute.
- `args: List[Any]` – A list of positional arguments that will be forwarded as-is to the procedure.  Use `None` for optional parameters you wish to skip.

#### Returns
- `Dict` – A dictionary with the keys:
  - `column_names: List[str]` – Names of the returned columns.
  - `values: List[List[Any]]` – Row-major 2-D array containing the result set.

#### Example
```python
from datetime import datetime, timezone, timedelta
from trufnetwork_sdk_py.client import TNClient

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

# Call a 5-argument read-only procedure
one_week_ago = int((datetime.now(timezone.utc) - timedelta(days=7)).timestamp())
now = int(datetime.now(timezone.utc).timestamp())
time_interval = 31_536_000  # 1 year in seconds

args = [one_week_ago, now, None, None, time_interval]
result = client.call_procedure("get_divergence_index_change", args)

print("Columns:", result["column_names"])
for row in result["values"]:
    print(row)
```

> **Note**
> `call_procedure` is *read-only* and therefore free of on-chain gas costs.  For state-changing procedures, use `client.execute_procedure` which returns a transaction hash.

## Order Book Operations

The Order Book API provides functionality for binary prediction markets. Markets are automatically settled based on real-world data from trusted data providers.

### Market Creation

#### `client.create_price_above_threshold_market(...) -> str`
Create a binary prediction market that settles TRUE if the stream value exceeds the threshold.

**Parameters:**
- `data_provider: str` - 0x-prefixed Ethereum address of the data provider
- `stream_id: str` - 32-character stream ID
- `timestamp: int` - Unix timestamp to check the value at
- `threshold: str` - Threshold value as decimal string (e.g., "100000")
- `bridge: str` - Bridge namespace (`hoodi_tt2`)
- `settle_time: int` - Unix timestamp when market can be settled
- `max_spread: int` - Maximum spread for LP rewards (1-50 cents)
- `min_order_size: int` - Stored with the market and not enforced on orders (must be at least 1)
- `frozen_at: int | None` - Optional Unix timestamp to freeze the value lookup
- `wait: bool` - If True, wait for transaction confirmation (default: True)

**Returns:** Transaction hash

**Example:**
```python
from datetime import datetime, timezone, timedelta

# Create market: "Will BTC be above $100,000?"
settle_time = int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())

tx_hash = client.create_price_above_threshold_market(
    data_provider="0xe5252596672cd0208a881bdb67c9df429916ba92",
    stream_id="st9bc3cf61c3a88aa17f4ea5f1bad7b2",
    timestamp=settle_time,
    threshold="100000",
    bridge="hoodi_tt2",
    settle_time=settle_time,
    max_spread=10,
    min_order_size=1_000_000_000_000_000_000,  # stored with the market, not enforced on orders
)
```

#### `client.create_price_below_threshold_market(...) -> str`
Create a binary prediction market that settles TRUE if the stream value is below the threshold.

**Parameters:** Same as `create_price_above_threshold_market`

**Example:**
```python
# Create market: "Will unemployment drop below 4%?"
tx_hash = client.create_price_below_threshold_market(
    data_provider="0x...",
    stream_id="st_unemployment_rate_000000000",
    timestamp=settle_time,
    threshold="4.0",
    bridge="hoodi_tt2",
    settle_time=settle_time,
    max_spread=10,
    min_order_size=1_000_000_000_000_000_000,
)
```

#### `client.create_value_in_range_market(...) -> str`
Create a binary prediction market that settles TRUE if the stream value is within the specified range.

**Additional Parameters:**
- `min_value: str` - Minimum value (inclusive) as decimal string
- `max_value: str` - Maximum value (inclusive) as decimal string

**Example:**
```python
# Create market: "Will BTC stay between $90k-$110k?"
tx_hash = client.create_value_in_range_market(
    data_provider="0x...",
    stream_id="st9bc3cf61c3a88aa17f4ea5f1bad7b2",
    timestamp=settle_time,
    min_value="90000",
    max_value="110000",
    bridge="hoodi_tt2",
    settle_time=settle_time,
    max_spread=10,
    min_order_size=1_000_000_000_000_000_000,
)
```

#### `client.create_index_change_in_range_market(...) -> str`
Create a binary prediction market that settles TRUE if the stream's **percentage change** over
`time_interval` falls in `[min_change, max_change)` at the timestamp.

Unlike the other binary markets, this one strikes on how far a stream moved rather than on the
level it published, so the bounds are in percent. That is what lets a market ask about an
inflation *rate* while reading a stream that publishes an index *level*.

**Parameters:**
- `data_provider: str` - 0x-prefixed Ethereum address of the data provider
- `stream_id: str` - 32-character stream ID
- `timestamp: int` - Unix timestamp to measure the change at
- `time_interval: int` - Seconds to look back for the comparison value (`31536000` for year-over-year)
- `bridge: str` - Bridge namespace (`hoodi_tt2`)
- `settle_time: int` - Unix timestamp when market can be settled
- `max_spread: int` - Maximum spread for LP rewards (1-50 cents)
- `min_order_size: int` - Stored with the market and not enforced on orders (must be at least 1)
- `min_change: str | None` - Lower bound in percent, inclusive. `None` strikes an open tail
- `max_change: str | None` - Upper bound in percent, exclusive. `None` strikes an open tail
- `base_time: int | None` - Optional index base date
- `frozen_at: int | None` - Optional Unix timestamp to freeze the value lookup
- `wait: bool` - If True, wait for transaction confirmation (default: True)

**Returns:** Transaction hash

Bounds are **half-open**, so a change landing exactly on a boundary belongs to the bucket above it.
That is what lets a set of buckets tile the number line without two of them settling TRUE. Passing
`None` for both bounds is rejected — it would be every outcome at once.

**Example:**
```python
# "Where will year-over-year inflation land?" — five buckets over one settle time.
# The outer two are struck with an open tail; only one of the five can settle TRUE.
YEAR = 31_536_000
buckets = [
    (None, "1.5"),    # below 1.5%
    ("1.5", "2.0"),
    ("2.0", "2.5"),
    ("2.5", "3.0"),
    ("3.0", None),    # 3% and up
]

for min_change, max_change in buckets:
    client.create_index_change_in_range_market(
        data_provider="0x4710a8d8f0d845da110086812a32de6d90d7ff5c",
        stream_id="stcpiyoy000000000000000000000000",
        timestamp=settle_time,
        time_interval=YEAR,
        bridge="hoodi_tt2",
        settle_time=settle_time,
        max_spread=10,
        min_order_size=1_000_000_000_000_000_000,
        min_change=min_change,
        max_change=max_change,
    )
```

#### `TNClient.build_index_change_in_range_query_components(...) -> bytes`
Build the query components for an index-change market without submitting anything — useful for
computing a market's identity, or for decoding it back with `decode_market_data`.

`encode_action_args` cannot express this action's arguments. It takes JSON, where a bound is either
a string (encoded as TEXT rather than `NUMERIC(36,18)`) or a float (which loses digits at 18 decimal
places), and a JSON null cannot say which of the two bounds is the open one.

**Parameters:** `data_provider`, `stream_id`, `timestamp`, `time_interval`, and the optional
`min_change`, `max_change`, `base_time`, `frozen_at` — same meanings as above.

**Example:**
```python
qc = TNClient.build_index_change_in_range_query_components(
    "0x4710a8d8f0d845da110086812a32de6d90d7ff5c",
    "stcpiyoy000000000000000000000000",
    timestamp=1735689600,
    time_interval=31_536_000,
    min_change="2",
    max_change="3",
)
decoded = TNClient.decode_market_data(qc)
decoded["type"]        # 'change_between'
decoded["thresholds"]  # ['2.000000000000000000', '3.000000000000000000']
```

An open tail decodes as an **empty string holding its slot**, not as a shorter list:

```python
qc = TNClient.build_index_change_in_range_query_components(
    "0x4710...", "stcpiyoy000000000000000000000000",
    timestamp=1735689600, time_interval=31_536_000, max_change="1.5",
)
TNClient.decode_market_data(qc)["thresholds"]  # ['', '1.500000000000000000']
```

Dropping the empty entry would slide the surviving bound into the other position and turn
"below 1.5%" into "1.5% and up".

### Outcome Markets

Requires node v2.6.8 (migration 063).

A market on an outcome action (ids 13 to 16) always ends. Each action answers YES, NO or INVALID.
When the print the market waits for has not arrived by block time `timestamp + window`, the
market settles INVALID and is **refunded**: every YES and NO share is paid $0.50, every open bid
is refunded at its locked price, and no fee is taken.

| ID | Action | Args, in order | YES when |
|----|--------|----------------|----------|
| 13 | `index_change_in_range_v2` | data_provider, stream_id, timestamp, window, tolerance, time_interval, min_change, max_change | `min_change <= change % < max_change` |
| 14 | `price_above_threshold_v2` | data_provider, stream_id, timestamp, window, tolerance, threshold | `value > threshold` |
| 15 | `price_below_threshold_v2` | data_provider, stream_id, timestamp, window, tolerance, threshold | `value < threshold` |
| 16 | `value_in_range_v2` | data_provider, stream_id, timestamp, window, tolerance, min_value, max_value | `min_value <= value < max_value` |

These actions take no `frozen_at` and no `base_time`. `None` for a bound of 13 or 16 is an open
tail; `None` for both is refused. Unlike `value_in_range` (id 8), the range of
`value_in_range_v2` is half-open, so a set of buckets tiles the line and exactly one settles YES.

Which records are read:

- 14, 15 and 16 read the latest record stamped in `[timestamp - tolerance, timestamp]`.
- 13 reads the first record stamped in `[timestamp, timestamp + tolerance]` as the current value,
  and the record nearest `current - time_interval`, at most `tolerance` away, as the prior. A
  zero prior is INVALID.
- With no record, a capture keeps waiting until block time `timestamp + window`, then answers
  INVALID.
- Only primitive streams can be read; `create_market` refuses a composed stream.

**Bounds.** sdk-go checks the query inputs against the node's bounds, never stricter ones, and
raises `RuntimeError` when one fails. The Python layer itself only refuses `""` for a bound (use
`None`), both bounds `None`, and a missing threshold, with `ValueError`.

| Input | Rule |
|-------|------|
| `data_provider` | `0x` (or `0X`) and 40 hex characters; lowercased in the args |
| `stream_id` | exactly 32 characters |
| `timestamp` | `>= 0`. The node also refuses one more than 10 years past the block time |
| `window` | `0 < window <= OUTCOME_MAX_SPAN_SECONDS` (315360000, 10 years) |
| `tolerance` | `0 <= tolerance <= OUTCOME_MAX_TOLERANCE_SECONDS` (3888000, 45 days), and `window >= tolerance` |
| `time_interval` (13) | `0 < time_interval <= OUTCOME_MAX_SPAN_SECONDS` and `2 * tolerance < time_interval` |
| `threshold` (14, 15) | required, a number; `NaN` is refused |
| bounds (13, 16) | not both `None`; `NaN` is refused; `min < max`, compared as NUMERIC(36,18), so `"2.0"` and `"2"` are equal |

**Defaults.**

| Series | Actions | `timestamp` | `tolerance` | `window` | `time_interval` |
|--------|---------|-------------|-------------|----------|-----------------|
| Month-start series (CPI, PCE), year over year | 13 | the data month start | 172800 (2 days) | 7776000 (90 days) | 31536000 |
| Daily ladders | 14 to 16 | the market's reference time | 86400 (1 day) | 259200 (3 days) | |
| EPS level markets | 14 to 16 | after the stamp (the settle time) | 1728000 (20 days) | 1728000 | |

Strike every bucket of a ladder with `value_in_range_v2`, the two outer ones with open tails. A
top bucket on `price_above_threshold_v2` would pay nothing when the value lands exactly on its
strike: the bucket below it stops short of the strike, and the top one needs a value above it.

#### `client.create_index_change_in_range_v2_market(...) -> str`
#### `client.create_price_above_threshold_v2_market(...) -> str`
#### `client.create_price_below_threshold_v2_market(...) -> str`
#### `client.create_value_in_range_v2_market(...) -> str`

**Parameters:**
- `data_provider: str`, `stream_id: str` - the stream to read (a primitive stream)
- `timestamp: int`, `window: int`, `tolerance: int` - see above, in seconds
- `time_interval: int` - 13 only
- `threshold: str` - 14 and 15 only, a decimal string
- `min_change: str | None`, `max_change: str | None` - 13 only; `None` is an open tail
- `min_value: str | None`, `max_value: str | None` - 16 only; `None` is an open tail
- `bridge: str`, `settle_time: int`, `max_spread: int`, `min_order_size: int` - as for the other
  create helpers
- `wait: bool` - If True, wait for transaction confirmation (default: True)

**Returns:** Transaction hash

**Example:** a daily BTC ladder, one bucket per band, open at both ends.

```python
edges = ["95000", "100000", "105000"]
strikes = [(None, edges[0])] + list(zip(edges, edges[1:])) + [(edges[-1], None)]

for min_value, max_value in strikes:
    client.create_value_in_range_v2_market(
        data_provider="0x4710a8d8f0d845da110086812a32de6d90d7ff5c",
        stream_id="stbtcusd000000000000000000000000",
        timestamp=reference_time,   # the moment the ladder asks about
        window=259200,
        tolerance=86400,
        bridge="eth_usdc",
        settle_time=reference_time + 86400,
        max_spread=5,
        min_order_size=20,
        min_value=min_value,        # None: open below
        max_value=max_value,        # None: open above
    )
```

**Example:** a year-over-year CPI bucket on the month-start defaults.

```python
client.create_index_change_in_range_v2_market(
    data_provider="0x4710a8d8f0d845da110086812a32de6d90d7ff5c",
    stream_id="stcpiyoy000000000000000000000000",
    timestamp=data_month_start,
    window=7776000,
    tolerance=172800,
    time_interval=31536000,
    bridge="eth_usdc",
    settle_time=print_due + 86400,  # after the month's print is due
    max_spread=5,
    min_order_size=20,
    min_change="2",
    max_change="3",
)
```

#### `TNClient.build_*_v2_query_components(...) -> bytes`

`build_index_change_in_range_v2_query_components`, `build_price_above_threshold_v2_query_components`,
`build_price_below_threshold_v2_query_components` and `build_value_in_range_v2_query_components`
take the query parameters above and return the `query_components` without sending anything. The
bytes are the ones the create helpers send, and they match sdk-go and sdk-js byte for byte:
INT8 for the four time fields, NUMERIC(36,18) for thresholds and bounds, NULL for an open tail, and
the data provider lowercased so one question has one market hash.

```python
qc = TNClient.build_value_in_range_v2_query_components(
    "0x4710a8d8f0d845da110086812a32de6d90d7ff5c",
    "stbtcusd000000000000000000000000",
    timestamp=1767139200, window=259200, tolerance=86400,
    min_value="105000",
)
data = TNClient.decode_market_data(qc)
data["type"]        # 'range'
data["thresholds"]  # ['105000.000000000000000000', '']
data["window"], data["tolerance"]  # (259200, 86400)
```

#### Refunded markets

`is_market_refunded(market) -> bool`

A market that settled with no winner has `settled == True` and `winning_outcome is None`.
`is_market_refunded` reports exactly that, for a `MarketInfo`, a `MarketSummary` or an indexer
market (where a missing `winning_outcome` reads as `None`). `winning_outcome is None` alone does
not mean unsettled.

| `settled` | `winning_outcome` | Meaning |
|-----------|-------------------|---------|
| `False` | `None` | not settled |
| `True` | `True` / `False` | YES / NO won |
| `True` | `None` | refunded: every share paid $0.50, open bids refunded at their locked price |

A refunded market pays no fees, so `get_distribution_summary` returns `None` for it for good.

```python
from trufnetwork_sdk_py import is_market_refunded

market = client.get_market_info(query_id)
if is_market_refunded(market):
    print("no result, refunded")
elif market["settled"]:
    print("YES won" if market["winning_outcome"] else "NO won")
```

#### Registry

`ACTION_REGISTRY` lists ids 13 to 16 with `"is_outcome": True` and `"is_binary": False`.
`is_outcome_action(name)`, `is_outcome_action_id(id)` and `OUTCOME_ACTION_IDS` report them;
`is_binary_action_id` stays False for them. `OUTCOME_MAX_SPAN_SECONDS` and
`OUTCOME_MAX_TOLERANCE_SECONDS` hold the node bounds.

`request_attestation` sends its args as JSON, which cannot carry the NUMERIC(36,18) a threshold or
bound must be. Every outcome action needs at least one of them, so the node refuses a
`request_attestation` for ids 13 to 16. The network's settlement captures these attestations
itself.

### Market Queries

#### `client.get_market_info(query_id: int) -> MarketInfo`
Get detailed information about a market.

**Returns:** Dictionary containing:
- `id: int` - Market ID
- `hash: bytes` - Market hash
- `settle_time: int` - Settlement timestamp
- `settled: bool` - Whether market is settled
- `winning_outcome: bool | None` - `True` if YES won, `False` if NO won. `None` means not settled
  while `settled` is False, and **refunded** while `settled` is True; see
  [Refunded markets](#refunded-markets)
- `max_spread: int` - Maximum spread for LP rewards
- `min_order_size: int` - Stored with the market and not enforced on orders

**Example:**
```python
market = client.get_market_info(query_id=1)
print(f"Market {market['id']} - Settled: {market['settled']}")
```

#### `client.list_markets(settled_filter: bool | None = None, limit: int = 100, offset: int = 0) -> list[MarketSummary]`
List markets with optional filtering.

**Parameters:**
- `settled_filter: bool | None` - None=all markets, True=settled only (refunded markets included), False=unsettled only (default: None)
- `limit: int` - Maximum results (default: 100)
- `offset: int` - Pagination offset (default: 0)

**Example:**
```python
# Get unsettled markets
unsettled = client.list_markets(settled_filter=False, limit=10)

# Get settled markets, refunded ones included
settled = client.list_markets(settled_filter=True, limit=10)

# Get all markets
all_markets = client.list_markets()
```

### Market Data Decoding

High-level utilities for decoding prediction market query components. This is essential for extracting market types and threshold values from the `query_components` field returned by the node.

#### `TNClient.decode_market_data(query_components: bytes) -> MarketData`
Decodes ABI-encoded query components into structured high-level data.

**Parameters:**
- `query_components: bytes` - The query components from a market info object.

**Returns:** `MarketData` TypedDict

**Example:**
```python
market = client.get_market_info(123)
# market['query_components'] is bytes
data = TNClient.decode_market_data(market['query_components'])

print(f"Type: {data['type']}")             # e.g. "above"
print(f"Thresholds: {data['thresholds']}") # e.g. ["100000.0"]
```

#### `TNClient.decode_query_components(query_components: bytes) -> DecodedQueryComponents`
Decodes ABI-encoded query components back into its basic parts.

**Parameters:**
- `query_components: bytes` - ABI-encoded bytes

**Returns:** `DecodedQueryComponents` TypedDict

#### `MarketData` (TypedDict)
- `data_provider: str`
- `stream_id: str`
- `action_id: str`
- `type: str` - One of: "above", "below", "between", "equals", "change_between", "range",
  "unknown"
- `thresholds: List[str]` - Formatted numeric values as strings, one entry per strike slot the
  action declares. A `"change_between"` or `"range"` market may strike an open tail, which arrives
  as an **empty string in place** rather than a shorter list — so `["", "2.000000000000000000"]` is
  "below 2%", and dropping the empty entry would slide the surviving bound into the wrong slot.
- `timestamp: int | None` - The point in the stream the query observes, unix seconds
- `frozen_at: int | None` - Block height the data is pinned to; `None` means latest. Always `None`
  for the outcome actions, which have no `frozen_at`
- `base_time: int | None` - `index_change_in_range` only; `None` means the stream's default base
- `time_interval: int | None` - `"change_between"` only, in seconds; e.g. 31536000 for
  year-over-year
- `window: int | None` - outcome actions (ids 13-16) only: seconds after `timestamp` the market
  waits for the print before it is refunded
- `tolerance: int | None` - outcome actions (ids 13-16) only: how far from `timestamp` a record's
  stamp may be, in seconds

The last six come from `DecodeMarketData` in the compiled Go bindings, so read them with `.get()`:
they are `NotRequired`, and absent if your bindings were built against an older sdk-go.

The outcome actions reuse the types whose rule they share, and `action_id` tells them apart from
the v1 actions:

| Action | `type` | `thresholds` |
|--------|--------|--------------|
| `price_above_threshold_v2` (14) | `"above"` | `[threshold]` |
| `price_below_threshold_v2` (15) | `"below"` | `[threshold]` |
| `value_in_range_v2` (16) | `"range"` | `[min_value, max_value]`, `""` for an open tail |
| `index_change_in_range_v2` (13) | `"change_between"` | `[min_change, max_change]`, `""` for an open tail |

`"range"` is new because its bounds are half-open and may be open, while `"between"` (id 8) is
inclusive at both ends and always has two numbers.

#### `DecodedQueryComponents` (TypedDict)
- `data_provider: str`
- `stream_id: str`
- `action_id: str`
- `args: str` - Hex-encoded arguments

### Order Placement

#### `client.place_buy_order(query_id, outcome, price, amount, wait=True) -> str`
Place a buy order for YES or NO shares.

**Parameters:**
- `query_id: int` - Market ID
- `outcome: bool` - True for YES shares, False for NO shares
- `price: int` - Price per share in cents (1-99)
- `amount: int` - Number of shares to buy
- `wait: bool` - If True, wait for transaction confirmation

**Example:**
```python
# Buy 100 YES shares at 56 cents
tx_hash = client.place_buy_order(
    query_id=1,
    outcome=True,
    price=56,
    amount=100
)
```

#### `client.place_sell_order(query_id, outcome, price, amount, wait=True) -> str`
Place a sell order for shares you own.

**Parameters:** Same as `place_buy_order`

**Example:**
```python
# Sell 50 NO shares at 45 cents
tx_hash = client.place_sell_order(
    query_id=1,
    outcome=False,
    price=45,
    amount=50
)
```

#### `client.place_split_limit_order(query_id, true_price, amount, wait=True) -> str`
Mint binary share pairs and list the NO side for sale.

This is the primary way to provide liquidity. It atomically:
1. Locks collateral (amount × $1.00)
2. Mints YES/NO share pairs
3. Keeps YES shares as holdings
4. Places NO shares as a sell order at `100 - true_price`

**Parameters:**
- `query_id: int` - Market ID
- `true_price: int` - YES price in cents (1-99)
- `amount: int` - Number of share PAIRS to mint
- `wait: bool` - If True, wait for transaction confirmation

**Example:**
```python
# Mint 100 share pairs, hold YES, sell NO at 40 cents
tx_hash = client.place_split_limit_order(
    query_id=1,
    true_price=60,  # YES at 60 cents, NO at 40 cents
    amount=100
)
```

### Order Management

#### `client.cancel_order(query_id, outcome, price, wait=True) -> str`
Cancel an open buy or sell order.

**Parameters:**
- `query_id: int` - Market ID
- `outcome: bool` - True for YES, False for NO
- `price: int` - Price of order to cancel (negative for buy, positive for sell)

**Example:**
```python
# Cancel a YES buy order at 56 cents
tx_hash = client.cancel_order(query_id=1, outcome=True, price=-56)
```

#### `client.change_bid(query_id, outcome, old_price, new_price, new_amount, wait=True) -> str`
Atomically modify a buy order's price and amount.

**Example:**
```python
# Change buy order from -50 to -55 with new amount of 200
tx_hash = client.change_bid(
    query_id=1,
    outcome=True,
    old_price=-50,
    new_price=-55,
    new_amount=200
)
```

#### `client.change_ask(query_id, outcome, old_price, new_price, new_amount, wait=True) -> str`
Atomically modify a sell order's price and amount.

**Example:**
```python
# Change sell order from 45 to 50 with new amount of 150
tx_hash = client.change_ask(
    query_id=1,
    outcome=False,
    old_price=45,
    new_price=50,
    new_amount=150
)
```

### Order Book Queries

#### `client.get_order_book(query_id, outcome) -> list[OrderBookEntry]`
Get all buy/sell orders for a market outcome.

**Returns:** List of order entries with:
- `wallet_address: bytes` - Trader's address
- `price: int` - Order price (negative=buy, positive=sell, 0=holding)
- `amount: int` - Order amount

**Example:**
```python
# Get YES order book
yes_orders = client.get_order_book(query_id=1, outcome=True)
for order in yes_orders:
    print(f"Price: {order['price']}, Amount: {order['amount']}")
```

#### `client.get_user_positions() -> list[UserPosition]`
Get all positions for the current user across all markets.

**Example:**
```python
positions = client.get_user_positions()
for pos in positions:
    print(f"Market {pos['query_id']}: {pos['amount']} shares")
```

#### `client.get_market_depth(query_id, outcome) -> list[DepthLevel]`
Get aggregated order book depth for a market outcome.

**Returns:** List of depth levels with aggregated amounts at each price.

#### `client.get_full_market_depth(query_id) -> list[FullDepthLevel]`

Get aggregated volume per price level for **both** outcomes, from one read.

**Parameters:**
- `query_id: int` - Market ID

Same aggregation as `get_market_depth`, for the whole market instead of one
outcome, with each level tagged by the outcome it rests on. Rows arrive YES
first then NO, price ascending within each.

One statement is one snapshot. Anything comparing the two outcomes to each other
wants this rather than two `get_market_depth` calls, because between two calls an
order can land on one side and not the other, and the pair then describes a
market state that never existed.

**Returns:** List of `FullDepthLevel` — `outcome` (True=YES), `price`,
`buy_volume`, `sell_volume`.

**Example:**
```python
for level in client.get_full_market_depth(query_id=419):
    side = "YES" if level["outcome"] else "NO"
    print(f"{side} {level['price']}c: {level['buy_volume']} buy, "
          f"{level['sell_volume']} sell")
```

`get_market_depth` is unchanged and stays the right call when you want one
outcome: a depth chart, or a bot quoting a single side. Requires a node carrying
`get_full_market_depth`.

#### `client.get_consolidated_order_book(query_id, outcome=True) -> ConsolidatedOrderBook`

Get one outcome's book with the opposite outcome's quotes folded in.

**Parameters:**
- `query_id: int` - Market ID
- `outcome: bool` - The outcome the prices are framed in, True=YES. The
  NO-framed book is the YES-framed book reflected, so one call answers either
  tab.

`get_market_depth` returns one outcome's ladder, but a binary market's two books
are two views of one position and the matching engine fills across them. A
resting SELL NO at 93c is a standing **bid** for YES at 7c: a trader hits it by
**selling** YES, both sides sell, and the chain burns the share pair. Read only
the YES book and that quote is invisible.

In the YES frame:

```text
consolidated bids = YES bids + (100 - p for every NO ask)
consolidated asks = YES asks + (100 - p for every NO bid)
```

The sides swap. A NO ask arrives as a YES bid, because hitting it means both
parties sell and the share pair burns; hitting a consolidated ask means both buy
and a pair mints.

**Returns:** A `ConsolidatedOrderBook` with `bids` best (highest) first and
`asks` best (lowest) first.

| Key | Type | Meaning |
|-----|------|---------|
| `query_id` | `int` | The market this book belongs to |
| `outcome` | `bool` | Which side the prices are framed in |
| `bids`, `asks` | `list[ConsolidatedLevel]` | The executable ladder, best first |
| `is_crossed` | `bool` | Whether the best bid sits at or above the best ask |

Each `ConsolidatedLevel` carries `price`, `total`, `native` and `inverse`.
`native` rests in this outcome's own book and fills as a direct match; `inverse`
rests in the opposite outcome's book at `100 - price`.

**Example:**
```python
book = client.get_consolidated_order_book(query_id=419)
for level in book["asks"]:
    print(f"{level['price']:.0f}c: {level['total']:.0f} shares "
          f"({level['native']:.0f} direct, {level['inverse']:.0f} mint)")
```

**This is not a sweepable ladder.** A direct same-outcome match crosses prices,
but mint and burn fire only when the two prices sum to exactly 100. So one order
fills every native level past its limit plus exactly **one** inverse level.
Walking these levels the way you would walk `get_market_depth` quotes fills the
chain will not produce, which is why each level keeps `native` and `inverse`
separate rather than only their sum.

A consolidated book can also sit crossed indefinitely, which `is_crossed`
reports: a YES bid at 61 against a NO bid at 45 shows a bid at 61 over an ask at
55, and 61 + 45 is not 100 so nothing matches. Render it rather than treating it
as bad data.

Costs one `get_full_market_depth` read, so both sides are one snapshot of the
chain and `is_crossed` describes a state the book was really in. Requires a node
carrying that action. The folding itself runs in sdk-go, so Python, Go and
TypeScript agree on what a market's executable ladder is.

#### Reflecting a book into the other outcome

`reflect_consolidated_order_book(book)` returns the same market in the opposite
outcome's frame, with no second chain read.

Both outcome views come from one `get_full_market_depth` response, so the
opposite view is an exact reflection rather than new information: prices
complement to 100, bids and asks swap, and native and inverse volume swap with
them, because a resting order belongs to the other outcome once the frame flips.

```python
from trufnetwork_sdk_py.client import reflect_consolidated_order_book

yes = client.get_consolidated_order_book(query_id=419, outcome=True)
no = reflect_consolidated_order_book(yes)
```

Anything rendering both outcomes wants this rather than a second
`get_consolidated_order_book` call. It halves the round trips and removes the
chance of stitching two different moments of the chain into one view.

#### Quoting a fill

Answers what an order of a given size will actually do against a consolidated
ladder, so no caller has to re-derive the matching rules. The model runs in
sdk-go, like the folding above.

```python
from trufnetwork_sdk_py.client import quote_consolidated_buy_from_book

book = client.get_consolidated_order_book(query_id=419)
quote = quote_consolidated_buy_from_book(book, 700)

if quote["limit_price"] is None:
    print("nothing fillable")
else:
    print(f"submit {quote['limit_price']:.0f}c for {quote['filled_shares']:.0f} shares, "
          f"${quote['estimated_total_cost']:.2f}")
    for fill in quote["fills"]:
        print(f"  {fill['shares']:.0f} @ {fill['price']:.0f}c by {fill['path']}")
```

`limit_price` is `None` whenever no order can be quoted — an empty book, or a
`limit_price` the chain would reject — so branch on it before formatting.

`quote_consolidated_buy_from_book` reads the book's `asks` and
`quote_consolidated_sell_from_book` reads its `bids`, so one read answers both
directions. `client.quote_consolidated_buy(query_id, shares)` and
`client.quote_consolidated_sell(query_id, shares)` fetch the book themselves,
which costs one chain read per quote — hold the book yourself when quoting
repeatedly, such as a bot re-pricing on every tick.

Three things the returned quote makes explicit, each of which a hand-rolled
ladder walk gets wrong:

- **`available_shares` is not the ladder's total.** It is the most any single
  order can take, which is smaller whenever inverse volume rests at more than one
  price. A ladder summing to 350 can cap one order at 200.
- **Fillable size is not monotonic in the limit price.** Raising the limit can
  lose the inverse level the fill was counting on, so the model evaluates every
  candidate price instead of walking down the ladder.
- **A sell pays its limit on every share.** A direct match pays the seller the
  ask price and refunds the buyer the difference, so crediting each resting bid
  its own price overstates any sell reaching past one level.

`fills` carries each leg's `path` — `"direct"`, `"mint"` or `"burn"` — for
callers that want to show how the order settles.

Each leg also carries two prices, and they are not the same thing. `price` is
what a share on that leg pays or receives; `level_price` is the ladder level the
liquidity rested at. They agree on every buy leg. They diverge on a sell, where
a direct match pays the seller the submitted limit rather than each resting
bid's own price, so one order can take three bids and be paid the same on all
three. Anything rendering which levels an order consumed wants `level_price`;
anything totalling money wants `price`.

**Choosing the limit is the caller's policy, not the SDK's.** Left to itself the
model applies one reasonable default: the limit that fills the most, cheapest for
a buy and highest for a sell. Pass `limit_price` to quote a price you have
already settled on, such as a ceiling or one a self-trade guard moved.

A limit only counts if an order could carry it: a whole cent from 1 through 99,
which is what the node accepts. The model never chooses a limit outside that, and
a `limit_price` outside it quotes nothing — `available_shares` is still filled in,
so a zero fill beside a non-zero `available_shares` says the limit was the
problem rather than the book.

The quote assumes the order reaches the front of the queue at its price. Matching
is FIFO within a level, so an older order resting at the same price takes the
counterparty first and the real fill comes up short.

### Market Activity

`get_market_depth` and the other book reads answer what is resting right now.
`get_market_activity` answers how much traded: filled volume and unique traders
for one order book over a time window.

#### `client.get_market_activity(query_id: int, from_ts: int, to_ts: int) -> MarketActivity`

**Parameters:**
- `query_id: int` - The market to read
- `from_ts: int` - Window start, unix seconds, inclusive
- `to_ts: int` - Window end, unix seconds, inclusive. A window that ends before
  it starts is an error rather than an empty result.

Calls the node action `get_market_activity($query_id, $from_ts, $to_ts)` (node
migration `058-order-book-market-activity.sql`) through sdk-go. The action holds
the one definition of volume, so every SDK reads the same figures. Requires a
node carrying that action. A market that does not exist raises `RuntimeError`
whose message ends in `market <query_id> not found`. An argument out of range
also raises `RuntimeError`, naming the argument.

**Returns:** `MarketActivity`, a dict with these keys:

| Key | Type | Meaning |
|---|---|---|
| `bridge` | `str` | The collateral token the figures are in |
| `volume_cents` | `str` | Filled volume in cents, `NUMERIC(78,0)` as a decimal string |
| `direct_cents` | `str` | The part of `volume_cents` from counterparty matches |
| `mint_burn_cents` | `str` | The part of `volume_cents` from mint and burn matches |
| `unique_traders` | `int` | Distinct participants on either side of a fill |
| `fill_count` | `int` | Fills, one per trade |
| `direct_fill_count` | `int` | The part of `fill_count` that were counterparty matches |
| `shares_traded` | `int` | Shares across those fills |
| `first_event_ts` | `int \| None` | First fill inside the window, `None` when nothing traded |
| `last_event_ts` | `int \| None` | Last fill inside the window, `None` when nothing traded |
| `coverage_from_block` | `int` | Earliest block whose order events the node still holds |
| `coverage_complete` | `bool` | False when the market is older than `coverage_from_block` |

The three cents keys are strings because `NUMERIC(78,0)` can exceed what a JSON
number holds exactly. `int()` reads them without loss.

Volume counts each trade once. A direct match counts its buy side at
`price * amount`, and a mint or burn counts its YES side at `100 * amount`.
Splits, placements, cancels, amends and settlement are not volume.
`volume_cents` always equals `direct_cents + mint_burn_cents`, and
`direct_fill_count` never exceeds `fill_count`.

**Example:**
```python
import time

now = int(time.time())
activity = client.get_market_activity(query_id=782, from_ts=now - 7 * 86400, to_ts=now)
if activity["fill_count"] == 0 and not activity["coverage_complete"]:
    print("no fills retained; the node may have trimmed them")
print(f"{activity['volume_cents']} cents of {activity['bridge']} across "
      f"{activity['fill_count']} fills by {activity['unique_traders']} traders")
```

**Volume is per bridge.** It is in cents of the market's own collateral. Base
units differ between collateral tokens by orders of magnitude, so never add
volumes from markets on different bridges. Unique traders do compare across
bridges.

**A zero can be truncation.** The node trims order events once they are indexed
and keeps a rolling window. When `coverage_complete` is False, the market was
created before the earliest block the node still holds, so fills may be missing
and a zero says nothing about activity. It is also False on a node that holds no
order events at all.

**A call costs what its window holds.** The node indexes order events by market
and time, so a short window reads only the events inside it.

### Market Forecasting

Prediction markets price **ranges**, not values. A five-bucket EPS market says
"34% chance EPS lands between $2.06 and $2.21"; it never says "EPS will be
$2.14". These helpers invert that, collapsing the order books across every
bucket of one market into the single number they collectively imply.

```text
market says                     ->  forecast says
"34% between 2.06 and 2.21"         "2.14, p10..p90 1.91..2.35"
```

#### `client.get_market_forecast(query_ids: list[int]) -> MarketForecast | None`

Collapse a market's bucket books into the single value they imply.

**Parameters:**
- `query_ids: list[int]` - The bucket query_ids of **one** market. Order does
  not matter; they are sorted by bound internally. See *Finding a market's
  query_ids* below.

**Returns:** A `MarketForecast`, or `None` when no bucket has a usable quote.

**Raises:** `ValueError` if fewer than two query_ids are given, if any is
repeated, if they do not all belong to the same market, or if a market is
missing the `query_components` needed to derive its bounds.

One forecast covers the buckets of **one** market. A repeated query_id would
have its bucket counted twice, and mixing two markets would normalise unrelated
probabilities into a single distribution — both are rejected rather than warned
about. Buckets of one market differ only in their strike, so the identity
compared is `(data_provider, stream_id, bridge, settle_time, timestamp,
frozen_at, base_time, time_interval, window, tolerance)` — the bridge included
because an identical question collateralised two ways is two markets with two
separate books, and `base_time` / `time_interval` because a `"change_between"`
market measures over an interval: a year-over-year set and a month-over-month
set can otherwise match on every other field, and a percent-change bucket could
join a set struck in the stream's own units. `window` and `tolerance` are set
only for the outcome actions (ids 13-16): they keep a v1 set and a v2 set on the
same timestamp apart, and two v2 sets that read the stream over different spans.

The **action id is deliberately not** part of the identity — a complete set tiles
the line with one `price_below_threshold` bucket, one `price_above_threshold`,
and `value_in_range` between, so three different actions is the normal shape of
one market.

> `timestamp`, `frozen_at`, `base_time`, `time_interval`, `window` and
> `tolerance` come from `DecodeMarketData` in the compiled Go bindings. If yours
> were built against an sdk-go predating those fields, the call fails with a hint to rerun
> `make gopy_build` rather than forecasting on a weaker identity than sdk-go and
> sdk-js apply to the same market.

**Cost:** two order-book reads plus one market-info read per bucket. Both the
YES and NO books are fetched, because on this venue a resting BUY NO at *p* is
hittable by a BUY YES at *100-p* (mint match), so NO liquidity is executable
YES liquidity and ignoring it would discard real quotes.

**Example:**
```python
forecast = client.get_market_forecast([419, 420, 421, 422, 423])
if forecast is None:
    raise SystemExit("no bucket of this market carries a usable quote")

print(f"{forecast.value:.4f}")              # 2.1363

# value_basis is "tail" when the median sits beyond the outer strikes. The
# number is then the outer strike itself, and the outcome lies at or beyond it.
if forecast.value_basis == "tail":
    print("  ! median at or beyond the outer strike")

# p10/p90 are None when the market has too few strikes to place them.
if forecast.p10 is not None and forecast.p90 is not None:
    print(f"{forecast.p10:.4f}..{forecast.p90:.4f}")   # 1.9100..2.3500
else:
    print("band unresolved")

for bucket in forecast.buckets:
    print(f"  {bucket.lower}-{bucket.upper}: {bucket.probability:.1%}")

for warning in forecast.warnings:
    print(f"  ! {warning}")
```

#### `MarketForecast`

| Field | Type | Meaning |
|-------|------|---------|
| `value` | `float` | The point estimate: the **median** of the implied distribution |
| `p10`, `p90` | `float \| None` | The published band. When both ends are interior, the market implies an 80% chance the outcome lands inside it; an end flagged `"tail"` is the outer strike, and the band then holds less than 80% |
| `margin_of_error` | `float` | Half the P10..P90 band. **Not** a standard error — see below |
| `sigma` | `float` | The band scaled to a normal-equivalent standard deviation |
| `value_basis` | `str` | `"interior"`, `"tail"`, or `"unresolved"` — see below |
| `p10_basis`, `p90_basis` | `str` | Same flags, for each end of the band |
| `method` | `str` | `"rank"` normally, `"discrete"` on a degenerate book |
| `buckets` | `list[BucketEstimate]` | Per-bucket detail |
| `warnings` | `list[str]` | Book-quality problems worth surfacing |
| `multimodal`, `n_peaks` | `bool`, `int` | Whether the book implies more than one peak |
| `low`, `high` | `float` | `value -/+ margin_of_error`. Either can fall past the outer strikes, for example when `value_basis` is `"tail"`, so `p10` and `p90` are the ones to show |
| `as_dict()` | `dict` | Flat, JSON-serialisable form |

Each `BucketEstimate` carries `query_id`, `lower`, `upper`, `probability`
(normalised, sums to 1), `raw_probability`, `confidence`, `one_sided` and
`quoted`.

**`margin_of_error` is a band, not a precision.** It is half the P10..P90
spread, so it describes how uncertain the **outcome** is, not how tightly the
book pins your estimate. Expect it to be large — on a live five-bucket EPS
market, roughly 0.22 against a value of 2.14. Publishing it as "± 0.22" is
correct; reading it as "our estimate is accurate to 0.22" is not. The margin
is 0 when `p10` and `p90` both sit at the same outer strike (both flagged
`"tail"`), which means the book puts nearly all its mass past that strike, not
that the value is certain.

**Check the `_basis` flags before displaying a number.** The outer two buckets
are open-ended, so the books say nothing about how far out they extend. When a
percentile falls inside one, the number is the outer strike; the value lies at
or beyond it, and the corresponding flag reads `"tail"`. `"interior"` means it
was read between real strikes with no shape assumption. `"unresolved"` means
the market has too few strikes to place it at all.

**Read `warnings`.** Unquoted or one-sided buckets, crossed books, and
dutch-book deviations are reported rather than silently smoothed over.

**On a v2 outcome market the probabilities include the INVALID refund.** An
outcome market (action ids 13-16) pays $0.50 per YES and per NO share when it
resolves INVALID, so a bucket's YES price is about P(YES) + 0.5 × P(INVALID).
The forecast prices each bucket from its full YES and NO books, weighted by
committed notional, and a NO price read as YES (1 minus the NO price) carries
the same refund share. It normalises those bucket prices, so for a
v2 set the bucket probabilities, the value and the band include that refund
value and are not a distribution over valid outcomes only. The estimator is the
same for v1 and v2 sets. When any bucket of the set is an outcome action,
`warnings` carries `OUTCOME_REFUND_WARNING`:

```python
from trufnetwork_sdk_py import OUTCOME_REFUND_WARNING

if OUTCOME_REFUND_WARNING in forecast.warnings:
    print("  ! probabilities include the $0.50 INVALID refund")
```

#### Finding a market's query_ids

Each bucket is a **separate market** with its own query_id, so a "market" is a
set of them. They can be reassembled from chain data alone: buckets of the same
market share a data stream and a settlement time.

```python
from collections import defaultdict

groups = defaultdict(list)
for summary in client.list_markets(settled_filter=False, limit=100):
    info = client.get_market_info(summary["id"])
    market_data = client.decode_market_data(info["query_components"])
    groups[(market_data["stream_id"], summary["settle_time"])].append(summary["id"])

# A complete market tiles the line: one "below" bucket, one "above", ranges
# between. A stream can also carry a market that is not part of a bucket set at
# all, so skip anything too small to forecast rather than letting it raise.
for query_ids in groups.values():
    if len(query_ids) < 2:
        continue
    forecast = client.get_market_forecast(query_ids)
```

A layout that does not tile the line is still estimated, with the problem
reported in `warnings` rather than raised.

#### Forecasting from your own book data

If you already hold the books, the algorithm is available as pure functions with
no I/O. `forecast_from_depth` is the preferred entry point; it consolidates the
YES and NO ladders itself.

```python
from trufnetwork_sdk_py import (
    BookLevel, BucketDepth, forecast_from_depth,
    BucketBook, forecast_from_buckets,
)

# Full ladders. Prices are positive 1-99 cents on every side.
buckets = [
    BucketDepth(
        lower=None, upper=1.91,            # None = open-ended outer bucket
        yes_bids=[BookLevel(price=4, size=386)],
        yes_asks=[],
        no_bids=[BookLevel(price=83, size=25)],
        no_asks=[BookLevel(price=97, size=6)],
        query_id=419,
    ),
    # ... remaining buckets, ascending
]
forecast = forecast_from_depth(buckets)

# Or, if you only have top-of-book (no consolidation, weaker estimate):
forecast = forecast_from_buckets([
    BucketBook(lower=None, upper=1.91, best_bid=4, best_ask=17, query_id=419),
    # ...
])
```

Buckets must span the whole line, with the first open below (`lower=None`) and
the last open above (`upper=None`).

`bucket_bounds_from_market_data(market_data)` converts the output of
`decode_market_data` into a `(lower, upper)` pair, handling the `below`,
`between`, `above`, `equals`, `change_between` and `range` market types.

### Settlement

Markets are settled **automatically** by the network scheduler. No manual intervention is required.

The settlement process:
1. Scheduler polls for markets past their settlement time
2. Attestation is requested from the data provider's stream
3. TEE signs the attestation cryptographically
4. Settlement executes and determines the winner
5. Payouts are distributed to winning positions

A market on an outcome action (ids 13-16) can also settle INVALID when its print never arrives.
It then has no winner: `settled` is True, `winning_outcome` is None, every YES and NO share is
paid $0.50, every open bid is refunded at its locked price, and no fee is taken. See
[Outcome Markets](#outcome-markets).

### Price Representation

| Type | Price Range | Description |
|------|-------------|-------------|
| Buy Order | -99 to -1 | Bid to buy at abs(price) cents |
| Holding | 0 | Shares owned |
| Sell Order | 1 to 99 | Ask to sell at price cents |

A YES price of 60 cents implies:
- 60% probability of YES
- Complementary NO price of 40 cents

### Collateral

- Each share pair requires $1.00 collateral
- Winners receive $1.00 per winning share
- Collateral from losing positions funds winner payouts
- Supported bridges:
  - Mainnet: `eth_usdc` (USDC, 6 decimals), `eth_truf` (TRUF, 18 decimals)
  - Testnet: `hoodi_tt2` (USDC test token)

## Attestation Helpers

### `TNClient.parse_attestation_payload(payload: bytes) -> Dict[str, Any]`

Parses a canonical attestation payload (without signature) into structured data.

**Parameters:**
- `payload: bytes` - The canonical payload from `GetSignedAttestation` (excluding the last 65 bytes of signature).

**Returns:**
- `Dict[str, Any]` - Structured dictionary containing:
  - `version: int`
  - `algorithm: int`
  - `block_height: int`
  - `data_provider: str` (0x-prefixed address)
  - `stream_id: str`
  - `action_id: int`
  - `arguments: List[Any]` (decoded arguments)
  - `result: List[Dict[str, Any]]` (decoded result rows)

For an outcome action (ids 13-16) there is one row whose value is `"1"` (YES), `"0"` (NO) or
`"-1"` (INVALID).

### `TNClient.parse_boolean_result(payload: bytes) -> BooleanResultOutput`

Reads the result of a binary action (ids 6-9 and 12) from a canonical payload. Returns
`{"result": bool, "action_id": int}`. Any other action, including the outcome actions 13-16, raises
`RuntimeError`, since a boolean cannot carry INVALID.

### `TNClient.parse_outcome_result(payload: bytes) -> OutcomeResultOutput`

Reads the result of an outcome action (ids 13-16) from a canonical payload. Returns
`{"outcome": 1 | 0 | -1, "action_id": int}`: `OUTCOME_YES` (1), `OUTCOME_NO` (0) or
`OUTCOME_INVALID` (-1, the market is refunded). Any other action id, a value other than `1e18`,
`0` or `-1e18`, or a number of rows other than one raises `RuntimeError`.

```python
from trufnetwork_sdk_py import OUTCOME_INVALID

verification = client.verify_attestation_signature(signed)
result = TNClient.parse_outcome_result(verification["canonical_payload"])
if result["outcome"] == OUTCOME_INVALID:
    print("no print arrived: the market is refunded")
```

## Bridge Actions

The Bridge Actions interface enables programmatic interaction with the TRUF.NETWORK bridge system. It allows bots and applications to manage token balances, initiate withdrawals to external chains, and retrieve cryptographic proofs for claiming assets.

### Bridge identifiers — mainnet vs testnet

| Identifier | Network | Token | Decimals | Notes |
|---|---|---|---|---|
| `eth_truf` | mainnet | TRUF | 18 | Used for protocol fees (stream write, attestation, market creation) |
| `eth_usdc` | mainnet | USDC | 6 | Used for prediction-market collateral |
| `ethereum_bridge` | mainnet | TRUF | 18 | Legacy — replaced by `eth_truf` |
| `hoodi_tt` | testnet | TRUF (test) | 18 | Hoodi testnet |
| `hoodi_tt2` | testnet | USDC (test) | 18 | Hoodi testnet — prediction-market collateral |
| `sepolia_bridge` | testnet | TRUF (test) | 18 | Sepolia testnet, deprecated |

Examples below use testnet identifiers; substitute the mainnet equivalent for production. Order-book actions (`create_market`, `place_buy_order`, etc.) accept `eth_usdc` or `eth_truf` as the `bridge` argument on mainnet.

### `client.get_wallet_balance(bridge_identifier: str, wallet_address: str) -> str`

Retrieves the token balance for a wallet on a specific bridge instance.

**Parameters:**
- `bridge_identifier: str` - Unique identifier for the bridge (e.g., "hoodi_tt", "sepolia").
- `wallet_address: str` - The wallet address to query (0x-prefixed).

**Returns:**
- `str` - The balance in wei (as a string to preserve precision).

**Example:**
```python
balance = client.get_wallet_balance("hoodi_tt", "0x123...")
print(f"Balance: {int(balance) / 1e18} TT")
```

### `client.withdraw(bridge_identifier: str, amount: str, recipient: str) -> str`

Initiates a withdrawal by burning tokens on the TRUF.NETWORK. This is the first step in bridging assets back to an external chain.

**Parameters:**
- `bridge_identifier: str` - Unique identifier for the bridge (e.g., "hoodi_tt").
- `amount: str` - The amount to withdraw in wei. Must be a valid numeric string.
- `recipient: str` - The EVM address that will receive the funds on the destination chain.

**Returns:**
- `str` - The transaction hash of the burn operation on Kwil.

**Example:**
```python
# Withdraw 1 token (18 decimals)
tx_hash = client.withdraw(
    bridge_identifier="hoodi_tt", 
    amount="1000000000000000000", 
    recipient="0xRecipient..."
)
print(f"Burn TX Hash: {tx_hash}")
```

### `client.transfer(bridge_identifier: str, recipient: str, amount: str, wait: bool = True) -> str`

Sends tokens from the caller to another in-network wallet via the bridge's public transfer action. Binds to the on-chain action `<bridge_identifier>_transfer` — `eth_truf_transfer` / `eth_usdc_transfer` on mainnet, `ethereum_transfer` / `sepolia_transfer` on dev/test.

The caller pays a **1-token action fee** on top of `amount`, denominated in the same token as the bridge (1 TRUF for `eth_truf`, 1 USDC for `eth_usdc`). The action reverts if the caller balance is below `amount + 1 token`.

**Parameters:**
- `bridge_identifier: str` — Bridge / action namespace prefix (e.g. `"eth_truf"`, `"eth_usdc"`, `"sepolia"`).
- `recipient: str` — Destination wallet address (Ethereum 0x… format).
- `amount: str` — Transfer amount in wei (as a string to preserve precision).
- `wait: bool` — If True (default), wait for the transaction to be mined before returning.

**Returns:**
- `str` — Transaction hash of the transfer.

**Example — Refill bot pattern:**
```python
# Top up an adapter wallet; budget an extra 1 TRUF for the action fee.
tx_hash = client.transfer(
    bridge_identifier="eth_truf",
    recipient="0xAdapterWallet...",
    amount="100000000000000000000",  # 100 TRUF
)
print(f"Refill TX Hash: {tx_hash}")
```

### `client.get_withdrawal_proof(bridge_identifier: str, wallet: str) -> List[Dict]`

Retrieves the cryptographic proofs required to claim a withdrawal on the destination chain.

**Parameters:**
- `bridge_identifier: str` - The bridge ID (e.g., "hoodi_tt").
- `wallet: str` - The wallet address that initiated the withdrawal.

**Returns:**
- `List[Dict]` - A list of proof objects, each containing:
  - `block_height: int`
  - `block_hash: str` (Base64)
  - `root: str` (Base64)
  - `signatures: List[str]` (Base64)
  - `amount: str`
  - `recipient: str`

**Example:**
```python
proofs = client.get_withdrawal_proof("hoodi_tt", "0xSender...")

if proofs:
    proof = proofs[0]
    print(f"Ready to claim {proof['amount']} tokens")
    # Use proof data to submit claim transaction on Ethereum
```

## Local (Off-Chain) Stream Actions

`LocalClient` talks to the node's admin JSON-RPC server (default port `8485`)
instead of the gateway. Local streams live off-chain on a single node: no
consensus broadcast, no transaction fees, implicitly owned by the node
operator. The server derives `data_provider` from the node's secp256k1 key —
clients never supply it on the wire.

Use `LocalClient` when the data should stay on one node (private primitive
data, composed streams that compose local children, node-operator tooling).
Use `TNClient` for anything that needs consensus (cross-node reads, role
management, bridge operations).

### `LocalClient(admin_url: str, private_key: Optional[str] = None)`

Opens an admin-port client.

**Parameters:**
- `admin_url: str` — Base URL of the Kwil admin JSON-RPC server, e.g.
  `"http://127.0.0.1:8485"` for loopback TCP.
- `private_key: Optional[str]` — Operator secp256k1 key (hex, with or
  without the `0x` prefix). **Required** when the target node has
  `[extensions.tn_local] require_signature = true`. When set, the SDK
  attaches a server-recoverable `_auth` envelope to every call; the server
  rejects requests signed by any other key. Leave unset to talk to nodes
  with the flag off.

**Example — unsigned (flag-off node):**
```python
from trufnetwork_sdk_py import LocalClient, STREAM_TYPE_PRIMITIVE

local = LocalClient("http://127.0.0.1:8485")
local.create_stream("st00000000000000000000000000demo", STREAM_TYPE_PRIMITIVE)
```

**Example — signed (flag-on node):**
```python
import os
from trufnetwork_sdk_py import LocalClient, STREAM_TYPE_PRIMITIVE

# Prefer env vars over hardcoding — the operator key is as sensitive as
# any on-chain private key.
local = LocalClient("http://127.0.0.1:8485", private_key=os.environ["OPERATOR_KEY"])
local.create_stream("st00000000000000000000000000demo", STREAM_TYPE_PRIMITIVE)
```

Extract the autogenerated operator key from the dev container once:

```bash
docker exec tn-db cat /root/.kwild/nodekey.json | jq -r '.key'
```

### API surface

Every method below accepts only kebab-case business inputs — no
`data_provider` is ever sent on the wire. Responses include `data_provider`
(server-derived, always the node's own address, lowercased).

| Method | Purpose |
|---|---|
| `create_stream(stream_id, stream_type)` | Create a local primitive or composed stream. |
| `delete_stream(stream_id)` | Remove a local stream and all child rows (records, taxonomies). |
| `insert_records(stream_id, records)` | Append `[{event_time, value}]` rows to a primitive stream. |
| `batch_insert_records(batches)` | Insert records across multiple streams in one admin call. |
| `insert_taxonomy(stream_id, child_stream_ids, weights, start_date=0)` | Add a taxonomy group to a composed stream. |
| `disable_taxonomy(stream_id, group_sequence)` | Soft-delete a taxonomy group. |
| `get_record(stream_id, from_time=None, to_time=None)` | Query records (latest if both bounds unset). |
| `get_index(stream_id, from_time=None, to_time=None, base_time=None)` | Query the computed index series. |
| `list_streams()` | List every local stream on this node. |

### Auth behavior

- `private_key=None` + server `require_signature = false` → request goes through unsigned.
- `private_key=None` + server `require_signature = true` → server returns `tn_local: unauthenticated` with `reason: "missing _auth"`.
- `private_key=<wrong>` + server `require_signature = true` → server returns `tn_local: unauthenticated` with `reason: "signer is not this node's operator"`.
- `private_key=<operator>` + server `require_signature = true` → every `local.*` call succeeds; `data_provider` is the operator address.

### Transport auth

The admin server has its own transport-level auth (unix socket, mTLS, or
`--admin.pass`) completely independent of `tn_local`'s
`require_signature`. Pick a transport that matches your trust model:
loopback TCP + `--admin.notls` is fine for on-host dev work but is **not**
equivalent to the default unix socket; any other process running as any
user on the host can still reach it. For production, use the unix socket,
mTLS, or `--admin.pass`. See
[`node/docs/development.md`](https://github.com/trufnetwork/node/blob/main/docs/development.md)
for the full matrix.

### Full example

A working script that creates a primitive stream, a composed stream with a
taxonomy, queries both, and demonstrates wrong-key rejection lives at
[`examples/local_actions_example/`](../examples/local_actions_example/).
Run it against either a flag-off or a flag-on node; its README walks
through both invocation shapes.