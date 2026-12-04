---
description: Build and run a Rust binary with cargo green: built in sandboxes and cached, run on your machine.
lede: Build your binary out of the cache, then run it.
---

`cargo green run` builds the binary like [`cargo green build`](build.md), then runs it on your
machine, as `cargo run` does.

## With cargo green

```shell
cargo green run
cargo green run --release --bin server -- --port 8080
cargo green run --example demo

# Short form
cargo green r
```

Compile on a beefier machine and run the result locally:

```shell
DOCKER_HOST=ssh://build-box cargo green run --release
```

!!! warning "Not sandboxed"
    What you run isn't sandboxed: it runs as you, with your files and your network. See the
    [security model](security.md).

**See also:** [remote execution](remote-execution.md).
