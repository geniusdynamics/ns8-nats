#!/bin/bash

#
# Copyright (C) 2023 Nethesis S.r.l.
# Copyright (C) 2026 Genius Dynamics
# SPDX-License-Identifier: GPL-3.0-or-later
#

# Terminate on error
set -e

# Prepare variables for later use
images=()
# The image will be pushed to GitHub container registry
repobase="${REPOBASE:-ghcr.io/geniusdynamics}"
# Configure the image name
reponame="nats"
# Node.js 25+ no longer ships Corepack, install it from npm
# renovate: datasource=npm packageName=corepack
corepack_version=0.36.0

# Create a new empty container image
container=$(buildah from scratch)

# Reuse existing nodebuilder-nats container, to speed up builds
if ! buildah containers --format "{{.ContainerName}}" | grep -q nodebuilder-nats; then
    echo "Pulling NodeJS runtime..."
    buildah from --name nodebuilder-nats -v "${PWD}:/usr/src:Z" docker.io/library/node:26.13.1-slim
    buildah run nodebuilder-nats sh -c "npm install -g corepack@${corepack_version} && corepack enable"
fi

echo "Build static UI files with node..."
buildah run \
    --workingdir=/usr/src/ui \
    --env="NODE_OPTIONS=--openssl-legacy-provider" \
    nodebuilder-nats \
    sh -c "yarn install && yarn build"

# Add imageroot directory to the container image
buildah add "${container}" imageroot /imageroot
buildah add "${container}" ui/dist /ui
# - traefik@node:routeadm: route of the optional NUI dashboard (behind
#   oauth2-proxy)
# - idp@any:clientadm: register the dashboard OIDC client on an ns8-idp
#   instance (register-client)
# - cluster:accountconsumer: bind the user domain of the ns8-idp realm,
#   required by register-client
# - three TCP ports: NATS clients (published on the node cluster VPN
#   address and on loopback only; the cluster VPN is in the trusted firewall
#   zone, so no public port is opened), monitoring (loopback) and dashboard
#   (loopback, Traefik upstream)
# - rootless module; nats-data holds the JetStream store and can be placed
#   on an additional disk
# - pinned images: Renovate tracks the org.nethserver.images label
buildah config --entrypoint=/ \
    --label="org.nethserver.authorizations=traefik@node:routeadm idp@any:clientadm cluster:accountconsumer" \
    --label="org.nethserver.tcp-ports-demand=3" \
    --label="org.nethserver.rootfull=0" \
    --label="org.nethserver.min-core=3.20.1" \
    --label="org.nethserver.volumes=nats-data" \
    --label="org.nethserver.images=docker.io/library/nats:2.15.3-alpine3.22 ghcr.io/nats-nui/nui:0.10.0 quay.io/oauth2-proxy/oauth2-proxy:v7.15.6" \
    "${container}"
# Commit the image
buildah commit "${container}" "${repobase}/${reponame}"

# Append the image URL to the images array
images+=("${repobase}/${reponame}")

#
# NOTICE:
#
# It is possible to build and publish multiple images.
#
# 1. create another buildah container
# 2. add things to it and commit it
# 3. append the image url to the images array
#

#
# Setup CI when pushing to Github. 
# Warning! docker::// protocol expects lowercase letters (,,)
if [[ -n "${CI}" ]]; then
    # Set output value for Github Actions
    printf "images=%s\n" "${images[*],,}" >> "${GITHUB_OUTPUT}"
else
    # Just print info for manual push
    printf "Publish the images with:\n\n"
    for image in "${images[@],,}"; do printf "  buildah push %s docker://%s:%s\n" "${image}" "${image}" "${IMAGETAG:-latest}" ; done
    printf "\n"
fi
