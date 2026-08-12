# Postgres 16 with two extensions built from source and version-pinned for
# reproducibility:
#   - pgvector  : semantic retrieval (ANN over embeddings)
#   - Apache AGE: property-graph / openCypher traversal
#
# Building from a plain postgres:16 base avoids depending on the exact tag
# naming of apache/age or pgvector prebuilt images (which drift), and keeps both
# extensions pinned to known-good versions.
FROM postgres:16-bookworm

ARG PGVECTOR_TAG=v0.8.0
# Apache AGE maintains a release branch per Postgres major version.
ARG AGE_BRANCH=PG16

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        build-essential \
        git \
        ca-certificates \
        flex \
        bison \
        postgresql-server-dev-16; \
    \
    # --- pgvector ---
    git clone --branch "${PGVECTOR_TAG}" --depth 1 https://github.com/pgvector/pgvector.git /tmp/pgvector; \
    make -C /tmp/pgvector; \
    make -C /tmp/pgvector install; \
    \
    # --- Apache AGE ---
    git clone --branch "${AGE_BRANCH}" --depth 1 https://github.com/apache/age.git /tmp/age; \
    make -C /tmp/age PG_CONFIG=/usr/lib/postgresql/16/bin/pg_config; \
    make -C /tmp/age PG_CONFIG=/usr/lib/postgresql/16/bin/pg_config install; \
    \
    # --- slim down ---
    rm -rf /tmp/pgvector /tmp/age; \
    apt-get purge -y --auto-remove build-essential git flex bison postgresql-server-dev-16; \
    rm -rf /var/lib/apt/lists/*

# Init scripts run (in filename order) the first time the data volume is empty.
COPY init/ /docker-entrypoint-initdb.d/
