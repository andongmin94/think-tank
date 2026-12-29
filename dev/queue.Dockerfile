# Both stages use the same Python ABI. No models, study outputs, keys or agent CLIs.
FROM python:3.15.3-trixie@sha256:75ff2c421ef26d5a83ea3bfa5296d8fb66942745325809744f930547dc74067d AS native
COPY scripts/_tt3.c /src/_tt3.c
RUN cc -O2 -ffp-contract=off -fno-fast-math -shared -fPIC $(python3-config --includes) /src/_tt3.c -lm -o /src/_tt3.so

FROM python:3.15.3-slim-trixie@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
WORKDIR /opt/think-tank
COPY LICENSE ./
COPY scripts/ ./
COPY --from=native /src/_tt3.so ./
USER 65532:65532
ENTRYPOINT ["python", "-E", "-s", "-S", "-B", "-X", "utf8", "basis_queue.py"]
CMD ["--help"]
