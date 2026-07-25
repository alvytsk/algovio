# A shell plus the `garage` CLI, for one-shot cluster bootstrap.
#
# The Garage runtime image is deliberately minimal and has no shell, so the
# binary is copied into a small Alpine image instead. Same binary, same
# version — only the surrounding userland differs.

FROM dxflrs/garage:v1.0.1 AS garage

FROM alpine:3.21

COPY --from=garage /garage /usr/local/bin/garage
COPY infrastructure/garage/init.sh /usr/local/bin/garage-init.sh
RUN chmod +x /usr/local/bin/garage-init.sh

ENTRYPOINT ["/usr/local/bin/garage-init.sh"]
