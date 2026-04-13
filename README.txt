Готовый комплект для Railway

Что внутри:
- bot.py
- requirements.txt
- Procfile
- railway.json
- Dockerfile
- .env.example

Как загрузить в Railway:
1. Залей все файлы в GitHub репозиторий.
2. Подключи репозиторий к Railway.
3. В Railway открой Variables и добавь:
   BOT_TOKEN=твой_токен
   ALLOWED_CHAT_ID=
   DB_PATH=people.db
   CSV_PATH=people_export.csv
   EXPORT_DIR=exports
4. Если Railway спросит Start Command, укажи:
   python bot.py
5. Нажми Deploy.

Важно:
- requirements.txt и bot.py должны лежать в корне проекта.
- .env в Railway загружать не обязательно, переменные лучше добавлять через Variables.
- Если Railpack не сработает, Railway может собрать через Dockerfile.
