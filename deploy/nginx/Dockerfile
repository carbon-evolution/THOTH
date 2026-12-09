# The dashboard's web server: the upstream unprivileged nginx image plus Alpine security
# updates published after it was built. Config and the static dashboard are mounted read-only.
FROM nginxinc/nginx-unprivileged:1.31-alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e
USER root
RUN apk upgrade --no-cache
USER 101
