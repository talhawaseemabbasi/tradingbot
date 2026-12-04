# TradeMind runtime image.
# Base pinned by digest (Freqtrade 2026.11 with FreqAI; Python 3.14.10, LightGBM 4.7.0, pandas 3.1.1,
# numpy 2.5.5, scikit-learn 1.9.1, ccxt 4.5.94; linux/arm64 verified 2026-12-04).
FROM freqtradeorg/freqtrade:2026.11_freqai@sha256:3faf7ae7c1350347fc4174d3e61e4d9ceb42bf34bdc664a9564b26350cbfc78f

USER ftuser
COPY --chown=ftuser:ftuser requirements-docker.txt /tmp/requirements-docker.txt
RUN pip install --user --no-cache-dir -r /tmp/requirements-docker.txt

# Repo code is bind-mounted at /workspace by docker-compose; this copy makes the image usable alone.
COPY --chown=ftuser:ftuser backend /workspace/backend
COPY --chown=ftuser:ftuser user_data/strategies /workspace/user_data/strategies
COPY --chown=ftuser:ftuser user_data/freqaimodels /workspace/user_data/freqaimodels
ENV PYTHONPATH=/workspace/backend \
    PYTHONUNBUFFERED=1 \
    TRADEMIND_ROOT=/workspace
WORKDIR /workspace

ENTRYPOINT ["freqtrade"]
CMD ["--help"]
