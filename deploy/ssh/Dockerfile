FROM alpine:3.22

RUN apk add --no-cache openssh-client netcat-openbsd

COPY forward.sh /usr/local/bin/forward.sh
RUN chmod 0755 /usr/local/bin/forward.sh

ENTRYPOINT ["/usr/local/bin/forward.sh"]
