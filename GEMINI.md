# Project Rules: btc-watchonly

## 1. Core Context & Target Stack
- **Stack**: Python 3.12 (`./venv`), FastAPI, Uvicorn, SQLite (`wallet_meta.db`), Vanilla JS + Tailwind CSS + Cytoscape.js/D3.js (target architecture; root `*.py` files are current RPC prototypes).
- **Nodes**: Local Umbrel full node only (`Bitcoin Core RPC :8332`, `Electrs TCP :50001`).
- **Reference**: Match RPC/Electrs patterns from `test_rpc.py`, `check_balance.py`, `get_address.py` (and `test_electrs.py` once added).
- **Env**: Load config from `.env` (reference `.env.example` for key names; never hardcode credentials in new code).
- **Security**: Watch-Only only (`disable_private_keys=True`). Bind server to `127.0.0.1` only. Never store private keys/seeds or call external 3rd-party APIs/CDNs (bundle frontend vendor assets locally).

## 2. File Exploration & Context Saving
- **Forbidden paths**: NEVER read, list, or search `venv/`, `__pycache__/`, `.git/`, `*.db`, `*.psbt`, or `.env` (executing `./venv/bin/python` or `./venv/bin/pip` is allowed).
- **Targeted reads**: Do not recursively scan the whole repo. Read only specific files in `backend/`, `frontend/`, or root `*.py` prototypes when needed.
- **Partial reads**: Use line ranges (`StartLine`/`EndLine`) for edits; do not load unrelated files into context.

## 3. Response & Code Output Style
- **Concise reports**: Skip greetings, filler, and praise. Report only results and key changes in <= 3 lines.
- **No full-file dumps**: Edit files directly via tools; report only modified file paths and function/symbol names.
- **Minimal patches**: Fix bugs at the root cause with minimal changes; never rewrite working architecture unnecessarily.

## 4. Bitcoin Core & Electrs Constraints
- **Balances**: Always use `getbalances` (NEVER `getwalletinfo['balance']`).
- **`importdescriptors` timestamp**: Allow only `"now"` or integer Unix timestamp (including `0`).
- **Extended pubkeys**: Convert `ypub`/`zpub`/`Ypub`/`Zpub` via SLIP-132 to standard `xpub`/`tpub` and attach checksum via `getdescriptorinfo` before importing.
- **`walletcreatefundedpsbt`**: Pass `fee_rate` (`sat/vB`) in `options`, and `bip32derivs=True` as the 5th positional argument (not inside `options`).
- **External raw tx**: If Core `getrawtransaction` fails (`txindex=0`), fallback to Electrs `blockchain.transaction.get` + `decoderawtransaction`.
