# One throwaway browser per run. Holds no secrets; runs on a per-run internal network that reaches only the target.
# PW must equal the Playwright *driver* version bundled in the worker's Python package (qa.worker.sandbox.DRIVER_VERSION).
# Everything is installed at build time because the sandbox has no internet when it runs.
ARG PW=1.65.1
FROM mcr.microsoft.com/playwright:v${PW}-noble
ARG PW
RUN npm install -g playwright@${PW} && npm cache clean --force
USER pwuser
EXPOSE 3000
CMD ["playwright", "run-server", "--port", "3000", "--host", "0.0.0.0", "--max-clients", "1"]
