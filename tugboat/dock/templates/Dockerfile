# Pinned by digest, so every rebuild starts from the same image.
FROM {base_image}
# less: click's pager tests run it, as on click's own CI.
RUN apt-get update && apt-get install -y --no-install-recommends git less \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app/click
# Only the base commit is fetched and the remote is dropped: no later history for the agent.
RUN git init -q . \
 && git remote add origin {url}.git \
 && git fetch -q --depth 1 origin {base_commit} \
 && git checkout -q FETCH_HEAD \
 && git remote remove origin
# pytest {pytest} is the version in click's own uv.lock at this commit.
RUN pip install --no-cache-dir -e . "pytest=={pytest}"
ENV PYTHONHASHSEED=0 LANG=C.UTF-8
