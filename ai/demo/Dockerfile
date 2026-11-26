# Reuse the exact local AI training environment. Add backend database dependencies.
FROM nitra-ai-research:local
COPY backend/requirements.txt /tmp/nitra-backend-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/nitra-backend-requirements.txt
WORKDIR /workspace
ENV PYTHONPATH=/workspace/backend:/workspace
CMD ["python", "-m", "app.scripts.run_demo_forecast"]
