# Tool gateway image. Build from the repo root:
#   docker build -f rust/ap-gateway/Dockerfile -t agent-platform-gateway .
FROM rust:1-slim-bookworm AS build
WORKDIR /src
COPY rust ./rust
RUN cargo build --release --locked -p ap-gateway --manifest-path rust/Cargo.toml

FROM gcr.io/distroless/cc-debian12:nonroot
WORKDIR /app
COPY --from=build /src/rust/target/release/ap-gateway /app/ap-gateway
COPY networks ./networks
COPY safety/policies ./safety/policies
ENV GATEWAY_BIND=0.0.0.0:8090 \
    GATEWAY_AUDIT_DB=/data/gateway-audit.db
USER nonroot
EXPOSE 8090
ENTRYPOINT ["/app/ap-gateway"]
