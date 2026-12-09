# driftguard

Zero-dependency API contract drift and frontend reference impact CLI.

## What It Checks
- **Removed fields** (`FAIL`)
- **Type changes** across payload/contract shapes (`FAIL` on incompatible types, `WARN` on nullability shifts)
- **Added fields** (`PASS`)
- **Frontend impact scan** (`--frontend ./src`) showing where removed or type-changed field names appear in code

## Usage
    driftguard before.json after.json --frontend ./src
    driftguard before.json after.json --json
