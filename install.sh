\
#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/opt/bybit_auto_trader"
REPO_URL_DEFAULT=""
DOMAIN_DEFAULT=""
SYMBOL_DEFAULT="BTCUSDT"
TIMEFRAME_DEFAULT="5"
RISK_DEFAULT="1.0"
LEV_DEFAULT="3"
DAILY_LOSS_DEFAULT="5.0"
POLL_DEFAULT="15"
TESTNET_DEFAULT="true"

green() { echo -e "\033[32m$1\033[0m"; }
yellow() { echo -e "\033[33m$1\033[0m"; }
red() { echo -e "\033[31m$1\033[0m"; }

require_root() {
  if [[ "${EUID}" -ne 0 ]]; then
    red "Запусти скрипт от root: sudo bash install.sh"
    exit 1
  fi
}

ask() {
  local prompt="$1"
  local default="${2:-}"
  local value
  if [[ -n "$default" ]]; then
    read -r -p "$prompt [$default]: " value
    echo "${value:-$default}"
  else
    read -r -p "$prompt: " value
    echo "$value"
  fi
}

install_base_packages() {
  green "==> Устанавливаю базовые пакеты"
  apt update
  apt install -y ca-certificates curl gnupg unzip nano lsb-release git openssl
}

install_docker() {
  if command -v docker >/dev/null 2>&1; then
    yellow "Docker уже установлен"
  else
    green "==> Устанавливаю Docker"
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    echo \
      "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
      $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
    apt update
    apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    systemctl enable docker
    systemctl start docker
  fi
}

fetch_project() {
  mkdir -p /opt
  if [[ -d "$PROJECT_DIR/.git" ]]; then
    green "==> Обновляю проект из git"
    cd "$PROJECT_DIR"
    git pull
  elif [[ -d "$PROJECT_DIR" && -f "$PROJECT_DIR/docker-compose.yml" ]]; then
    yellow "Проект уже есть в $PROJECT_DIR, использую его"
  else
    local repo_url
    repo_url="$(ask 'Вставь GitHub URL репозитория (или оставь пустым, если файлы уже на сервере)' "$REPO_URL_DEFAULT")"
    if [[ -n "$repo_url" ]]; then
      git clone "$repo_url" "$PROJECT_DIR"
    else
      yellow "GitHub URL не указан."
      yellow "Сначала загрузи файлы проекта в $PROJECT_DIR, потом снова запусти install.sh"
      exit 1
    fi
  fi
}

generate_env() {
  cd "$PROJECT_DIR"
  local domain api_key api_secret use_testnet symbol timeframe risk leverage daily_loss poll secret_key allow_long allow_short mode
  local tg_enabled tg_token tg_chat_id tg_allow_commands

  domain="$(ask 'Домен (пример: panel.example.com, можно оставить пустым и работать по IP)' "$DOMAIN_DEFAULT")"
  api_key="$(ask 'Bybit API KEY')"
  api_secret="$(ask 'Bybit API SECRET')"
  use_testnet="$(ask 'Использовать TESTNET? true/false' "$TESTNET_DEFAULT")"
  symbol="$(ask 'Торговая пара' "$SYMBOL_DEFAULT")"
  mode="$(ask 'Профиль торговли: aggressive/stable' 'aggressive')"
  timeframe="$(ask 'Таймфрейм в минутах' "$TIMEFRAME_DEFAULT")"
  risk="$(ask 'Риск на сделку в %' "$RISK_DEFAULT")"
  leverage="$(ask 'Максимальное плечо' "$LEV_DEFAULT")"
  daily_loss="$(ask 'Максимальный дневной убыток в %' "$DAILY_LOSS_DEFAULT")"
  poll="$(ask 'Пауза между циклами в секундах' "$POLL_DEFAULT")"
  allow_long="$(ask 'Разрешить LONG? true/false' 'true')"
  allow_short="$(ask 'Разрешить SHORT? true/false' 'true')"
  tg_enabled="$(ask 'Включить Telegram? true/false' 'true')"

  tg_token=""
  tg_chat_id=""
  tg_allow_commands="true"
  if [[ "$tg_enabled" == "true" ]]; then
    tg_token="$(ask 'Telegram BOT TOKEN')"
    tg_chat_id="$(ask 'Telegram CHAT ID')"
    tg_allow_commands="$(ask 'Разрешить команды из Telegram? true/false' 'true')"
  fi

  secret_key="$(openssl rand -hex 24)"

  cat > .env <<EOF
APP_TITLE=Bybit Auto Trader Pro
APP_HOST=0.0.0.0
APP_PORT=8000
SECRET_KEY=$secret_key

BYBIT_API_KEY=$api_key
BYBIT_API_SECRET=$api_secret
USE_TESTNET=$use_testnet
BYBIT_CATEGORY=linear
BYBIT_SYMBOL=$symbol

MODE=$mode
TIMEFRAME=$timeframe
HTF_TIMEFRAME=15
FAST_EMA=9
SLOW_EMA=21
RSI_PERIOD=14
BREAKOUT_LOOKBACK=20
RISK_PERCENT=$risk
STOP_ATR_MULT=1.4
TAKE_PROFIT_RR=1.8
MAX_LEVERAGE=$leverage
ALLOW_LONG=$allow_long
ALLOW_SHORT=$allow_short
MAX_DAILY_LOSS_PERCENT=$daily_loss
MAX_TRADES_PER_DAY=8
COOLDOWN_MINUTES=20
POLL_SECONDS=$poll

TELEGRAM_ENABLED=$tg_enabled
TELEGRAM_BOT_TOKEN=$tg_token
TELEGRAM_CHAT_ID=$tg_chat_id
TELEGRAM_ALLOW_COMMANDS=$tg_allow_commands
EOF

  if [[ -n "$domain" ]]; then
    sed "s/__DOMAIN__/$domain/g" nginx/default.conf.template > nginx/default.conf
  fi
}

open_ports() {
  if command -v ufw >/dev/null 2>&1; then
    ufw allow 22 >/dev/null 2>&1 || true
    ufw allow 80 >/dev/null 2>&1 || true
    ufw allow 443 >/dev/null 2>&1 || true
  fi
}

start_project() {
  cd "$PROJECT_DIR"
  green "==> Собираю и запускаю контейнеры"
  docker compose up -d --build
  sleep 3
  docker ps
}

show_finish() {
  local ip domain
  ip="$(curl -4 -s ifconfig.me || true)"
  domain="$(grep '^    server_name ' "$PROJECT_DIR/nginx/default.conf" 2>/dev/null | awk '{print $2}' | tr -d ';' || true)"

  green "==> Установка завершена"
  echo
  if [[ -n "$domain" && "$domain" != "_" && "$domain" != "__DOMAIN__" ]]; then
    echo "Открывай панель: http://$domain"
    echo "Если DNS еще не привязан, временно открывай: http://$ip"
  else
    echo "Открывай панель: http://$ip"
  fi
  echo
  echo "Команды:"
  echo "  cd $PROJECT_DIR"
  echo "  docker compose logs -f app"
  echo "  docker compose restart"
  echo "  docker compose down"
  echo
  yellow "Сначала обязательно тестируй на TESTNET."
}

require_root
install_base_packages
install_docker
fetch_project
generate_env
open_ports
start_project
show_finish
