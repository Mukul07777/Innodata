# Pinned by digest, so every rebuild starts from the same image.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# less: click's pager tests run it, as on click's own CI.
RUN apt-get update && apt-get install -y --no-install-recommends git less \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/click
# Only the base commit is fetched and the remote is dropped: no later history for the agent.
RUN git init -q . \
 && git remote add origin https://github.com/pallets/click.git \
 && git fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
 && git checkout -q FETCH_HEAD \
 && git remote remove origin
# pytest 9.0.2 is the version in click's own uv.lock at this commit.
RUN pip install --no-cache-dir -e . "pytest==9.0.2"
ENV PYTHONHASHSEED=0 LANG=C.UTF-8
