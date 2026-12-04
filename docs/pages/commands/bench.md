---
description: Build and run Rust benchmarks with cargo green: compiled in sandboxes and cached.
lede: Build your benchmarks out of the cache, then run them.
---

`cargo green bench` builds your benchmarks with the `bench` profile, every crate in a sandbox and
cached, then runs them on your machine, as `cargo bench` does.

## With cargo green

```shell
cargo green bench
cargo green bench --bench parsing -- --save-baseline main
cargo green bench --no-run   # build only
```

!!! tip
    Run benchmarks on the machine you measure. With `DOCKER_HOST=ssh://…`, the compiling happens
    over there, the benchmark still runs here.

!!! warning "Not sandboxed"
    Benchmarks run on your machine. See the [security model](security.md).

**See also:** [`cargo green test`](test.md).
