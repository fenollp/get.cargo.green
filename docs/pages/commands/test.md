---
description: Build and run Rust tests with cargo green: test binaries built in sandboxes and cached.
lede: Build your tests out of the cache, then run them.
---

`cargo green test` builds your test binaries like [`cargo green build`](build.md), every crate in a
sandbox and cached, then runs them on your machine, as `cargo test` does. On a fresh CI runner,
the build part is mostly downloads.

## With cargo green

```shell
cargo green test
cargo green test --workspace --locked
cargo green test my_module::some_test -- --nocapture

# Short form
cargo green t
```

Compile the tests on a bigger machine, run them locally:

```shell
DOCKER_HOST=ssh://build-box cargo green test
```

Like the look of it? Make it invisible:

```shell
alias cargo='cargo green'
cargo test
```

!!! warning "Not sandboxed"
    Tests, benchmarks and doctests run on your machine, malicious code included. See the
    [security model](security.md).

**See also:** [`cargo green bench`](bench.md), [remote execution](remote-execution.md).
