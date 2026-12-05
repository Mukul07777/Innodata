# Pinned by digest, so every rebuild starts from the same image.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# git fetches the base commit; the rest are tugboat.toml [image] packages, which the tests need.
RUN apt-get update && apt-get install -y --no-install-recommends git less \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/click
# Only the base commit is fetched and the remote is dropped: no later history for the agent.
RUN git init -q . \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q FETCH_HEAD \
 && git remote remove origin
# pytest 9.0.2: tugboat.toml [image] pytest, the version the repository itself pins at this commit.
RUN pip install --no-cache-dir -e . "pytest==9.0.2"
ENV PYTHONHASHSEED=0 LANG=C.UTF-8
