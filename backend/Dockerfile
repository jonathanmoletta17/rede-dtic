FROM python:3.11-slim

WORKDIR /app

# Instalar dependências de sistema (incluindo libsnmp-dev para easysnmp no futuro)
RUN apt-get update && apt-get install -y \
    gcc \
    libsnmp-dev \
    snmp \
    nmap \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependências Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar o código da aplicação
COPY . .

# Comando padrão (pode ser sobrescrito pelo docker-compose para rodar o arq)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
