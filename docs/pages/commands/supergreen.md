---
description: cargo green supergreen: set up, inspect and diagnose cargo green, its settings, cache and builder.
lede: Set up, inspect and diagnose cargo green itself: its settings, its cache and its builder.
---

`cargo green supergreen` is the one subcommand of `cargo green` that isn't `cargo`'s.

## Usage

{{ usage }}

## Examples

Set up a machine (the toolchain's `$CARGO_HOME` must be reachable where builds expect it):

```shell
{ cargo green supergreen setup 2>/dev/null || true; } | sudo /bin/sh -xe
cargo green supergreen doctor
```

See which values are in use, and what each means:

```shell
cargo green supergreen env
cargo green supergreen env CARGOGREEN_BASE_IMAGE 2>/dev/null
cargo green supergreen doc CARGOGREEN_DEPS_NETWORK
```

Show the base stage builds start from, OS packages included:

```shell
cargo green supergreen show-rust-base 2>/dev/null
```

Manage the BuildKit builder:

```shell
cargo green supergreen builder                    # inspect it
cargo green supergreen builder recreate --clean   # start over, empty cache
BUILDX_BUILDER=mine cargo green supergreen builder create
```

Push the cache images:

```shell
CARGOGREEN_CACHE_IMAGES=docker-image://ghcr.io/me/my-project cargo green supergreen push
```

**See also:** [configuration](configuration.md), [`$BUILDX_BUILDER`](configuration.md#buildx_builder).
