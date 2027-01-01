"""Todo lo editable del chatbot: límites diarios, acceso a modelos y tamaños."""
PLANS = {  # tokens por día (no hay tope de mensajes) con las claves de KEYS; tiers permitidos; intentos de fallback
    "free":    {"label": "Gratis",     "tokens": 0,     "tiers": [],                               "tries": 0},
    "trial":   {"label": "Prueba Pro", "tokens": 2500,  "tiers": ["light"],                        "tries": 2},
    "pro":     {"label": "Pro",        "tokens": 12000, "tiers": ["light", "standard"],            "tries": 4},
    "negocio": {"label": "Negocio",    "tokens": 40000, "tiers": ["light", "standard", "premium"], "tries": 8},
}
MAX_INPUT, HISTORY, MAX_OUT, MAX_OUT_PRODUCT = 500, 4, 300, 1500
PRODUCT_DAILY = 30      # altas por día con KEYS (no cuentan como preguntas); evita abusos
SYSTEM = "Sos Affi, el asistente de Affari para comercios. Respondé en español, en 2 a 4 frases o una lista breve, salvo que pidan más detalle. No inventes datos."
