# syntax=docker/dockerfile:1
ARG BUILDKIT_SBOM_SCAN_CONTEXT=true

# -----------------------------------------------------------------------------
#  Build Stage
#
#  We split the RUN layers to cache them separately to fasten the rebuild process
#  in case of build fails during multi-stage builds.
# -----------------------------------------------------------------------------
FROM alpine:latest AS build

# Install dependencies
RUN \
  apk update && \
  apk upgrade && \
  apk add --no-cache \
  alpine-sdk \
  build-base  \
  tcl-dev \
  tk-dev \
  mesa-dev \
  jpeg-dev \
  libjpeg-turbo-dev \
  # Libraries needed to statically link
  musl-dev zlib-static readline-static ncurses-static \
  # For build-time verification
  file binutils

# Optional compile-time flags (kept minimal to avoid breaking shared-lib steps in the build system)
ENV CFLAGS="-Os"

# Download latest release and untar it
RUN \
  wget \
  -O sqlite.tar.gz \
  https://www.sqlite.org/src/tarball/sqlite.tar.gz?r=release && \
  tar xvfz sqlite.tar.gz && \
  mkdir /source-input && mv sqlite.tar.gz /source-input/sqlite.tar.gz

# Configure and build only the CLI shell as a fully static binary
RUN \
  ./sqlite/configure --prefix=/usr --disable-shared --enable-static && \
  make clean && \
  # Generate amalgamation and shell sources only (no link yet)
  make sqlite3.c shell.c && \
  # Link the CLI as a fully static binary. Readline is not enabled, so no ncurses is required.
  cc -static -no-pie -Os -o /usr/bin/sqlite3 shell.c sqlite3.c -Wl,--as-needed -lz -lm && \
  # Strip debug info to reduce binary size
  strip --strip-unneeded /usr/bin/sqlite3

# Smoke test and verify the binary is truly static (no PT_INTERP header)
RUN \
  sqlite3 --version && \
  file $(which sqlite3) | grep 'statically linked' && \
  ldd $(which sqlite3) 2>&1 | grep 'Not a valid dynamic program' && \
  ! readelf -l $(which sqlite3) | grep -q 'INTERP'

# Copy the test script and run it
COPY --chmod=755 run-test.sh /run-test.sh

RUN /run-test.sh && cp /lib/apk/db/installed /build-installed && sqlite3 --version > /sqlite-version

# -----------------------------------------------------------------------------
#  Main Stage
# -----------------------------------------------------------------------------
FROM alpine:latest AS runtime

COPY --from=build /usr/bin/sqlite3 /usr/bin/sqlite3
COPY --chmod=755 run-test.sh /run-test.sh

# Ensure to be up-to-date (fix issue #32, CVE-2022-3996)
RUN apk update --no-cache && \
  apk upgrade --no-cache && \
  # Install tini to ensure that the default signal handlers work
  # (e.g., SIGTERM, SIGINT are handled correctly, not just SIGKILL)
  apk add --no-cache tini

# Create a user and group for SQLite3 to avoid: Dockle CIS-DI-0001
ENV \
  USER_SQLITE=sqlite \
  GROUP_SQLITE=sqlite
RUN \
  addgroup -S $GROUP_SQLITE && \
  adduser  -S $USER_SQLITE -G $GROUP_SQLITE

# Set user
USER $USER_SQLITE

# Run simple test
RUN /run-test.sh

# Set container's default entrypoint as `tini`
ENTRYPOINT ["/sbin/tini", "-g", "--"]

# Set container's default command as `sqlite3`
CMD ["/usr/bin/sqlite3"]

# Avoid: Dockle CIS-DI-0006
HEALTHCHECK \
  --start-period=1m \
  --interval=5m \
  --timeout=3s \
  CMD /usr/bin/sqlite3 --version || exit 1

# Collect corresponding sources separately, without adding build tools to runtime.
FROM alpine:latest AS licensing
RUN apk add --no-cache python3 curl abuild git
COPY --from=runtime /lib/apk/db/installed /runtime-installed
COPY --from=runtime /etc/alpine-release /alpine-release
COPY --from=build /build-installed /build-installed
COPY --from=build /source-input/sqlite.tar.gz /sqlite.tar.gz
COPY --from=build /sqlite-version /sqlite-version
COPY Dockerfile /project-Dockerfile
COPY scripts/collect-licenses.py /collect-licenses.py
RUN --mount=type=cache,target=/var/cache/distfiles python3 /collect-licenses.py

FROM scratch AS license-export
COPY --from=licensing /licensing /

FROM runtime
ARG BUILDKIT_SBOM_SCAN_STAGE=true
COPY --from=licensing /licensing /usr/share/sqlite3/licensing
COPY --chmod=644 LICENSES/README.md /usr/share/sqlite3/licensing/project/README.md
COPY --chmod=644 LICENSES/GPL-3.0-or-later.txt /usr/share/sqlite3/licensing/project/GPL-3.0-or-later.txt
COPY --chmod=644 LICENSE.md /usr/share/sqlite3/licensing/project/MIT.txt
RUN test -s /usr/share/sqlite3/licensing/packages.json && \
    test -r /usr/share/sqlite3/licensing/project/README.md && \
    test -r /usr/share/sqlite3/licensing/project/MIT.txt
