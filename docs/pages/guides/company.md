---
title: "At work, with a private GitLab"
description: "Roll out cargo green in a company: GitLab CI, the GitLab container registry, a shared BuildKit builder and a team-wide cache."
---

# At work, with a private GitLab

Your company hosts its code on a private GitLab. A dozen developers and every CI pipeline build the
same Rust workspace, and the same few hundred crates, all day. This guide sets up one cache that CI
writes and everyone reads, kept in your GitLab's container registry, behind your own access
controls. Nothing leaves your network.

The examples use `gitlab.acme.internal`, with its registry at `registry.acme.internal`, and a
project `platform/payments`. Swap in your own.

## What runs where

* **`cargo green`** runs where `cargo` runs: laptops, CI jobs.
* **BuildKit** compiles. It runs in a `docker` daemon (local, or Docker-in-Docker in CI) or as a
  shared `buildkitd` on a build server.
* **The cache** is a set of images in a registry, here GitLab's own:
  `registry.acme.internal/platform/payments/cargo-green-cache`.

## Read the cache from everywhere

In the workspace's `Cargo.toml`, name the cache everyone reads:

```toml
[package.metadata.green]
cache-from-images = [ "docker-image://registry.acme.internal/platform/payments/cargo-green-cache" ]
```

Developers log in to the registry once, with a personal access token that has `read_registry`:

```shell
docker login registry.acme.internal
```

Then, on each laptop:

```shell
cargo install --locked cargo-green
{ cargo green supergreen setup 2>/dev/null || true; } | sudo /bin/sh -xe
cargo clean
cargo green build
```

## A CI image

CI jobs need Rust, a `docker` client with `buildx`, and `cargo-green`. Build that image once and
keep it in the registry, next to the project:

```dockerfile
# ci/rust.Dockerfile
FROM docker.io/library/rust:1.100-slim-trixie
COPY --from=docker.io/library/docker:cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker.io/library/docker:cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
RUN cargo install --locked cargo-green
```

```shell
docker build -t registry.acme.internal/platform/payments/ci-rust:1.100 -f ci/rust.Dockerfile .
docker push registry.acme.internal/platform/payments/ci-rust:1.100
```

The `rust` image keeps `$CARGO_HOME` at `/usr/local/cargo` already, which is where builds expect it.

## GitLab CI, with Docker-in-Docker

Jobs get a `docker` daemon as a service, over TLS. Only pipelines of the default branch write the
cache: merge requests read it and can't poison it.

```yaml
# .gitlab-ci.yml
default:
  image: $CI_REGISTRY_IMAGE/ci-rust:1.100
  services:
    - name: docker:dind
      alias: docker
  before_script:
    - echo "$CI_REGISTRY_PASSWORD" | docker login -u "$CI_REGISTRY_USER" --password-stdin "$CI_REGISTRY"
    - cargo green supergreen setup

variables:
  DOCKER_HOST: tcp://docker:2376
  DOCKER_TLS_CERTDIR: /certs
  DOCKER_TLS_VERIFY: "1"
  DOCKER_CERT_PATH: /certs/client

test:
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
      variables:
        CARGOGREEN_CACHE_TO_IMAGES: docker-image://$CI_REGISTRY_IMAGE/cargo-green-cache
    - when: on_success
  script:
    - cargo green fetch --locked
    - cargo green clippy --frozen --all-targets -- -D warnings
    - cargo green test --frozen
```

* Docker-in-Docker needs [privileged runners](https://docs.gitlab.com/ci/docker/using_docker_build/).
  If yours aren't, use a shared builder, below.
* With `$DOCKER_HOST` set, `cargo green` creates a builder in that daemon and pools its connections
  to it. See [`$BUILDX_BUILDER`](../configuration.md#buildx_builder).
* `$CI_REGISTRY_IMAGE` is `registry.acme.internal/platform/payments`, the same image laptops read.

## Or: one shared builder for everyone

A Docker-in-Docker job starts with an empty builder and relies on the registry cache alone. A
long-lived BuildKit daemon on a build server keeps its own cache between jobs, and laptops can use
it too, to compile on a bigger machine. Run `buildkitd` there with
[TLS](https://docs.docker.com/build/builders/drivers/remote/), then point `cargo green` at it:

```yaml
# .gitlab-ci.yml (no dind service, no privileged runner)
variables:
  BUILDKIT_HOST: tcp://buildkit.acme.internal:1234
  CARGOGREEN_BUILDKIT_TLSDIR: /certs/buildkit   # ca.pem, cert.pem, key.pem
```

```shell
# On a laptop: compile there, run here
export BUILDKIT_HOST=tcp://buildkit.acme.internal:1234
export CARGOGREEN_BUILDKIT_TLSDIR=~/.config/buildkit/certs
cargo green test
```

Or reach a build server's `docker` daemon over SSH: see [compile on a bigger machine](remote.md).

## Behind a proxy, with your own images

Builds start from a base image pulled from Docker Hub, through public mirrors by default. Point them
at your registry's proxy instead, and at a base image of your own, carrying your CA certificates and
system libraries:

```toml
[package.metadata.green]
registry-mirrors = [ "registry.acme.internal/dockerhub-proxy" ]
base-image = "docker-image://registry.acme.internal/platform/rust-base:trixie"
add.apt = [ "libpq-dev", "pkg-config" ]
```

`$HTTP_PROXY`, `$HTTPS_PROXY` and `$NO_PROXY` are passed on to builds. See
[`registry-mirrors`](../configuration.md#cargogreen_registry_mirrors),
[`base-image`](../configuration.md#cargogreen_base_image) and
[`add.apt`](../configuration.md#cargogreen_add_apt).

## Dependencies that need the network

Builds run without network. A `-sys` crate whose build script downloads a library fails until it's
granted access, by name and maybe version:

```toml
[package.metadata.green.deps.'libduckdb-sys@1.4']
network = true
```

Review these grants like you review dependencies: a build script with network access can send
whatever it can read in its sandbox. See [security](../security.md) and
[crate version expressions](../crate-version-expressions.md).

!!! warning "Not supported yet: private git dependencies and private registries"
    Dependencies on your own git repositories (`git = "ssh://git@gitlab.acme.internal/…"`) and
    crates from a registry other than crates.io don't build with `cargo green` yet: builds fetch
    them without your credentials. Crates of your own workspace, and `path` dependencies, are fine.
    It's on the [roadmap](https://github.com/fenollp/supergreen/blob/main/ROADMAP.md); if you need
    it, [say so](https://github.com/fenollp/supergreen/issues).

## Checklist

* [x] `cache-from-images` in `Cargo.toml`, readable by every developer and job
* [x] only default-branch pipelines set `CARGOGREEN_CACHE_TO_IMAGES`
* [x] a CI image with Rust, `docker`, `buildx` and `cargo-green`
* [x] registry mirrors and base image from your own registry, if you can't reach Docker Hub
* [x] network grants reviewed like dependencies
* [x] `cargo green supergreen doctor` passes on laptops and in CI
