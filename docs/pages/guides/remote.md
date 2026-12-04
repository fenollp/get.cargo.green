---
title: "Compile on a bigger machine"
description: "Build Rust on a remote machine over SSH with cargo green, and run the result locally."
---

# Compile on a bigger machine

Your laptop is fine for writing code and less so for compiling it. You have SSH access to a beefier
box (a workstation under the desk, a cloud VM, a shared build server) that runs `docker`. With
`cargo green`, the box compiles and your laptop gets the results: binaries, test executables, all
of `target/`. Nothing else to install there.

## Over SSH

Say `~/.ssh/config` knows the box as `extra-oomph`:

```shell
DOCKER_HOST=ssh://extra-oomph cargo green test
```

The tests compile over there, then run here. Same for anything else:

```shell
DOCKER_HOST=ssh://extra-oomph cargo green build --release
DOCKER_HOST=ssh://extra-oomph cargo green run --bin server
```

* `cargo green` uses your `ssh` command, so your `~/.ssh/config` applies: aliases, `ProxyJump`,
  `IdentityFile`, …
* Use an `ssh-agent`, or a key without a passphrase: a few connections get opened, each would prompt.
* A build opens many connections, at least one per crate. `cargo green` pools them, so the whole
  build only pays for a few SSH handshakes.

## Make it stick

With a [docker context](https://docs.docker.com/engine/manage-resources/contexts/), every
`cargo green` command builds over there, no variable needed:

```shell
docker context create extra-oomph --docker host=ssh://extra-oomph
docker context use extra-oomph

cargo green build
```

Or scope it to one project with [direnv](https://direnv.net/):

```shell
# .envrc
export DOCKER_HOST=ssh://extra-oomph
```

## Each daemon its builder

`cargo green` manages a BuildKit builder for each daemon it builds with, named after it, and keeps
it up to date. Switching between your laptop and the box doesn't re-create builders back and forth,
and each keeps its own build cache.

```shell
DOCKER_HOST=ssh://extra-oomph cargo green supergreen builder   # inspect the box's builder
cargo green supergreen builder                                   # and the local one
```

To use a builder of your own instead, see [`$BUILDX_BUILDER`](../configuration.md#buildx_builder).

## A bare BuildKit daemon

No `docker` over there, only `buildkitd`? Point `$BUILDKIT_HOST` at it, over SSH or TCP with TLS:

```shell
BUILDKIT_HOST=ssh://extra-oomph cargo green build

export BUILDKIT_HOST=tcp://buildkit.example.com:1234
export CARGOGREEN_BUILDKIT_TLSDIR=~/.config/buildkit/certs   # ca.pem, cert.pem, key.pem
cargo green build
```

## Share the box with your CI

The box's builder keeps its cache, so a second build of the same crate, by anyone using the box,
is a cache hit. Add a registry cache to share it further: see [caching](../caching.md) and
[at work, with a private GitLab](company.md).

!!! note
    Only compiling is remote: tests, benchmarks and `cargo green run` execute on your machine.
    Images the box needs (such as a custom [`base-image`](../configuration.md#cargogreen_base_image))
    must be reachable from it.

**See also:** [remote execution](../remote-execution.md), [`$BUILDX_BUILDER`](../configuration.md#buildx_builder).
