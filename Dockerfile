FROM python:3.12-slim
WORKDIR /app
RUN useradd --create-home --uid 10001 seedlit
COPY requirements-public.txt ./
RUN pip install --no-cache-dir -r requirements-public.txt
COPY public_app.py ./
COPY seedlit/ seedlit/
COPY config/ config/
COPY docs/ docs/
USER seedlit
EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "public_app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]

