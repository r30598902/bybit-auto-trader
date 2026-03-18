# Bybit Auto Trader Pro (installer edition)

Это улучшенная версия с:
- мульти-стратегией: trend + breakout
- профилем `aggressive` / `stable`
- Telegram-уведомлениями
- Telegram-командами `/status`, `/startbot`, `/stopbot`, `/help`
- красивой веб-панелью
- Docker + Nginx + install.sh

## Быстрый запуск на VPS
```bash
chmod +x install.sh
bash install.sh
```

## Что спросит установщик
- домен
- Bybit API key / secret
- testnet или real
- символ
- aggressive/stable
- риск на сделку
- плечо
- Telegram token / chat id

## Безопасный старт
Даже для агрессивного режима сначала используй:
- `USE_TESTNET=true`
- `RISK_PERCENT=0.5` или `1.0`
- `MAX_LEVERAGE=2` или `3`

## Telegram
Команды:
- `/status`
- `/startbot`
- `/stopbot`
- `/help`
