ARG IDE_IMAGE=gitpod/openvscode-server:1.105.1
FROM $IDE_IMAGE AS upstream
FROM python:3.11-slim-bookworm
ENV OPENVSCODE_SERVER_ROOT=/home/.openvscode-server HOME=/home/abstract-profile LANG=C.UTF-8
RUN useradd --uid 1000 --home-dir /home/abstract-profile --create-home --shell /bin/bash openvscode-server \
    && mkdir -p /home/abstract-extensions /home/workspace \
    && chown openvscode-server:openvscode-server /home/abstract-extensions /home/workspace
COPY --from=upstream /home/.openvscode-server /home/.openvscode-server
COPY playground/defaults/package.json /home/.openvscode-server/extensions/abstract-lab-defaults/package.json
COPY playground/artifacts/abstract_lang-0.2.0-py3-none-any.whl /tmp/abstract-wheel/
RUN python3 -m pip install --no-index /tmp/abstract-wheel/*.whl && rm -r /tmp/abstract-wheel
USER openvscode-server
WORKDIR /home/workspace
COPY playground/artifacts/abstract-lang-0.2.0.vsix /tmp/abstract.vsix
RUN /home/.openvscode-server/bin/openvscode-server --extensions-dir /home/abstract-extensions --install-extension /tmp/abstract.vsix
EXPOSE 3000
ENTRYPOINT ["/home/.openvscode-server/bin/openvscode-server", "--host", "0.0.0.0", "--without-connection-token", "--extensions-dir", "/home/abstract-extensions"]
