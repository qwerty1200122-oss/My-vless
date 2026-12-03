# Auto-sub для Happ

Раз в час GitHub Actions собирает VLESS Reality из sources.txt, убирает дубли,
оставляет Европу (DE/NL/FI/SE/EE), проверяет TCP-доступность, сортирует по
отклику, оставляет 30 лучших и публикует sub.txt вместе с вашим роутингом.

1. Создайте на GitHub публичный репозиторий и загрузите: update.py, sources.txt,
   routing.json, .github/workflows/update.yml
   (через Add file → Create new file задайте имя .github/workflows/update.yml).
2. Settings → Actions → General → Workflow permissions → Read and write.
3. Вкладка Actions → Update subscription → Run workflow (первый запуск).
4. Ссылка для Happ:
   https://raw.githubusercontent.com/ВАШ_ЛОГИН/ИМЯ_РЕПО/main/sub.txt

Настройки через переменные в update.yml (env): MAX_KEYS, REALITY_ONLY=0,
COUNTRIES (пусто = без фильтра), PROFILE_TITLE.
