# Pinned by digest, so every rebuild starts from the same image.
FROM {base_image}
# git fetches the base commit; the rest are tugboat.toml [image] packages, which the tests need.
RUN apt-get update && apt-get install -y --no-install-recommends git {packages} \
 && rm -rf /var/lib/apt/lists/*
WORKDIR {workdir}
# Only the base commit is fetched and the remote is dropped: no later history for the agent.
RUN git init -q . \
 && git remote add origin {url}.git \
 && git fetch -q --depth 1 origin {base_commit} \
 && git checkout -q FETCH_HEAD \
 && git remote remove origin
# pytest {pytest}: tugboat.toml [image] pytest, the version the repository itself pins at this commit.
RUN pip install --no-cache-dir -e . "pytest=={pytest}"
ENV PYTHONHASHSEED=0 LANG=C.UTF-8
