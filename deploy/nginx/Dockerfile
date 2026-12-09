# The dashboard's web server: the upstream unprivileged nginx image plus Alpine security
# updates published after it was built. Config and the static dashboard are mounted read-only.
FROM nginxinc/nginx-unprivileged:1.30-alpine
USER root
RUN apk upgrade --no-cache
USER 101
