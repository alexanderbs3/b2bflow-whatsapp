import logging
import os
from typing import Any, Dict, List

import requests
from dotenv import load_dotenv
from supabase import create_client

MAX_CONTACTS = 3

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

REQUIRED_ENV_VARS = [
    "SUPABASE_URL",
    "SUPABASE_KEY",
    "ZAPI_INSTANCE_ID",
    "ZAPI_TOKEN",
    "ZAPI_CLIENT_TOKEN",
]


def log_event(level: int, message: str, **extra: Any) -> None:
    """Log messages with a consistent timestamp format."""
    logger.log(level, message, extra=extra)


def validate_env() -> Dict[str, str]:
    env_values: Dict[str, str] = {}
    missing = []

    for key in REQUIRED_ENV_VARS:
        value = os.getenv(key)
        if not value or not value.strip():
            missing.append(key)
        else:
            env_values[key] = value.strip()

    if missing:
        raise ValueError(
            "Variáveis de ambiente ausentes ou vazias: " + ", ".join(missing)
        )

    return env_values


def get_supabase_client(url: str, key: str):
    try:
        client = create_client(url, key)
        log_event(logging.INFO, "Cliente do Supabase inicializado com sucesso.")
        return client
    except Exception as exc:
        log_event(
            logging.CRITICAL,
            f"Falha ao inicializar cliente do Supabase: {exc}",
        )
        raise


def fetch_contacts(client: Any) -> List[Dict[str, str]]:
    try:
        response = (
            client.table("contacts")
            .select("name, phone")
            .limit(MAX_CONTACTS)
            .execute()
        )

        data = response.data or []
        log_event(
            logging.INFO,
            f"Foram encontrados {len(data)} contatos para processamento.",
        )
        return data
    except Exception as exc:
        log_event(logging.ERROR, f"Erro ao buscar contatos no Supabase: {exc}")
        raise


def send_message(phone: str, name: str, config: Dict[str, str]) -> bool:
    message = f"Olá, {name} tudo bem com você?"
    url = (
        f"https://api.z-api.io/instances/{config['ZAPI_INSTANCE_ID']}"
        f"/token/{config['ZAPI_TOKEN']}/send-text"
    )
    headers = {
        "Content-Type": "application/json",
        "Client-Token": config["ZAPI_CLIENT_TOKEN"],
    }
    payload = {
        "phone": phone,
        "message": message,
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=30,
        )

        if response.status_code != 200:
            log_event(
                logging.ERROR,
                (
                    f"Falha no envio para {phone}. "
                    f"HTTP {response.status_code}: {response.text}"
                ),
            )
            return False

        try:
            response_data = response.json()
        except ValueError:
            log_event(
                logging.ERROR,
                f"Resposta inválida da Z-API para {phone}: JSON não retornado.",
            )
            return False

        if not isinstance(response_data, dict) or response_data.get("error"):
            log_event(
                logging.ERROR,
                f"Z-API não aceitou a mensagem para {phone}: {response_data}",
            )
            return False

        message_id = (
            response_data.get("messageId")
            or response_data.get("id")
            or response_data.get("zaapId")
        )
        if not message_id:
            log_event(
                logging.ERROR,
                f"Resposta inesperada da Z-API para {phone}: {response_data}",
            )
            return False

        log_event(
            logging.INFO,
            (
                f"Mensagem aceita pela Z-API para {phone} ({name}). "
                f"messageId={message_id}"
            ),
        )
        return True
    except requests.RequestException as exc:
        log_event(
            logging.ERROR,
            f"Erro de requisição ao enviar mensagem para {phone}: {exc}",
        )
        return False
    except Exception as exc:
        log_event(
            logging.ERROR,
            f"Erro inesperado ao enviar mensagem para {phone}: {exc}",
        )
        return False


def main() -> None:
    try:
        config = validate_env()
        log_event(logging.INFO, "Variáveis de ambiente validadas com sucesso.")

        supabase_client = get_supabase_client(
            config["SUPABASE_URL"], config["SUPABASE_KEY"]
        )
        contacts = fetch_contacts(supabase_client)

        if not contacts:
            log_event(logging.WARNING, "Nenhum contato encontrado para envio.")
            return

        accepted_count = 0
        for contact in contacts:
            name = str(contact.get("name", "")).strip()
            phone = str(contact.get("phone", "")).strip()

            if not name or not phone:
                log_event(
                    logging.WARNING,
                    f"Contato ignorado por possuir name ou phone vazio: {contact}",
                )
                continue

            log_event(
                logging.INFO,
                f"Processando contato: {name} ({phone})",
            )

            if send_message(phone, name, config):
                accepted_count += 1

        log_event(
            logging.INFO,
            (
                "Processo concluído. Mensagens aceitas pela Z-API: "
                f"{accepted_count}."
            ),
        )
    except ValueError as exc:
        log_event(logging.CRITICAL, str(exc))
    except Exception as exc:
        log_event(logging.CRITICAL, f"Erro crítico: {exc}")


if __name__ == "__main__":
    main()
