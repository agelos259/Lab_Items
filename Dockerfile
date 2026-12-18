FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["sh", "-c", "python seed_demo.py && python -m streamlit run lab_inventory.py --server.address=0.0.0.0 --server.port=8501"]
