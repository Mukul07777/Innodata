# Runner image: Harbor 0.25.0 plus the Docker CLI, so Harbor can start task containers on this
# machine's Docker. Every platform uses it the same way. On Windows it is also needed because
# Smart App Control can block the native libraries Harbor installs from PyPI.
FROM docker:29-cli AS docker

FROM python:3.12-slim-bookworm AS runner
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
RUN pip install --no-cache-dir "harbor==0.25.0"
ENTRYPOINT ["harbor"]
