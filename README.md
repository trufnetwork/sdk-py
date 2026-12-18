# TRUF NETWORK (TN) SDK - Python

Python SDK for interacting with the [TRUF.NETWORK](https://truf.network), a decentralized platform for publishing, composing, and consuming economic data streams. This SDK uses C bindings to load the [TN SDK (Go)](https://github.com/trufnetwork/sdk-go) library under the hood.

## Support

If you need help, don't hesitate to [open an issue](https://github.com/trufnetwork/sdk-py/issues).

## Requirements

- Python 3.12. The release wheels are built for CPython 3.12, and CI builds and tests with 3.12 only. `pyproject.toml` accepts 3.12 or newer.
- Installing from source also needs Go, gopy v0.4.10, goimports, make, a C compiler, the Python 3.12 development headers and, on Linux, patchelf. See [Source build prerequisites](#source-build-prerequisites).

## Quick Start

### Installation

**To install the latest version:**

1. Visit the [**releases page**](https://github.com/trufnetwork/sdk-py/releases/latest)
2. Download the wheel file (`.whl`) for your platform. Every wheel is built for CPython 3.12 (`cp312`):
    - **Linux x86_64**: `*-cp312-cp312-manylinux_2_28_x86_64.whl`
    - **Linux aarch64 (ARM64)**: `*-cp312-cp312-manylinux_2_28_aarch64.whl`
    - **macOS Apple silicon**: `*-cp312-cp312-macosx_11_0_arm64.whl`
    - **macOS Intel**: `*-cp312-cp312-macosx_11_0_x86_64.whl`

   The Linux wheels need glibc 2.28 or later. There is no wheel for Windows, for musl-based Linux such as Alpine, or for Python 3.13 and later; those need the source install below.
3. Install using pip, inside a virtual environment:
   ```bash
   python3.12 -m venv .venv
   source .venv/bin/activate
   pip install /path/to/downloaded/wheel.whl
   ```

   On Ubuntu, `venv` needs the `python3.12-venv` package first (`sudo apt install python3.12-venv`).

   Or install directly from the URL (right-click the wheel file → copy link):
   ```bash
   pip install https://github.com/trufnetwork/sdk-py/releases/download/vX.X.X/trufnetwork_sdk_py-X.X.X-....whl
   ```

**Alternative: Install from source** (always gets the latest from the `main` branch):

Installing from source compiles the C bindings on your machine, so install the [source build prerequisites](#source-build-prerequisites) first.

If you are using a `pyproject.toml` file for dependency management, add the following:

```toml
[project]
dependencies = [
    "trufnetwork-sdk-py@git+https://github.com/trufnetwork/sdk-py.git@main"
]
name = "my-truf-project"
version = "0.1.0"
```

Then install the dependencies:

```bash
pip install .
```

#### Source build prerequisites

A source install runs `make gopy_build` from `setup.py`. It generates the C bindings with gopy, compiles them with Go and a C compiler, and links them against Python. It needs:

| Prerequisite | Version | How to get it |
| --- | --- | --- |
| Go | 1.25.3 or newer (the `go` line in `go.mod`) | [go.dev/doc/install](https://go.dev/doc/install) |
| gopy | exactly v0.4.10, compiled with Go 1.24 or older | `GOTOOLCHAIN=go1.24.1 go install github.com/go-python/gopy@v0.4.10` |
| goimports | any recent version | `go install golang.org/x/tools/cmd/goimports@latest` |
| C compiler | the one `go env CC` names: gcc on Linux, clang on macOS | `build-essential` on Ubuntu, Xcode Command Line Tools on macOS |
| make | any | `build-essential` on Ubuntu, Xcode Command Line Tools on macOS |
| Python | 3.12, with its development headers | `python3-dev` and `python3-venv` on Ubuntu 24.04 |
| patchelf | any, Linux only | `patchelf` on Ubuntu |
| git | any, to install from a git URL | `git` on Ubuntu |

`go install` writes gopy and goimports to `$(go env GOPATH)/bin` (`$HOME/go/bin` by default), or to `$GOBIN` if it is set. That directory must be on your `PATH`. `pip` installs the Python build dependencies listed in `pyproject.toml`, including `pybindgen`. To run `make gopy_build` yourself, install `pybindgen` into the active environment first (`pip install pybindgen`, or the `dev` extra).

On a fresh Ubuntu 24.04 machine:

```bash
# C compiler and make, patchelf, Python 3.12 headers and venv, git
sudo apt-get update
sudo apt-get install -y build-essential patchelf python3-dev python3-venv git curl

# Go 1.25.3 for this machine's architecture, amd64 or arm64 (other platforms: https://go.dev/dl/)
curl -fsSL "https://go.dev/dl/go1.25.3.linux-$(dpkg --print-architecture).tar.gz" | sudo tar -C /usr/local -xz
export PATH="$PATH:/usr/local/go/bin:$HOME/go/bin"  # add this line to ~/.profile to keep it

# gopy v0.4.10, built with Go 1.24.1, and goimports
GOTOOLCHAIN=go1.24.1 go install github.com/go-python/gopy@v0.4.10
go install golang.org/x/tools/cmd/goimports@latest

# Build and install the SDK in a virtual environment
python3 -m venv .venv
source .venv/bin/activate
pip install "trufnetwork-sdk-py@git+https://github.com/trufnetwork/sdk-py.git@main"
```

On macOS, install the Xcode Command Line Tools (`xcode-select --install`) for clang and for the `install_name_tool` and `otool` commands the Makefile runs there. patchelf is not needed.

Known constraints:

- **gopy is pinned to v0.4.10.** The build depends on what this release generates. The Makefile patches `_trufnetwork_sdk_c_bindings.so`, while gopy v0.6 names the extension after the interpreter, such as `_trufnetwork_sdk_c_bindings.cpython-312-x86_64-linux-gnu.so`. `scripts/free_gopy_strings.py` rewrites the `build.py` that v0.4.10 generates, and the generated Go code imports gopy's `gopyh` package at the version pinned in `go.mod`. `make gopy_build` checks the gopy on your `PATH` first and stops with the install command if it is another version. If it cannot read the version, for example because `gopy` is a wrapper script that runs the real binary, it prints a warning and goes on.
- **gopy v0.4.10 does not compile with Go 1.25 or newer.** Its dependency `golang.org/x/tools` v0.16.0 fails with `invalid array length -delta * delta`. The SDK itself needs Go 1.25.3 or newer, so the gopy install command sets `GOTOOLCHAIN=go1.24.1`: the go command downloads Go 1.24.1 if it does not have it yet and builds gopy with it. Set `GOTOOLCHAIN` on that line only: exported in your shell, it makes the SDK build run on Go 1.24.1, which stops with `go.mod requires go >= 1.25.3`.
- **C23 compilers.** gopy v0.4.10 writes `typedef uint8_t bool;` into the generated code, which compilers that default to C23, such as GCC 15, reject. The Makefile compiles the bindings with `-std=gnu17`, so this needs no action.

## Development

It is recommended to use a virtual environment to develop the SDK. The editable install builds the C bindings, so it needs the [source build prerequisites](#source-build-prerequisites).

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ."[dev]"
```

### Recompile the C bindings

To recompile the C bindings, run the following command:

```bash
make
```

## Usage

### Connect to TRUF.NETWORK

```python
from trufnetwork_sdk_py.client import TNClient

# Connect to mainnet
client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")
```

To run the SDK against a local node, see [Local Node Testing and Development](#local-node-testing-and-development).

### Example: Query AI Index Stream

The following example demonstrates how to query data from the AI Index stream:

```python
from trufnetwork_sdk_py.client import TNClient
from datetime import datetime, timezone

# Connect to TRUF.NETWORK mainnet
client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

# AI Index stream details from explorer
stream_id = "st527bf3897aa3d6f5ae15a0af846db6"
data_provider = "0x4710a8d8f0d845da110086812a32de6d90d7ff5c"

# Convert date strings to Unix timestamps
def date_to_unix(date_str, format="%Y-%m-%d"):
    dt = datetime.strptime(date_str, format).replace(tzinfo=timezone.utc)
    return int(dt.timestamp())

# Get records for last 30 days (assuming today is 2025-02-09)
records = client.get_records(
    stream_id=stream_id,
    data_provider=data_provider,
    date_from=date_to_unix("2025-01-10"),
    date_to=date_to_unix("2025-02-09")
)

# Display the records
for record in records:
    date = datetime.fromtimestamp(record["EventTime"], tz=timezone.utc)
    print(f"Date: {date.strftime('%Y-%m-%d')}, Value: {record['Value']}")
```

### High-Throughput Insertion with `BulkInserter`

When inserting more than a few hundred records from a single signer, looping
`client.batch_insert_records(...)` is dramatically slower than it needs to be:
each call forces a wait-for-inclusion (~1–2s per block) before the next
broadcast, so 1,000 records can take 25+ minutes.

`BulkInserter` instead caches the nonce locally and broadcasts each chunk
fire-and-forget, draining inflight transactions in batches via `WaitTx`. It
handles `invalid nonce` (resets cache, retries), `mempool full` (backs off,
keeps cache), and `node is catching up` (backs off with a longer base, keeps
cache) automatically.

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
    # e.tx_hashes — list of hashes broadcast before failure
    # e.failed_chunk_index — chunk that failed (or total chunks if drain_failure)
    # e.drain_failure — True if WaitTx failed after all broadcasts succeeded
    print(f"bulk insert failed: {e}; recovered {len(e.tx_hashes)} partial hashes")
```

**Constraints:**

- One `BulkInserter` per signer key — concurrent inserters from the same
  signer collide on nonces (the mempool admits transactions in strict nonce
  order).
- Different signers run safely in parallel (independent nonce sequences).
- Records may mix stream IDs within a chunk — the inserter flattens batches
  and chunks by total record count.

**Tunables** (defaults shown):

```python
BulkInserter(
    client,
    batch_size=10,                # records per insert_records tx; protocol cap is 10
    max_inflight=200,             # broadcasts queued before forced drain via WaitTx
    max_attempts=15,              # initial + retries per chunk on non-catchup transient
                                  # errors (invalid nonce, mempool full); ~3.5 min wait
                                  # per chunk before bubbling up
    catchup_backoff_seconds=15,   # base backoff (sec) for "node is catching up";
                                  # actual delay = base * (attempt + 1)
    catchup_max_attempts=20,      # separate budget for catch-up errors; with the 15s base
                                  # gives a worst-case ~47.5 min wait per chunk (20 attempts,
                                  # 19 backoffs at 15s..285s) before bubbling up. Catch-up
                                  # events on a public RPC routinely run minutes long;
                                  # sharing the transient budget aborted multi-hour bulk
                                  # loads in earlier versions.
    infra_max_attempts=10,        # pre-broadcast infra errors only (KGW "no available
                                  # backend", TCP "connection refused", DNS "no such host").
                                  # Safe to retry because the request never reached kwild.
                                  # Mid-request errors (EOF, connection reset, context
                                  # deadline) stay fatal at the SDK layer — retrying could
                                  # double-broadcast and duplicate inserts; the caller's
                                  # resume layer recovers them safely via partial-progress
                                  # slicing instead.
    progress_log_every_n=500,     # emit INFO progress line every N chunks (chunks done /
                                  # total, rows done, elapsed, chunks/sec, ETA);
                                  # 0 disables. Logged via the Go-side stderr logger,
                                  # captured by Prefect's task-log subprocess wrapper.
)
```

## Understanding Transaction Lifecycle

**IMPORTANT:** All transaction operations return success when transactions enter the mempool, NOT when they are executed on-chain. This async behavior can cause race conditions if not handled properly.

### The Problem: Race Conditions in Sequential Operations

```python
# ⚠️ DANGEROUS: This can fail due to race conditions
from trufnetwork_sdk_py.client import TNClient, STREAM_TYPE_PRIMITIVE
from trufnetwork_sdk_py.utils import generate_stream_id

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")
stream_id = generate_stream_id("my_stream")

# Deploy stream - returns immediately when submitted to mempool
client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)

# Insert record - might fail if deployment isn't complete on-chain yet
client.insert_record(stream_id, {"date": 1725456000, "value": 123.45})  # Race condition!
```

### The Solution: Use `wait_for_tx` for Confirmation

```python
from trufnetwork_sdk_py.client import TNClient, STREAM_TYPE_PRIMITIVE
from trufnetwork_sdk_py.utils import generate_stream_id

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")
stream_id = generate_stream_id("my_stream")

# ✅ SAFE: Deploy and wait for confirmation
tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
client.wait_for_tx(tx_hash)  # Wait for on-chain confirmation

# ✅ SAFE: Now insertion will succeed
client.insert_record(stream_id, {"date": 1725456000, "value": 123.45})

# ✅ SAFE: Destroy and wait for confirmation before cleanup
tx_hash = client.destroy_stream(stream_id)
client.wait_for_tx(tx_hash)  # Wait for on-chain confirmation
```

### Best Practices

1. **Use `wait_for_tx()` for lifecycle operations** (deploy/destroy)
2. **Check for errors** and handle them appropriately
3. **Test sequential workflows** to catch race conditions
4. **Understand mempool vs on-chain** completion

```python
try:
    tx_hash = client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)
    client.wait_for_tx(tx_hash)
    print("✅ Stream deployed successfully")
except Exception as e:
    print(f"❌ Deployment failed: {e}")
```

For a comprehensive example demonstrating safe transaction patterns, see the [Transaction Lifecycle Example](./examples/transaction_lifecycle_example/).

For more comprehensive examples, please see the following guides:

- **[Basic Example: Reading a Stream](./examples/README.md)**: Learn how to connect and read records from an existing stream.
- **[Advanced Example: Full Stream Lifecycle](./examples/complex_example/README.md)**: A comprehensive walkthrough of creating, managing, and destroying primitive and composed streams.

```python
# Quick preview of complex stream creation
from trufnetwork_sdk_py.client import TNClient, STREAM_TYPE_PRIMITIVE, STREAM_TYPE_COMPOSED
from trufnetwork_sdk_py.utils import generate_stream_id

# Create client
client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

# Generate stream IDs
market_stream_id = generate_stream_id("market_performance")
composite_stream_id = generate_stream_id("tech_innovation_index")

# Deploy streams
client.deploy_stream(market_stream_id, STREAM_TYPE_PRIMITIVE)
client.deploy_stream(composite_stream_id, STREAM_TYPE_COMPOSED)

# Set taxonomy and insert records...
```

For the full example, refer to the [Complex Example README](./examples/complex_example/README.md).

## Role-based Permissions

> **Heads-up:** Deploying streams and requesting attestations need no role. The node charges the signing wallet 100 TRUF for each stream it creates and 40 TRUF for each attestation request. Reading public streams is permissionless.

The `system:network_writer` role still gates the node's own admin actions, such as `create_data_provider`. Check role membership using the **Role Management** APIs in the [API Reference](./docs/api-reference.md#role-management).

## Stream Creation and Management

### Stream Types

TRUF.NETWORK supports two primary stream types:

1. **Primitive Streams**:

    - Basic time-series data streams
    - Represent single, linear data points
    - Ideal for individual metrics or indicators

2. **Composed Streams**:
    - Aggregate data from multiple primitive streams
    - Allow weighted combination of different data sources
    - Create complex, derived economic indicators

### Creating Streams

#### Primitive Stream Creation

```python
from trufnetwork_sdk_py.client import TNClient, STREAM_TYPE_PRIMITIVE
from trufnetwork_sdk_py.utils import generate_stream_id

# Initialize client (e.g. connected to a local node)
client = TNClient("http://localhost:8484", "YOUR_PRIVATE_KEY")

# Generate a unique stream ID
market_stream_id = generate_stream_id("market_performance")

# Deploy a primitive stream
client.deploy_stream(market_stream_id, STREAM_TYPE_PRIMITIVE)
```

#### Composed Stream Creation

```python
from trufnetwork_sdk_py.client import TNClient, STREAM_TYPE_COMPOSED
from trufnetwork_sdk_py.utils import generate_stream_id

# Initialize client
client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

# Generate a unique stream ID for a composite stream
tech_innovation_index = generate_stream_id("tech_innovation_index")

# Deploy a composed stream
client.deploy_stream(tech_innovation_index, STREAM_TYPE_COMPOSED)
```

### Setting Stream Taxonomy

Composed streams allow you to combine multiple primitive streams with custom weights:

```python
# Assuming you have multiple primitive streams
market_stream_id = generate_stream_id("market_performance")
tech_stream_id = generate_stream_id("tech_sector")
ai_stream_id = generate_stream_id("ai_innovation")

# Set taxonomy for the composed stream
client.set_taxonomy(
    tech_innovation_index,
    {
        market_stream_id: 0.4,  # 40% weight
        tech_stream_id: 0.3,    # 30% weight
        ai_stream_id: 0.3       # 30% weight
    },
    start_date=current_timestamp
)

# Get taxonomy information for the composed stream
taxonomy = client.describe_taxonomy(tech_innovation_index)
if taxonomy:
    print(f"Stream: {taxonomy['stream_id']}")
    for child in taxonomy['child_streams']:
        print(f"  Child: {child.stream['stream_id']}, Weight: {child.weight}")
```

### Stream Visibility and Access Control

Control who can read or compose your streams:

```python
# Set read visibility (public or private)
client.set_read_visibility(stream_id, "private")

# Allow specific wallets to read a private stream
client.allow_read_wallet(stream_id, "0x1234...")

# Set compose visibility for composed streams
client.set_compose_visibility(stream_id, "private")
```

### Stream Lifecycle Management

```python
# Destroy a stream when no longer needed
client.destroy_stream(stream_id)
```

### Best Practices

- Use `generate_stream_id()` to create unique, deterministic stream IDs
- Always handle stream creation and deletion carefully
- Consider stream visibility and access control
- Use composed streams to create complex, derived economic indicators

For a comprehensive example demonstrating the full stream lifecycle, refer to our [Complex Example](./examples/complex_example/README.md).

## Transaction Ledger Queries

Query transaction history, fees, and distributions for auditing and analytics.

```python
# Get transaction details
tx_event = client.get_transaction_event("0xabcdef...")
print(f"Method: {tx_event['method']}, Fee: {tx_event['fee_amount']} wei")

# List fees paid by wallet
wallet = client.get_current_account()
entries = client.list_transaction_fees(
    wallet=wallet,
    mode="paid",  # "paid", "received", or "both"
    limit=10
)
```

**📖 For complete documentation including parameters, return types, pagination, filtering modes, and real-world examples, see the [Transaction Ledger section](./docs/api-reference.md#transaction-ledger) in the API Reference.**

## Data Attestations

Request validator-signed proofs of query results for use in smart contracts and external applications.

### Quick Example

```python
from trufnetwork_sdk_py.client import TNClient
import time

client = TNClient("https://gateway.mainnet.truf.network", "YOUR_PRIVATE_KEY")

data_provider = "0x4710a8d8f0d845da110086812a32de6d90d7ff5c"
stream_id = "stai0000000000000000000000000000"

# Request attestation of the stream's latest record
request_tx_id = client.request_attestation(
    data_provider=data_provider,
    stream_id=stream_id,
    action_name="get_last_record",
    args=[data_provider, stream_id, None, None, False],  # before, frozen_at, use_cache
    max_fee="40000000000000000000",  # 40 TRUF (18 decimals), the attestation fee
)

# Wait for validator signature (poll every 2 seconds)
for _ in range(15):
    payload = client.get_signed_attestation(request_tx_id)
    if len(payload) > 65:
        break
    time.sleep(2)

# Verify signature and get validator address
verification = client.verify_attestation_signature(payload)
print(f"Validator Address: {verification['validator_address']}")

# Parse the attestation payload
parsed = client.parse_attestation_payload(verification['canonical_payload'])
print(f"Data Provider: {parsed.data_provider}")
print(f"Block Height: {parsed.block_height}")
print(f"Query returned {len(parsed.result)} rows")

# Use signed payload in smart contract
print(f"Signed attestation: {payload.hex()}")
```

Attest a single-row read such as `get_last_record` or `get_first_record`. The node refuses the multi-row actions `get_record`, `get_index` and `get_index_change` for attestation. Every request costs 40 TRUF and needs no role.

### Complete Workflow

See the [Attestation Example](./examples/attestation/) for a comprehensive guide including:
- Requesting attestations
- Polling for validator signatures
- Retrieving signed payloads
- Verifying signatures and extracting validator addresses
- Parsing attestation payloads
- Displaying attested query results
- Listing attestation metadata

### API Methods

| Method | Description |
|--------|-------------|
| `request_attestation()` | Submit attestation request and return transaction ID |
| `get_signed_attestation()` | Retrieve signed payload by transaction ID |
| `verify_attestation_signature()` | Verify signature and extract validator address |
| `parse_attestation_payload()` | Parse attestation payload into structured data |
| `list_attestations()` | List attestation metadata with filtering and pagination |

For detailed API documentation and examples, see [examples/attestation/README.md](./examples/attestation/README.md).

## Quick Reference

### Common Operations

| Operation | Method |
|-----------|--------|
| Deploy primitive stream | `client.deploy_stream(stream_id, STREAM_TYPE_PRIMITIVE)` |
| Deploy composed stream | `client.deploy_stream(stream_id, STREAM_TYPE_COMPOSED)` |
| Insert records | `client.insert_record(stream_id, {"date": timestamp, "value": value})` |
| Get stream data | `client.get_records(stream_id, date_from=from_ts, date_to=to_ts)` |
| Set stream taxonomy | `client.set_taxonomy(stream_id, {child_id: weight}, start_date)` |
| Get stream taxonomy | `client.describe_taxonomy(stream_id, latest_version=True)` |
| Destroy stream | `client.destroy_stream(stream_id)` |
| Request attestation | `client.request_attestation(data_provider, stream_id, action_name, args)` |
| Get signed attestation | `client.get_signed_attestation(request_tx_id)` |
| List attestations | `client.list_attestations(requester=bytes, limit=10)` |
| Get transaction event | `client.get_transaction_event(tx_id)` |
| List transaction fees | `client.list_transaction_fees(wallet, mode="paid", limit=20)` |

### Key Constants

- `STREAM_TYPE_PRIMITIVE` - Raw data streams
- `STREAM_TYPE_COMPOSED` - Aggregated streams with taxonomy
- `TaxonomyDetails` - Taxonomy information with child streams and weights

## Local Node Testing and Development

This section describes how to set up a local development environment, including running a local node for testing and running the SDK's test suite.

### Setting Up a Local Node for Development

For development and testing, you can run a local TRUF.NETWORK node. This will start a node with a fresh, empty database.

**Prerequisites:**

- Docker
- Docker Compose
- Git

**Steps:**

1.  **Clone the TN Node Repository:**

    ```bash
    git clone https://github.com/trufnetwork/node.git
    cd node
    ```

2.  **Start the Local Node:**

    ```bash
    # Start the node in development mode
    task single:start
    ```

    When your local node is running, you can connect to it from the SDK by initializing the `TNClient` with the local node's URL, which is typically `http://localhost:8484`.

    > **Note:** Note: Setting up a local node as described above will initialize an empty database. This setup is primarily for testing the technology or development purposes. If you are a node operator and wish to sync with the TRUF.NETWORK to access real data, please follow the [Node Operator Guide](https://github.com/trufnetwork/node/blob/main/docs/node-operator-guide.md#7-verify-node-synchronization) for instructions on connecting to the network and syncing data.

3.  **Connecting the SDK to the Local Node:**

    When your local node is running, initialize the `TNClient` with the local node's URL:

    ```python
    from trufnetwork_sdk_py.client import TNClient

    # Connect to a local node
    client = TNClient("http://localhost:8484", "YOUR_PRIVATE_KEY")
    ```

### Verifying Node Synchronization

When running a local node connected to the network (e.g., as a node operator), it's crucial to ensure it's fully synchronized before querying data. Use the following command to check node status:

```bash
kwild admin status
```

> **Note:** This command is not needed if you are running a local setup for development without connecting to the main network.

### Running the SDK Test Suite

1.  First, ensure you have a local node image available. Follow the steps in "Setting Up a Local Node" to build and start the node once.
2.  Stop the TN Node container if it is running, but do not remove the Docker image as it is needed for the tests.
3.  Before running the tests, make sure the TN Node is not running.
    The tests will start a TN Node in the background and stop it after
    the tests are finished.
4.  Run the tests using `pytest`:
    ```bash
    # Run a specific test file
    python -m pytest tests/<test_file>.py
    ```

## Resources

- [Node Repository](https://github.com/trufnetwork/node): For building and running a local node for testing.
- [Basic Example: Reading a Stream](./examples/README.md): Learn how to connect and read records from an existing stream.
- [Advanced Example: Full Stream Lifecycle](./examples/complex_example/README.md): A comprehensive walkthrough of the entire stream lifecycle.
- **[API Reference](./docs/api-reference.md)**: Detailed documentation of the SDK's public API.
