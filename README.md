# teledrive

Usa as "Mensagens Salvas" do Telegram como um drive (Windows, Python + Tkinter).

## Como usar
1. Instale o Python e rode `instalar.bat`.
2. Em https://my.telegram.org, abra "API development tools" e copie `api_id` e `api_hash`.
3. Abra `telegram_drive.pyw` e faça o login.
4. Opcional: `gerar_exe.bat` cria o EXE em `dist/`.

## Recursos
Pastas, enviar, baixar, buscar, renomear, mover e excluir.

## Cuidados
- Limite de 2 GB por arquivo (4 GB com Premium).
- `%APPDATA%\TelegramDrive` dá acesso à sua conta: não compartilhe.
- Pastas vazias ficam salvas só no PC.
- Não use como único backup.
