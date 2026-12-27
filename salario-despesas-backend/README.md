# Serviço do assistente (FastAPI + Groq)

Recebe um resumo numérico do mês e a pergunta da pessoa, chama o modelo Llama no Groq e devolve a resposta.

## Rodar no seu computador
    pip install -r requirements.txt
    set GROQ_API_KEY=sua_chave          (Windows)   |   export GROQ_API_KEY=sua_chave   (Mac/Linux)
    set ALLOWED_ORIGINS=http://localhost:8000
    uvicorn main:app --reload

## Publicar (exemplo: Render)
- Novo Web Service a partir do repositório do backend.
- Build: `pip install -r requirements.txt`
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
- Variáveis: GROQ_API_KEY, ALLOWED_ORIGINS (endereço do seu site, sem barra no fim e sem o caminho).

## Endereços
- GET  /health  -> {"ok": true}
- POST /chat    -> {"resposta": "..."}  (aceita só o formato definido em main.py)
