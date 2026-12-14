# Central SEO

Instalação central para cadastrar domínios e importar o Search Console. Os sites continuam na hospedagem atual. O painel só mostra números que existem no banco: sem conexão, a tela fica desconectada.

Esta entrega cobre o cadastro de projetos, domínios e URLs e a integração de leitura com o Google Search Console. Rank tracking, auditoria técnica, alertas e o dashboard completo das etapas seguintes entram depois que a coleta real estiver validada.

## Subir na sua máquina

Na pasta `backend`:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Gere a chave que criptografa os tokens e cole em `TOKEN_ENCRYPTION_KEY`:

```powershell
.venv\Scripts\python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Se `TOKEN_ENCRYPTION_KEY` ficar vazio e o banco for SQLite, a API cria `backend/data/fernet.key` sozinha. Não apague esse arquivo: sem ele os tokens já gravados não abrem.

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

Na pasta `frontend`:

```powershell
npm install
npm run dev
```

Abra http://localhost:5173. O servidor do painel encaminha `/api` para http://localhost:8000. Com `SYNC_INLINE=true`, a sincronização manual roda na própria API e não precisa de Redis. A coleta diária automática usa o Celery e, nesse caso, Redis.

## Subir com Docker

Na raiz do projeto, copie `.env.example` para `.env`, preencha `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`, e rode:

```powershell
docker compose up --build
```

O Compose sobe PostgreSQL, Redis, a API, o worker, o agendador e o painel. A sincronização diária sai às 06:15 UTC.

Para cerca de 1.000 URLs, um VPS Linux com 2 a 4 vCPUs e 4 a 8 GB de RAM é um começo razoável. O robô fica nesse servidor e visita os sites por fora. O cPanel ou a Hostinger continuam só hospedando os sites.

## Credenciais OAuth no Google Cloud

1. Acesse https://console.cloud.google.com e crie ou selecione um projeto.
2. Em **APIs e serviços → Biblioteca**, ative **Google Search Console API**.
3. Em **APIs e serviços → Tela de consentimento OAuth**, escolha externo, informe o nome do aplicativo e o e-mail de suporte.
4. Adicione o escopo `https://www.googleapis.com/auth/webmasters.readonly`. É só leitura. Não peça escopos de escrita.
5. Em usuários de teste, inclua o e-mail Google que já é proprietário ou usuário das propriedades no Search Console.
6. Em **APIs e serviços → Credenciais → Criar credenciais → ID do cliente OAuth**, escolha **Aplicativo da Web**.
7. Em **URIs de redirecionamento autorizados**, cadastre exatamente:

   `http://localhost:8000/api/integrations/google/callback`

8. Copie o ID do cliente e a chave secreta para `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET`.
9. Reinicie a API, entre no painel, abra **Integrações** e conecte a conta. Aceite o consentimento para o Google devolver o refresh token.
10. A lista de propriedades é importada na hora. `sc-domain:exemplo.com` fica como propriedade de domínio. `https://www.exemplo.com/blog/` fica como prefixo de URL. O identificador é guardado do jeito que o Google enviou.

Se o aplicativo ainda está em teste, só os usuários cadastrados no passo 5 conseguem autorizar.

## O que a coleta faz

- Importa cliques, impressões, CTR e posição média.
- Guarda cortes diários por data, página, consulta, país e dispositivo, e também combinações de página ou consulta com país e dispositivo.
- A primeira sincronização pede 28 dias. As seguintes refazem os últimos 5 dias, porque esses números ainda mudam, e avançam o que ficou para trás em blocos de até 31 dias.
- O dia de hoje fica de fora. Datas dentro de 3 dias são marcadas como abertas (`fresh`).
- Cada pedido usa `rowLimit` e `startRow`. O teto do Google é 25.000 linhas. A coleta para em 100.000 linhas por corte para não estourar a cota; o aviso fica no job.
- O cliente espera quando passa de 60 pedidos por minuto e repete erros 429, 500 e 503 com espera exponencial, respeitando `Retry-After`.
- O token de acesso é renovado antes de expirar. Se o Google revogar o acesso, a conexão passa para `revoked`.
- Tokens em repouso ficam criptografados com Fernet. A API não devolve o token.

A posição média do Search Console não é a posição de uma palavra-chave numa busca específica. O painel deixa isso escrito. O Google também omite combinações de baixa frequência, então a ausência de uma linha não significa que a URL não existe.

A cota de inspeção de URL (2.000 pedidos por dia por propriedade) não é usada nesta etapa.

## Testes

```powershell
cd backend
.venv\Scripts\pytest
```

Os testes usam SQLite em memória e simulam a API do Google. Não chamam o Search Console de verdade.
